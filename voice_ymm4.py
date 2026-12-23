# -*- coding: utf-8 -*-
"""
voice_ymm4.py — Xuất kịch bản YMM4 + Credit VOICEVOX + ánh xạ tên từ ymm4-characters.json.
"""
import csv
import io
import json
import os
from dataclasses import dataclass, field

from voice_knowledge import NORMAL_STYLES, norm
from voice_text import split_for_subtitle

# Bảng tên nhân vật YMM4/Kakiniwa đồng bộ từ file ymm4-characters.json của bạn
YMM4_CHAR_MAP = {
    norm("ずんだもん"): "ずんだもん - Zundamon",
    norm("四国めたん"): "四国めたん - Shikoku Metan",
    norm("波音リツ"): "波音リツ - Namine Ritsu",
    norm("春日部つむぎ"): "春日部つむぎ - Kasukabe Tsumugi",
    norm("雨晴はう"): "雨晴はう - Amehare Hau",
    norm("玄野武宏"): "玄野武宏 - Takehiro Kurono",
    norm("白上虎太郎"): "白上虎太郎 - Shirakami Kotaro",
    norm("青山龍星"): "青山龍星 - Aoyama Ryusei",
    norm("冥鳴ひまり"): "冥鳴ひまり - Meimei Himari",
    norm("九州そら"): "九州そら - Kyushu Sora",
    norm("もち子さん"): "もち子さん - Mochiko-san",
    norm("剣崎雌雄"): "剣崎雌雄 - Kenzaki Mesuo",
    norm("WhiteCUL"): "WhiteCUL",
    norm("後鬼"): "後鬼 - Goki",
    norm("No.7"): "No.7",
    norm("ちび式じい"): "ちび式じい - Chibi Shiki-jii",
    norm("櫻歌ミコ"): "VOICEVOX/櫻歌ミコ - Ouka Miko",
    norm("小夜/SAYO"): "Sayo",
    norm("ナースロボ＿タイプＴ"): "ナースロボータイプ - Nurse Robo Type",
    norm("†聖騎士 紅桜†"): "+聖騎士紅桜+ - Paladin Benizakura",
    norm("雀松朱司"): "雀松朱司 - Suzumatsu Akashi",
    norm("麒ヶ島宗麟"): "麒ヶ島宗麟 - Kirigashima Sorin",
    norm("春歌ナナ"): "春歌ナナ - Haruka Nana",
    norm("猫使アル"): "猫使アル - Nekotsukai Aru",
    norm("猫使ビィ"): "猫使ビィ - Nekotsukai Bi",
    norm("中国うさぎ"): "中国うさぎ - Chugoku Usagi",
    norm("栗田まろん"): "栗田まろん - Kurita Maron",
    norm("あいえるたん"): "あいえるたん - Aieru-tan",
    norm("満別花丸"): "満別花丸 - Manbetsu Hanamaru",
    norm("琴詠ニア"): "琴詠ニア - Kotoyomi Nia",
    norm("Voidoll"): "Voidoll",
    norm("ぞん子"): "ぞん子 - Zonko",
    norm("中部つるぎ"): "中部つるぎ - Chubu Tsurugi",
    norm("離途"): "離途 - Rito",
    norm("黒沢冴白"): "黒沢冴白 - Kurosawa Sae shiro",
    norm("ユーレイちゃん"): "ユーレイちゃん - Yurei-chan",
    norm("東北ずん子"): "東北ずん子 - Tohoku Zunko",
    norm("東北きりたん"): "東北きりたん - Tohoku Kiritan",
    norm("東北イタコ"): "東北イタコ - Tohoku Itako",
}


def load_ymm4_characters_json(path):
    """Đọc file ymm4-characters.json (xuất từ YMM4/Kakiniwa) → {norm(va_jp): ymm4_name}."""
    out = dict(YMM4_CHAR_MAP)
    if not path or not os.path.isfile(path):
        return out
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            data = json.load(f)
        for ch in data.get("characters", []):
            name = (ch.get("name") or "").strip()
            disp = ((ch.get("voice") or {}).get("Display") or "").strip()
            if not name or not disp:
                continue
            jp = disp.split("/", 1)[1].strip() if "/" in disp else disp
            if jp:
                out[norm(jp)] = name
    except Exception:
        pass
    return out


@dataclass
class Ymm4Options:
    fmt: str = "csv"
    encoding: str = "utf-8-sig"
    split_sentences: bool = True
    max_chars: int = 0
    section_comments: bool = True
    narrator_name: str = ""
    name_map: dict = field(default_factory=dict)
    wrap_mode: str = "sentence"


