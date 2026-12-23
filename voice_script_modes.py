# -*- coding: utf-8 -*-
"""
voice_script_modes.py — CÁC CHẾ ĐỘ GÁN VA + NARRATOR
"""
import re
from dataclasses import dataclass, field

from voice_analyzer import AnalyzerConfig, age_to_cat, kanji_to_int
from voice_knowledge import AGES, NORMAL_STYLES, ages_of, norm, profile_of
from voice_model import LineData

MODE_AUTO, MODE_MONO, MODE_MULTI, MODE_ICHIKUMI, MODE_OFF = "auto", "mono", "multi", "ichikumi", "off"
MODE_LABELS = {
    MODE_AUTO: "Tự động nhận diện (khuyến nghị)",
    MODE_MULTI: "Tự động gán — Nhiều người nói (multi)",
    MODE_MONO: "Tự động gán — Độc thoại (mono)",
    MODE_ICHIKUMI: "Tự động gán — Ichikumi",
    MODE_OFF: "Tắt tự động gán (dùng Narrator / giọng đang chọn)",
}

_NARRATOR_RX = re.compile(r"narrator|ナレーター|ナレ|(?<![A-Za-z])mc(?![A-Za-z])", re.IGNORECASE)


def is_narrator_name(name):
    return bool(name and _NARRATOR_RX.search(name))


@dataclass
class VoiceRef:
    va: str
    style: str
    settings: dict = field(default_factory=dict)
    preset: str = ""


def is_narrator_line(line):
    return bool(line.narrator or is_narrator_name(line.preset))


_HEADER_LOOSE = re.compile(r"^\s*[【\[]?\s*口コミ\s*([0-9０-９]+)?\s*[】\]]?\s*[（(](.*)[）)]\s*$")
_LOOKS_LIKE_HEADER = re.compile(r"^\s*[【\[]?\s*口コミ\s*[0-9０-９]+")
_FW = str.maketrans("０１２３４５６７８９", "0123456789")
_AGE_TOKEN = re.compile(r"([0-9０-９〇零一二三四五六七八九十百]+)\s*(歳|才|代)")
GENDER_TOKENS = {"男性": "male", "男": "male", "女性": "female", "女": "female",
                 "男女": "unknown", "夫婦": "unknown", "ご夫婦": "unknown", "夫妻": "unknown", "カップル": "unknown"}
OUTRO_KEYWORDS = re.compile(r"チャンネル登録|高評価|ご視聴|最後までご覧|最後まで見|コメント欄|ご意見|次回の動画|次の動画")
_OUTRO_LEAD = re.compile(r"^(?:以上[、。]|まとめ)")


def parse_header(text):
    m = _HEADER_LOOSE.match(text or "")
    if not m:
        return None
    idx = int(m.group(1).translate(_FW)) if m.group(1) else None
    years, gender, graw, jobs = None, "unknown", "", []
    for f in [x.strip() for x in re.split(r"[・･,，、/／]", m.group(2)) if x.strip()]:
        am = _AGE_TOKEN.fullmatch(f)
        if am and years is None:
            years = kanji_to_int(am.group(1).translate(_FW))
            if years is not None and am.group(2) == "代":
                years += 4
        elif f in GENDER_TOKENS and not graw:
            gender, graw = GENDER_TOKENS[f], f
        else:
            jobs.append(f)
    return {"index": idx, "years": years, "job": "・".join(jobs), "gender": gender, "gender_raw": graw,
            "raw": text.strip()}


def suspect_headers(texts):
    return [i for i, t in enumerate(texts) if _LOOKS_LIKE_HEADER.match(t or "") and not parse_header(t)]


def count_headers(texts):
    return sum(1 for t in texts if parse_header(t))


def detect_mode(texts):
    return MODE_ICHIKUMI if count_headers(texts) >= 2 else MODE_MULTI


@dataclass
class IchikumiConfig:
    trailing_paragraphs_are_outro: bool = True
    unknown_gender: str = "blank"


