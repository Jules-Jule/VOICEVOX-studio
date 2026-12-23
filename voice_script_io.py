# -*- coding: utf-8 -*-
"""
voice_script_io.py — Đọc kịch bản (.txt / .srt) thành list[LineData].

Khác bản cũ:
  * GIỮ thông tin dòng trống (`blank_before`) — cần cho chế độ Ichikumi (tách testimonial/outro).
  * Tự đoán encoding (utf-8-sig → utf-16 → cp932), không phụ thuộc pysrt (có parser SRT riêng).
  * Báo lỗi rõ ràng bằng ScriptLoadError thay vì để lỗi lọt ra slot Qt.
"""
import os
import re

from voice_model import LineData, make_line

MAX_BYTES = 20 * 1024 * 1024


class ScriptLoadError(Exception):
    pass


def read_text_file(path):
    size = os.path.getsize(path)
    if size > MAX_BYTES:
        raise ScriptLoadError(f"File quá lớn ({size // 1024 // 1024} MB). Giới hạn {MAX_BYTES // 1024 // 1024} MB.")
    raw = open(path, "rb").read()
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16")
    for enc in ("utf-8-sig", "cp932"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    raise ScriptLoadError("Không đọc được file (thử UTF-8 / UTF-16 / Shift-JIS đều thất bại).")


def parse_txt(content):
    lines, blank = [], False
    for raw in content.splitlines():
        t = raw.strip()
        if not t:
            blank = True
            continue
        lines.append(make_line(t, blank_before=blank and bool(lines)))
        blank = False
    return lines


def _join_lines(parts):
    """Nối các dòng của 1 phụ đề: tiếng Nhật nối liền, từ ngữ Latin cách 1 khoảng trắng."""
    out = ""
    for p in parts:
        if out and out[-1].isascii() and p[:1].isascii():
            out += " "
        out += p
    return out


_TIME_RX = re.compile(r"(\d{1,2}:\d{2}:\d{2}[,.]\d{1,3})\s*-->\s*(\d{1,2}:\d{2}:\d{2}[,.]\d{1,3})")


def parse_srt(content):
    out = []
    for block in re.split(r"\n\s*\n", content.replace("\r\n", "\n").replace("\r", "\n").strip()):
        rows = [r for r in block.split("\n") if r.strip()]
        ti = next((i for i, r in enumerate(rows) if _TIME_RX.search(r)), None)
        if ti is None:
            continue
        m = _TIME_RX.search(rows[ti])
        text = _join_lines([r.strip() for r in rows[ti + 1:]])
        if text:
            out.append(make_line(text, start=m.group(1), end=m.group(2), blank_before=True))
    return out


def load_script(path):
    """Trả về list[LineData]. Ném ScriptLoadError nếu lỗi."""
    if not os.path.isfile(path):
        raise ScriptLoadError(f"Không tìm thấy file: {path}")
    content = read_text_file(path)
    lines = parse_srt(content) if path.lower().endswith(".srt") else parse_txt(content)
    if not lines:
        raise ScriptLoadError("File không có dòng nội dung nào.")
    return lines

MODULE_VERSION = "2.0.2"
