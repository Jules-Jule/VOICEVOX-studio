# -*- coding: utf-8 -*-
"""
voice_text.py — Xử lý văn bản tiếng Nhật (thuần Python): tách câu cho TTS, bẻ dòng ≤ 40 ký tự & Kinsoku.
"""
import re

_CLOSERS = "」』）)】》〉〕\"'"
_GYOTO_KINSOKU = set("」』）)】》〉〕］｝\"'。、．，！？!?・：；…‥ー〜～ぁぃぅぇぉっゃゅょゎァィゥェォッャュョヮヵヶ々ヽヾゝゞ")
_GYOMATSU_KINSOKU = set("「『（(【《〈〔［｛\"'")

_SEC_PUNCT = "、，：；"
_REPORTING_RX = re.compile(r"^(?:という|といった|って|と|など|とか)(?:[、，])?")

_PROTECTED_PATTERNS = (
    re.compile(r"[0-9０-９〇零一二三四五六七八九十百千万億兆]+(?:歳|才|代|年|月|日|時|分|秒|円|万円|億円|人|名|回|度|個|本|枚|冊|台|軒|件|倍|％|%|割|キロ|kg|cm|mm|m)?"),
    re.compile(r"[A-Za-z0-9_.-]{2,}"),
    re.compile(r"[ァ-ヶー]{2,}"),
    re.compile(r"[一-龥々]{2,}"),
    re.compile(r"[「『（(【][^」』）)】]{1,10}[」』）)】]"),
    re.compile(r"(?:て(?:い[るた]|おり|しま[うっ]|み[るた]|き[た]|い[くっ]|おく|あ[るっ]|な[いっ])|で(?:い[るた]|しま[うっ]|み[るた])|られ[るた]|させ[るた]|まし[た]|ません|でし[た]|です|ない|なかっ[た]|だっ[た])"),
)
_KANJI_RE = re.compile(r"[一-龥々]")
_KANA_HIRA_RE = re.compile(r"[ぁ-ん]")
_KATA_RE = re.compile(r"[ァ-ヶー]")
_PHRASE_PARTICLES = ("から", "まで", "より", "ので", "のに", "けど", "けれど", "ながら", "たり", "など",
                     "は", "が", "を", "に", "で", "と", "も", "へ", "て")
_NON_WORD_START_HIRA = set("はがをにでともへのてでくすつるうむぶぬいるあなまただっゃゅょぁぃぅぇぉゎ")


def is_kinsoku_safe(left, right):
    if not left or not right:
        return True
    return (left[-1] not in _GYOMATSU_KINSOKU) and (right[0] not in _GYOTO_KINSOKU)


def split_sentences(text):
    """Tách văn bản thành các câu hoàn chỉnh (giữ dấu kết câu liên tiếp + ngoặc đóng đi kèm)."""
    text = (text or "").strip()
    if not text:
        return []
    parts, buf = [], ""
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        buf += ch
        if ch in "。！？!?":
            i += 1
            while i < n and text[i] in "。！？!?…":
                buf += text[i]
                i += 1
            while i < n and text[i] in _CLOSERS:
                buf += text[i]
                i += 1
            parts.append(buf)
            buf = ""
            continue
        if ch in _CLOSERS and parts and not buf.strip(_CLOSERS):
            parts[-1] += buf
            buf = ""
        i += 1
    if buf.strip():
        parts.append(buf.strip())
    return [p.strip() for p in parts if p.strip()]


def _split_level2_sentences(text):
    """Mức 2: tách tại 。！？!? và …… (từ 2 dấu … trở lên)."""
    text = (text or "").strip()
    if not text:
        return []
    parts, buf = [], ""
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if ch in "。！？!?" or (ch == "…" and i + 1 < n and text[i + 1] == "…"):
            buf += ch
            i += 1
            while i < n and text[i] in "。！？!?…":
                buf += text[i]
                i += 1
            while i < n and text[i] in _CLOSERS:
                buf += text[i]
                i += 1
            parts.append(buf.strip())
            buf = ""
            continue
        buf += ch
        i += 1
    if buf.strip():
        parts.append(buf.strip())
    return [p for p in parts if p]


def _split_level3_clauses(sent):
    """Mức 3: tách tại dấu phụ (、，：；) hoặc trước 「『 / sau 」』 (giữ と・って・という theo ngoặc đóng)."""
    segs, buf = [], ""
    i, n = 0, len(sent)
    while i < n:
        ch = sent[i]
        if ch in "「『" and buf and buf[-1] not in _GYOMATSU_KINSOKU:
            segs.append(buf)
            buf = ch
            i += 1
            continue
        buf += ch
        i += 1
        if ch in _SEC_PUNCT:
            while i < n and sent[i] in _CLOSERS:
                buf += sent[i]
                i += 1
            segs.append(buf)
            buf = ""
        elif ch in "」』":
            m = _REPORTING_RX.match(sent[i:])
            if m and m.group(0):
                buf += m.group(0)
                i += len(m.group(0))
            if i < n and sent[i] in _GYOTO_KINSOKU:
                continue
            segs.append(buf)
            buf = ""
    if buf:
        segs.append(buf)
    return [x for x in segs if x]