def segment_ichikumi(lines, cfg=None):
    cfg = cfg or IchikumiConfig()
    seg, cur_hdr, group = [], None, 0
    for ln in lines:
        h = parse_header(ln.text)
        if h:
            group += 1
            cur_hdr = dict(h, group=group)
            seg.append(["header", group, cur_hdr])
        elif cur_hdr is None:
            seg.append(["intro", 0, None])
        else:
            seg.append(["body", cur_hdr["group"], cur_hdr])
    if group:
        last_idx = [i for i, s in enumerate(seg) if s[0] == "header"][-1]
        paras, cur_start = [], None
        para = 0
        for i in range(last_idx + 2, len(lines)):
            if lines[i].blank_before:
                if cur_start is not None:
                    paras.append((cur_start, i))
                para += 1
                cur_start = i
            elif para >= 1 and cur_start is None:
                cur_start = i
        if cur_start is not None:
            paras.append((cur_start, len(lines)))
        if paras:
            outro_from = None
            for s_i, e_i in paras:
                p_txt = " ".join(l.text for l in lines[s_i:e_i]).strip()
                if OUTRO_KEYWORDS.search(p_txt) or _OUTRO_LEAD.match(p_txt):
                    outro_from = s_i
                    break
            if outro_from is None and cfg.trailing_paragraphs_are_outro:
                outro_from = paras[-1][0]
            if outro_from is not None:
                for j in range(outro_from, len(lines)):
                    seg[j] = ["outro", 0, None]
    return [tuple(s) for s in seg]


class VoicePicker:
    def __init__(self, speakers, exclude_vas=()):
        self.usage, self.pool = {}, []
        exclude = {norm(v) for v in exclude_vas if v}
        for order, sp in enumerate(speakers):
            name = sp.get("name", "")
            prof = profile_of(name)
            if not prof or norm(name) in exclude:
                continue
            for st in sp.get("styles", []):
                if st.get("type", "talk") != "talk":
                    continue
                sn = norm(st.get("name", ""))
                self.pool.append({
                    "va": name, "style": st["name"], "gender": prof["gender"], "ages": ages_of(name, st["name"]),
                    "normal": any(norm(x) in sn for x in NORMAL_STYLES), "quirk": prof["quirk"], "order": order,
                })

    @staticmethod
    def _age_score(ages, target):
        if target in ages:
            return 2
        ti = AGES.index(target)
        return 1 if any(abs(AGES.index(a) - ti) == 1 for a in ages) else 0

    def pick(self, gender, age, last_va=None):
        if gender not in ("male", "female") or age not in AGES:
            return None
        best_by_va = {}
        for c in self.pool:
            if c["gender"] != gender:
                continue
            sc = self._age_score(c["ages"], age)
            if sc == 0:
                continue
            key = (-sc, not c["normal"])
            cur = best_by_va.get(c["va"])
            if cur is None or key < cur[0]:
                best_by_va[c["va"]] = (key, c)
        if not best_by_va:
            return None
        ranked = sorted(best_by_va.values(), key=lambda kc: (
            kc[0][0], kc[1]["quirk"], kc[1]["va"] == last_va, self.usage.get(kc[1]["va"], 0), kc[1]["order"]))
        c = ranked[0][1]
        self.usage[c["va"]] = self.usage.get(c["va"], 0) + 1
        return c["va"], c["style"], ranked[0][0][0] == -2


def _apply_voice(line, ref, narrator, **extra):
    kw = dict(va=ref.va, style=ref.style, narrator=narrator, warn=False, **extra)
    if narrator:
        kw["settings"] = dict(ref.settings)
        kw["preset"] = ref.preset
    return line.with_(**kw)


