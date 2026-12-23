# -*- coding: utf-8 -*-
"""
voice_script_modes.py — CÁC CHẾ ĐỘ GÁN VA + NARRATOR

Chế độ
  auto      Tự nhận diện: thấy cấu trúc `口コミx（yy歳・nghề・男性/女性）` ≥ 2 lần → Ichikumi, ngược lại → Multi.
  mono      Độc thoại: một giọng duy nhất cho cả kịch bản (Narrator nếu có, không thì analyzer chọn 1 VA).
  multi     Nhiều người nói: ContextAnalyzer (đại từ, vĩ tố, nhãn nhân vật, cảnh…).
  ichikumi  Kịch bản Ichikumi (tiêu đề chịu được thiếu nghề; giới tính 男女/夫婦 → để trống hoặc theo tuỳ chọn): Narrator đọc intro + dòng tiêu đề `口コミ…` + outro; MỖI testimonial do ĐÚNG 1 VA
            (chọn theo giới tính & tuổi ghi trong tiêu đề) đọc từ đầu tới tiêu đề kế tiếp.
  off       Tắt tự động gán: mọi dòng dùng giọng Narrator (nếu có) hoặc giọng đang chọn trên UI.

Quy tắc: không tìm được VA phù hợp ⇒ để TRỐNG (+ cờ warn để tô vàng), không đoán bừa.

Narrator: một preset có tên chứa "narrator" / "MC" / "ナレーター" là preset Narrator.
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

# ------------------------------------------------------------------ Narrator
_NARRATOR_RX = re.compile(r"narrator|ナレーター|ナレ|(?<![A-Za-z])mc(?![A-Za-z])", re.IGNORECASE)


def is_narrator_name(name):
    """Tên (preset/VA) có chứa narrator / MC / ナレーター → được coi là giọng Narrator."""
    return bool(name and _NARRATOR_RX.search(name))


@dataclass
class VoiceRef:
    """Một giọng đầy đủ: VA + style (tên JP) + thông số + tên preset."""
    va: str
    style: str
    settings: dict = field(default_factory=dict)
    preset: str = ""


def is_narrator_line(line):
    return bool(line.narrator or is_narrator_name(line.preset))


# ------------------------------------------------------------------ Ichikumi: tiêu đề
# Tiêu đề = `口コミ<số>（…）` (ngoặc full/half-width). Bên trong tách theo ・ , 、 /: mỗi mục có thể là
#   tuổi (65歳 / 七十歳 / 70代) · giới tính (男性 女性 男女 夫婦 …) · nghề (mọi thứ còn lại, CÓ THỂ THIẾU).
# Không còn bắt buộc đủ 3 mục → `口コミ3（71歳・女性）` và `口コミ13（79歳・元教師・夫婦）` đều nhận diện được.
_HEADER_LOOSE = re.compile(r"^\s*[【\[]?\s*口コミ\s*([0-9０-９]+)?\s*[】\]]?\s*[（(](.*)[）)]\s*$")
_LOOKS_LIKE_HEADER = re.compile(r"^\s*[【\[]?\s*口コミ\s*[0-9０-９]+")
_FW = str.maketrans("０１２３４５６７８９", "0123456789")
_AGE_TOKEN = re.compile(r"([0-9０-９〇零一二三四五六七八九十百]+)\s*(歳|才|代)")
GENDER_TOKENS = {"男性": "male", "男": "male", "女性": "female", "女": "female",
                 "男女": "unknown", "夫婦": "unknown", "ご夫婦": "unknown", "夫妻": "unknown", "カップル": "unknown"}
OUTRO_KEYWORDS = re.compile(r"チャンネル登録|高評価|ご視聴|最後までご覧|最後まで見|コメント欄|ご意見|次回の動画")


def parse_header(text):
    """
    `口コミ3（76歳・無職・女性）` → {index, years, job, gender, gender_raw, raw}. Không phải tiêu đề → None.
    gender: male | female | unknown (男女/夫婦/thiếu). years: None nếu thiếu tuổi.
    """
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
    """Dòng TRÔNG như tiêu đề (`口コミ<số>…`) nhưng không đọc được → để cảnh báo thay vì lặng lẽ bỏ sót."""
    return [i for i, t in enumerate(texts) if _LOOKS_LIKE_HEADER.match(t or "") and not parse_header(t)]


def count_headers(texts):
    return sum(1 for t in texts if parse_header(t))


def detect_mode(texts):
    return MODE_ICHIKUMI if count_headers(texts) >= 2 else MODE_MULTI


@dataclass
class IchikumiConfig:
    trailing_paragraphs_are_outro: bool = True   # đoạn (cách bởi dòng trống) sau thân testimonial CUỐI = outro
    unknown_gender: str = "blank"                # giới tính 男女/夫婦/thiếu: "blank" (để trống) | "male" | "female"


def segment_ichikumi(lines, cfg=None):
    """
    Gán (section, group, header) cho từng dòng.
    intro → header → body… → (header → body)… → outro.
    Testimonial cuối: thân = đoạn văn đầu tiên; các đoạn sau (cách bởi dòng trống) = outro.
    """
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
    # outro: chỉ xét testimonial cuối cùng
    if group:
        last_idx = [i for i, s in enumerate(seg) if s[0] == "header"][-1]
        para = 0
        for i in range(last_idx + 2, len(lines)):       # dòng ngay sau tiêu đề luôn thuộc thân (đoạn 0)
            if lines[i].blank_before:
                para += 1
            if para >= 1:
                tail_text = " ".join(l.text for l in lines[i:])
                if cfg.trailing_paragraphs_are_outro or OUTRO_KEYWORDS.search(tail_text):
                    for j in range(i, len(lines)):
                        seg[j] = ["outro", 0, None]
                    break
    return [tuple(s) for s in seg]


# ------------------------------------------------------------------ chọn VA theo giới tính + tuổi
class VoicePicker:
    """Chọn (VA, style) theo (giới, tuổi), xoay vòng để các testimonial liền nhau khác giọng."""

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
        """→ (va, style, exact_age: bool) hoặc None nếu không có ứng viên."""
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


# ------------------------------------------------------------------ các hàm gán
def _apply_voice(line, ref, narrator, **extra):
    kw = dict(va=ref.va, style=ref.style, narrator=narrator, warn=False, **extra)
    if narrator:
        kw["settings"] = dict(ref.settings)
        kw["preset"] = ref.preset
    return line.with_(**kw)


def assign_ichikumi(lines, speakers, narrator=None, cfg=None, analyzer_cfg=None):
    """→ (lines_mới, report). Narrator đọc intro/header/outro; mỗi testimonial 1 VA theo giới + tuổi."""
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
        # --- thân testimonial: 1 VA cho cả nhóm ---
        if group not in voice_for_group:
            report["testimonials"] += 1
            age = age_to_cat(hdr["years"], acfg) if hdr["years"] else None
            gender = hdr["gender"]
            if gender == "unknown" and cfg.unknown_gender in ("male", "female"):
                gender = cfg.unknown_gender                                   # theo tuỳ chọn của người dùng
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
        note = f"口コミ{hdr['index'] or group} • {hdr['years']}歳 • {hdr['gender']} → {age}"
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
    """Tắt tự động gán: Narrator nếu có; không thì giọng đang chọn trên UI (fallback: VoiceRef) ; không có → trống."""
    report = {"mode": MODE_OFF, "blank": []}
    ref, is_narr = (narrator, True) if narrator else (fallback, False)
    if not ref:
        report["blank"] = list(range(len(lines)))
        return [ln.with_(va="", style="", warn=True) for ln in lines], report
    return [_apply_voice(ln, ref, is_narr) for ln in lines], report


def assign(lines, mode, speakers, analyzer, narrator=None, fallback=None, ichikumi_cfg=None):
    """Điểm vào duy nhất. Trả (lines_mới, report). `mode` auto → tự nhận diện."""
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