def map_key(va, style):
    return f"{va}|{style}"


def default_character_name(va, style):
    if any(norm(x) in norm(style) for x in NORMAL_STYLES):
        return va
    return f"{va}（{style}）"


def resolve_ymm4_base_name(va, char_map=None):
    cmap = char_map if char_map is not None else YMM4_CHAR_MAP
    return cmap.get(norm(va)) or va


def resolve_ymm4_name(va, style, saved_map=None, char_map=None):
    """Tên mặc định cho hộp thoại YMM4/Kakiniwa: ưu tiên đã lưu → ymm4-characters.json → mặc định."""
    saved_map = saved_map or {}
    key = map_key(va, style)
    if key in saved_map:
        return saved_map[key]
    if va in saved_map:
        return saved_map[va]
    base = resolve_ymm4_base_name(va, char_map)
    if any(norm(x) in norm(style) for x in NORMAL_STYLES):
        return base
    return f"{base}（{style}）"


def unique_voices(lines):
    seen, out = set(), []
    for ln in lines:
        if ln.has_voice():
            k = (ln.va, ln.style)
            if k not in seen:
                seen.add(k)
                out.append(k)
    return out


def build_name_map(lines, opts):
    out = {}
    for ln in lines:
        if ln.has_voice() and not (opts.narrator_name and ln.narrator):
            k = map_key(ln.va, ln.style)
            out.setdefault(k, opts.name_map.get(k) or default_character_name(ln.va, ln.style))
    return out


def _esc_txt(s):
    return s.replace("「", "\\「").replace("」", "\\」")


def _comment(s):
    return "# " + s.replace(",", " ").replace("\t", " ").replace("\n", " ")


def build_rows(lines, opts):
    names = build_name_map(lines, opts)
    rows, report = [], {"missing": [], "characters": {}, "lines": 0}
    for i, ln in enumerate(lines):
        text = ln.text.strip()
        if not text:
            continue
        if not ln.has_voice():
            report["missing"].append(i)
            continue
        name = opts.narrator_name if (opts.narrator_name and ln.narrator) else names[map_key(ln.va, ln.style)]
        report["characters"].setdefault(name, (ln.va, ln.style))
        if opts.section_comments and ln.section == "header":
            rows.append(("comment", text))
        parts = split_for_subtitle(text, opts.max_chars, opts.wrap_mode) if opts.split_sentences else [text]
        for p in parts:
            rows.append(("line", name, p))
            report["lines"] += 1
    return rows, report


def render(rows, opts):
    if opts.fmt == "txt":
        out = []
        for r in rows:
            out.append(_comment(r[1]) if r[0] == "comment" else f"{r[1]}「{_esc_txt(r[2])}」")
        return "\n".join(out) + "\n"
    delim = "\t" if opts.fmt == "tsv" else ","
    sio = io.StringIO()
    w = csv.writer(sio, delimiter=delim, lineterminator="\r\n")
    for r in rows:
        if r[0] == "comment":
            sio.write(_comment(r[1]) + "\r\n")
        else:
            w.writerow([r[1], r[2]])
    return sio.getvalue()


def export_ymm4(lines, path, opts):
    rows, report = build_rows(lines, opts)
    data = render(rows, opts)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding=opts.encoding, newline="") as f:
        f.write(data)
    os.replace(tmp, path)
    return report


def character_checklist(report):
    rows = ["Nhân vật cần có trong YMM4 (File → Character Edit), tên phải khớp 100%:", ""]
    for name, (va, style) in report["characters"].items():
        rows.append(f"  {name}    ← VOICEVOX: {va} / style: {style}")
    return "\n".join(rows) + "\n"


def render_credits(lines):
    seen, out = set(), []
    for ln in lines:
        if ln.text.strip() and ln.va and ln.va not in seen:
            seen.add(ln.va)
            out.append(f"VOICEVOX:{ln.va}")
    return "\n".join(out) + ("\n" if out else "")


def export_credits(lines, path):
    data = render_credits(lines)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="") as f:
        f.write(data)
    os.replace(tmp, path)
    return len(data.splitlines())


def load_name_map(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            d = json.load(f)
        return {str(k): str(v) for k, v in d.items()}
    except Exception:
        return {}


def save_name_map(path, mapping):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(mapping, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


MODULE_VERSION = "2.0.2"