def assign_ichikumi(lines, speakers, narrator=None, cfg=None, analyzer_cfg=None):
    acfg = analyzer_cfg or AnalyzerConfig()
    cfg = cfg or IchikumiConfig()
    segs = segment_ichikumi(lines, cfg)
    picker = VoicePicker(speakers, exclude_vas=[narrator.va] if narrator else [])
    out, report = [], {"mode": MODE_ICHIKUMI, "testimonials": 0, "blank": [], "fallback_age": [], "warnings": []}
    report["header_candidates"] = sum(1 for ln in lines if _LOOKS_LIKE_HEADER.match(ln.text or ""))
    for i in suspect_headers([ln.text for ln in lines]):
        report["warnings"].append(f"Dòng {i + 1} trông như tiêu đề nhưng không đọc được: {lines[i].text[:40]}")
    voice_for_group, last_va = {}, None
    for i, (ln, (section, group, hdr)) in enumerate(zip(lines, segs)):
        base = ln.with_(section=section, group=group, note="")
        if section in ("intro", "header", "outro"):
            if narrator:
                out.append(_apply_voice(base, narrator, True))
            else:
                out.append(base.with_(va="", style="", narrator=True, warn=True, note="Chưa có Narrator"))
                report["blank"].append(i)
            continue
        if group not in voice_for_group:
            report["testimonials"] += 1
            age = age_to_cat(hdr["years"], acfg) if hdr["years"] else None
            gender = hdr["gender"]
            if gender == "unknown" and cfg.unknown_gender in ("male", "female"):
                gender = cfg.unknown_gender
            res = picker.pick(gender, age, last_va) if age else None
            voice_for_group[group] = (res, age, dict(hdr, gender=gender))
            if res:
                last_va = res[0]
                if not res[2]:
                    report["fallback_age"].append(group)
            else:
                if not hdr["years"]:
                    why = "thiếu tuổi trong tiêu đề"
                elif gender == "unknown":
                    why = f"giới tính không xác định ({hdr['gender_raw'] or 'thiếu'})"
                else:
                    why = "không có VA phù hợp"
                report["warnings"].append(f"口コミ{hdr['index'] or group}: {why} → để trống")
        res, age, hdr = voice_for_group[group]
        y_txt = f"{hdr['years']}歳" if hdr["years"] is not None else "年齢不明"
        note = f"口コミ{hdr['index'] or group} • {y_txt} • {hdr['gender']} → {age or '?'}"
        if res:
            out.append(base.with_(va=res[0], style=res[1], narrator=False, preset="", warn=not res[2], note=note +
                                  ("" if res[2] else " (tuổi gần nhất)")))
        else:
            out.append(base.with_(va="", style="", narrator=False, warn=True, note=note + " — chưa gán"))
            report["blank"].append(i)
    return out, report


def assign_multi(lines, speakers, analyzer):
    texts = [ln.text for ln in lines]
    results = analyzer.analyze_script(texts, speakers)
    out, report = [], {"mode": MODE_MULTI, "blank": [], "low_confidence": []}
    for i, (ln, r) in enumerate(zip(lines, results)):
        if not r:
            out.append(ln.with_(va="", style="", narrator=False, warn=True, note="Không tìm được VA phù hợp"))
            report["blank"].append(i)
            continue
        low = bool(r.get("low_confidence"))
        if low:
            report["low_confidence"].append(i)
        out.append(ln.with_(va=r["va_name"], style=r["style_name"], narrator=False, warn=low, note=r.get("debug_info", "")[:160]))
    return out, report


def assign_mono(lines, speakers, analyzer, narrator=None):
    report = {"mode": MODE_MONO, "blank": []}
    if narrator:
        return [_apply_voice(ln, narrator, True) for ln in lines], report
    joined = "\n".join(ln.text for ln in lines)[:4000]
    r = analyzer.analyze(joined, speakers) if joined.strip() else None
    if not r:
        report["blank"] = list(range(len(lines)))
        return [ln.with_(va="", style="", warn=True, note="Không tìm được VA phù hợp") for ln in lines], report
    return [ln.with_(va=r["va_name"], style=r["style_name"], narrator=False, warn=False,
                     note="Mono: " + r.get("debug_info", "")[:120]) for ln in lines], report


def assign_off(lines, narrator=None, fallback=None):
    report = {"mode": MODE_OFF, "blank": []}
    ref, is_narr = (narrator, True) if narrator else (fallback, False)
    if not ref:
        report["blank"] = list(range(len(lines)))
        return [ln.with_(va="", style="", warn=True) for ln in lines], report
    return [_apply_voice(ln, ref, is_narr) for ln in lines], report


def assign(lines, mode, speakers, analyzer, narrator=None, fallback=None, ichikumi_cfg=None):
    if mode == MODE_AUTO:
        mode = detect_mode([ln.text for ln in lines])
    if mode == MODE_OFF or not speakers:
        out, rep = assign_off(lines, narrator, fallback)
    elif mode == MODE_ICHIKUMI:
        out, rep = assign_ichikumi(lines, speakers, narrator, ichikumi_cfg)
    elif mode == MODE_MONO:
        out, rep = assign_mono(lines, speakers, analyzer, narrator)
    else:
        out, rep = assign_multi(lines, speakers, analyzer)
    rep["mode"] = mode
    return out, rep


MODULE_VERSION = "2.0.2"