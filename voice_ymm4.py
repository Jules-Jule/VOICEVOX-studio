# -*- coding: utf-8 -*-
"""
voice_ymm4.py — Xuất kịch bản theo chuẩn YMM4 (Yukkuri Movie Maker 4) mà KHÔNG cần tạo audio.

Định dạng theo tài liệu hướng dẫn (mục 15):
  TXT : キャラクター名「セリフ」        — `「` `」` trong lời thoại phải escape thành `\\「` `\\」`
  CSV : キャラクター名,セリフ            — UTF-8, KHÔNG có dòng tiêu đề, ô có xuống dòng/dấu phẩy được bọc "..."
  TSV : キャラクター名<TAB>セリフ
  Dòng bắt đầu bằng `#` là chú thích (YMM4 bỏ qua).
Tên nhân vật phải KHỚP 100% với tên đã tạo trong YMM4 (Character Edit) → có bảng ánh xạ (VA, style) → tên nhân vật,
lưu trong ymm4_characters.json để dùng lại.

Giới hạn (do định dạng YMM4): chỉ có "tên nhân vật + lời thoại" → thông số riêng từng dòng (cao độ/âm lượng…) KHÔNG
được mang sang; hãy chỉnh bên YMM4 hoặc tạo 1 nhân vật riêng cho mỗi giọng/style cần.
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
    fmt: str = "csv"                       # txt | csv | tsv
    encoding: str = "utf-8-sig"            # utf-8-sig (có BOM, giống "CSV UTF-8" của Excel) | utf-8
    split_sentences: bool = True           # mỗi câu 1 dòng → phụ đề ngắn, dễ đọc
    max_chars: int = 0                     # >0: cắt câu dài hơn n ký tự tại 、
    section_comments: bool = True          # chèn `# 口コミ3 …` trước mỗi nhóm
    narrator_name: str = ""                # tên nhân vật YMM4 cho Narrator ("" = dùng tên VA)
    name_map: dict = field(default_factory=dict)   # "VA|style" → tên nhân vật YMM4


def map_key(va, style):
    return f"{va}|{style}"


def default_character_name(va, style):
    """Style 'ノーマル/ふつう' → tên VA; style khác → `VA（style）` để phân biệt (người dùng chỉnh được)."""
    if any(norm(x) in norm(style) for x in NORMAL_STYLES):
        return va
    return f"{va}（{style}）"


def build_name_map(lines, opts):
    """Danh sách (key, tên mặc định/đã lưu) cho mọi cặp VA/style có trong kịch bản, theo thứ tự xuất hiện."""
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
    """→ (rows, report). rows: list[('comment', str) | ('line', name, text)]."""
    names = build_name_map(lines, opts)
    rows, report, last_group = [], {"missing": [], "characters": {}, "lines": 0}, None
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
        parts = split_for_subtitle(text, opts.max_chars) if opts.split_sentences else [text]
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
    """Ghi file kịch bản YMM4. Trả về report {lines, characters, missing}. Ghi nguyên tử."""
    rows, report = build_rows(lines, opts)
    data = render(rows, opts)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding=opts.encoding, newline="") as f:
        f.write(data)
    os.replace(tmp, path)
    return report


def character_checklist(report):
    """Danh sách nhân vật cần tạo sẵn trong YMM4 (Character Edit) trước khi nhập kịch bản."""
    rows = ["Nhân vật cần có trong YMM4 (File → Character Edit), tên phải khớp 100%:", ""]
    for name, (va, style) in report["characters"].items():
        rows.append(f"  {name}    ← VOICEVOX: {va} / style: {style}")
    return "\n".join(rows) + "\n"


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