def _greedy_combine(pieces, max_line):
    """Gộp các mảnh liên tiếp thành dòng dài nhất ≤ max_line mà vẫn đảm bảo Kinsoku."""
    out, cur = [], ""
    for p in pieces:
        if not cur:
            cur = p
        elif len(cur) + len(p) <= max_line and is_kinsoku_safe(cur, p):
            cur += p
        else:
            out.append(cur)
            cur = p
    if cur:
        out.append(cur)
    return out


def _protected_mask(s):
    mask = [False] * len(s)
    for rx in _PROTECTED_PATTERNS:
        for m in rx.finditer(s):
            for k in range(m.start() + 1, m.end()):
                mask[k] = True
    return mask


def _bunsetsu_split_one(s, max_line):
    """Mức 4: chia 1 mệnh đề > max_line tại ranh giới cụm từ (bunsetsu), tránh cắt giữa từ ghép & giữ Kinsoku."""
    out = []
    cur = s
    while len(cur) > max_line:
        prot = _protected_mask(cur)
        best_pos, best_score = None, -10**9
        for allow_protected in (False, True):
            for pos in range(1, min(max_line + 1, len(cur))):
                left, right = cur[:pos], cur[pos:]
                if not is_kinsoku_safe(left, right):
                    continue
                if not allow_protected and prot[pos]:
                    continue
                sc = 1
                if left[-1] in _SEC_PUNCT:
                    sc += 14
                else:
                    matched_part = any(left.endswith(pt) for pt in _PHRASE_PARTICLES)
                    r0 = right[0]
                    word_start = bool(
                        _KANJI_RE.match(r0) or _KATA_RE.match(r0) or r0 in "「『（(" or
                        (_KANA_HIRA_RE.match(r0) and r0 not in _NON_WORD_START_HIRA)
                    )
                    if matched_part and word_start:
                        sc += 10
                    elif _KANA_HIRA_RE.match(left[-1]) and (_KANJI_RE.match(r0) or _KATA_RE.match(r0) or r0 in "「『（"):
                        sc += 6
                    elif r0 in "「『（":
                        sc += 5
                if pos < 4:
                    sc -= 8
                if len(right) < 4:
                    sc -= 4
                rank = (sc, pos)
                if best_pos is None or rank > best_score:
                    best_pos, best_score = pos, rank
            if best_pos is not None:
                break
        if best_pos is None:
            best_pos = max_line
        out.append(cur[:best_pos])
        cur = cur[best_pos:]
    if cur:
        out.append(cur)
    return out


def wrap_japanese_lines(text, max_line=40):
    """
    Bẻ dòng tiếng Nhật theo thứ tự 4 mức (MAX_LINE = 40 mặc định) + bảo vệ cụm từ + Kinsoku:
      1. <= max_line → giữ nguyên.
      2. Tách câu (。！？!?……) rồi gộp lại dài nhất có thể ≤ max_line.
      3. Câu đơn > max_line → tách tại 、，：； hoặc quanh 「」 (giữ と/って/という theo 」).
      4. Vẫn > max_line → tách tại ranh giới bunsetsu tự nhiên, không cắt giữa từ ghép/số+đơn vị/động từ+trợ động từ.
    """
    text = (text or "").strip()
    if not text:
        return []
    if max_line <= 0 or len(text) <= max_line:
        return [text]

    sents = _split_level2_sentences(text)
    packed = _greedy_combine(sents, max_line)
    out = []
    for block in packed:
        if len(block) <= max_line:
            out.append(block)
            continue
        for s in _split_level2_sentences(block):
            if len(s) <= max_line:
                out.append(s)
                continue
            clauses = _greedy_combine(_split_level3_clauses(s), max_line)
            for cl in clauses:
                if len(cl) <= max_line:
                    out.append(cl)
                else:
                    out.extend(_bunsetsu_split_one(cl, max_line))
    return [ln.strip() for ln in out if ln.strip()]


def chunk_for_tts(text, max_chars=90, first_max=45):
    """Chia câu dài thành đoạn nhỏ để phát dần: đoạn ĐẦU ngắn (<= first_max) cho nhanh nghe tiếng."""
    sents = split_sentences(text)
    if not sents:
        return []
    chunks, cur = [], ""
    for s in sents:
        lim = first_max if not chunks else max_chars
        if len(s) > lim:
            if cur:
                chunks.append(cur)
                cur = ""
            chunks.extend(_split_by_punct(s, lim))
        elif len(cur) + len(s) <= lim:
            cur += s
        else:
            if cur:
                chunks.append(cur)
            cur = s
    if cur:
        chunks.append(cur)
    return chunks


def _split_by_punct(s, lim):
    return wrap_japanese_lines(s, lim)


def split_for_subtitle(text, max_chars=80, wrap_mode="sentence"):
    """
    Tách để xuất phụ đề/YMM4:
      * wrap_mode == "pack40": áp dụng đủ 4 mức của wrap_japanese_lines(..., max_chars or 40).
      * wrap_mode == "sentence": ưu tiên mỗi câu 1 dòng; câu nào > max_chars thì bẻ bằng wrap_japanese_lines.
    """
    if wrap_mode == "pack40":
        return wrap_japanese_lines(text, max_chars if max_chars > 0 else 40)
    out = []
    for s in split_sentences(text):
        if max_chars > 0 and len(s) > max_chars:
            out.extend(wrap_japanese_lines(s, max_chars))
        else:
            out.append(s)
    return out


MODULE_VERSION = "2.0.2"