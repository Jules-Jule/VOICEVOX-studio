# -*- coding: utf-8 -*-
"""
voice_ymm4.py — Xuất kịch bản YMM4 + Credit VOICEVOX (thuần Python).
"""
import csv
import io
import json
import os
from dataclasses import dataclass, field

from voice_knowledge import NORMAL_STYLES, norm
from voice_text import split_for_subtitle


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
    """Sinh danh sách credit chuẩn VOICEVOX:<Tên nhân vật> theo thứ tự xuất hiện (loại trùng)."""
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