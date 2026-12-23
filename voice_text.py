# -*- coding: utf-8 -*-
"""
voice_text.py — Tách văn bản tiếng Nhật thành câu / đoạn nhỏ (thuần Python, test offline được).

Dùng cho:
  * Nghe thử "phát dần": tổng hợp từng đoạn nhỏ, phát đoạn đầu ngay khi xong (giảm độ trễ cho đoạn văn dài).
  * Xuất audio: tách đoạn quá dài để tránh timeout của engine.
  * Xuất YMM4: tách thành các câu ngắn để phụ đề dễ đọc.
"""
import re

_SENT_END = "。！？!?…"
_CLOSERS = "」』）)】”’"
_SPLIT_RX = re.compile(r"(?<=[。！？!?])(?![」』）)】”’])\s*")


def split_sentences(text):
    """
    Tách theo 。！？!? (giữ dấu câu ở cuối câu). Dấu đóng ngoặc ngay sau dấu câu
    (vd 「…です。」) được giữ cùng câu. Không trả về chuỗi rỗng.
    """
    text = (text or "").strip()
    if not text:
        return []
    parts, buf = [], ""
    for ch in text:
        buf += ch
        if ch in "。！？!?":
            parts.append(buf)
            buf = ""
        elif ch in _CLOSERS and parts and not buf.strip(_CLOSERS):
            parts[-1] += buf          # ngoặc đóng đứng sau dấu câu → dính vào câu trước
            buf = ""
    if buf.strip():
        parts.append(buf)
    return [p.strip() for p in parts if p.strip()]


def _hard_split(s, limit):
    """Cắt chuỗi quá dài: ưu tiên tại '、' gần giới hạn nhất, không thì cắt cứng."""
    out = []
    while len(s) > limit:
        cut = s.rfind("、", 0, limit)
        cut = cut + 1 if cut > limit // 3 else limit
        out.append(s[:cut])
        s = s[cut:]
    if s:
        out.append(s)
    return out


def chunk_for_tts(text, max_chars=100, first_max=50):
    """
    Gom các câu thành đoạn ≤ max_chars; đoạn ĐẦU ngắn hơn (first_max) để bắt đầu phát sớm.
    Câu đơn lẻ dài hơn giới hạn sẽ được cắt tại '、'.
    """
    chunks, cur = [], ""
    for s in split_sentences(text):
        limit = first_max if not chunks else max_chars
        if len(s) > max_chars:
            if cur:
                chunks.append(cur)
                cur = ""
            chunks.extend(_hard_split(s, max_chars))
            continue
        if cur and len(cur) + len(s) > limit:
            chunks.append(cur)
            cur = s
        else:
            cur += s
    if cur:
        chunks.append(cur)
    return chunks


def split_for_subtitle(text, max_chars=0):
    """
    Tách cho YMM4: mỗi câu một dòng. max_chars > 0 → câu dài hơn bị cắt tại '、' (hoặc cắt cứng).
    max_chars = 0 → chỉ tách theo câu.
    """
    out = []
    for s in split_sentences(text):
        if max_chars and len(s) > max_chars:
            out.extend(_hard_split(s, max_chars))
        else:
            out.append(s)
    return out

MODULE_VERSION = "2.0.2"
