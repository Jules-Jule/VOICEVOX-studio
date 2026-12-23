# -*- coding: utf-8 -*-
"""
voice_analyzer.py — Phân tích ngữ cảnh gán VA/Style (Pipeline scoring có trạng thái)

Pipeline:
0. Chuẩn hoá NFKC + tách nhãn nhân vật 【名前】/名前「…」 + tách thoại 「…」 khỏi lời dẫn.
1. Header cảnh (vd "口コミ1（65歳・女性）") → giới/tuổi của người kể.
2. Phân loại VĂN NÓI (kaiwa) / VĂN VIẾT (bunshou) → quyết định độ tin cậy tín hiệu.
3. Đại từ nhân xưng (có ranh giới từ).
4. Vĩ tố cuối câu (gobi) — chỉ tin mạnh khi là văn nói.
5. Mức lịch sự / từ trang trọng.
6. Cảm xúc (từ vựng + dấu câu + chỉ dẫn sân khấu) → mood.
7. Chấm điểm TỪNG CẶP (VA, style) theo giới, tuổi, mood, "chất" riêng, tính nhất quán.

API tương thích cũ:  suggest_va_style_dynamic(text, current_speakers) -> dict
API khuyến nghị:     ContextAnalyzer().analyze_script(list_text, speakers) -> list[dict]
"""
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from voice_knowledge import (
    AGES, MOOD_STYLES, NARRATION_STYLES, NORMAL_STYLES,
    norm, profile_of, ages_of, gender_of
)


# =====================================================================
# CẤU HÌNH
# =====================================================================
@dataclass
class AnalyzerConfig:
    default_gender: str = "female"      # giọng dẫn truyện mặc định
    default_age: str = "adult"
    young_max_age: int = 29             # <=29 tuổi → "teen"
    child_max_age: int = 12
    old_min_age: int = 60
    mood_threshold_kaiwa: float = 1.5   # ngưỡng đổi style theo cảm xúc (văn nói) - TĂNG để khắt khe hơn
    mood_threshold_bunshou: float = 1.8  # văn viết: khắt khe hơn
    distinct_dialogue_voice: bool = True  # thoại trong 「」 dùng VA khác với người dẫn
    enable_speaker_labels: bool = True
    sticky_bonus: float = 15.0          # thưởng giữ nguyên VA trong cùng nhân vật/cảnh - GIẢM để xoay vòng
    new_slot_usage_penalty: float = 10.0  # phạt VA đã dùng nhiều - TĂNG để xoay vòng
    strict_mode: bool = False           # chỉ gán khi confidence cao
    min_confidence: float = 0.65


# =====================================================================
# TIỆN ÍCH CHUẨN HOÁ
# =====================================================================
_KN = {
    "〇": 0, "零": 0, "一": 1, "二": 2, "三": 3, "四": 4, "五": 5,
    "六": 6, "七": 7, "八": 8, "九": 9
}


def kanji_to_int(s):
    """'六十五' → 65, '七十三' → 73, '65' → 65. Lỗi → None."""
    s = unicodedata.normalize("NFKC", s)
    if s.isdigit():
        return int(s)
    total = cur = 0
    for ch in s:
        if ch == "百":
            total += (cur or 1) * 100
            cur = 0
        elif ch == "十":
            total += (cur or 1) * 10
            cur = 0
        elif ch in _KN:
            cur = cur * 10 + _KN[ch]
        else:
            return None
    return total + cur


def _n(text):
    """Chuẩn hoá cho phân tích (KHÔNG dùng để đưa vào TTS)."""
    return unicodedata.normalize("NFKC", text or "").replace("\u3000", " ").strip()


# =====================================================================
# BẢNG TÍN HIỆU
# =====================================================================
_PART = r"(?=たち|[はがのもをにとでへやよねっゃら、,!?\s。.…~]|$)"
_CL = r"(?:^|(?<=[、。「『\s!?]))"  # đầu mệnh đề (lookbehind cố định độ dài)

# (nhãn, regex, {gender:w}, {age:w}, flags)
_PRONOUNS = [
    ("俺様",   r"俺様|おれさま|オレサマ", {"male": 1.6}, {"adult": .8, "teen": .4}, ()),
    ("俺",     r"(?<![a-zA-Z])(?:俺|おれ)(?=[\s、。!?はがのをにとでへやよねっゃら]|$)|オレ(?=[\s、。!?はがのをにとでへやよねっゃら]|$)",
     {"male": 1.3}, {"teen": .6, "adult": .6}, ()),
    ("僕",     r"(?<![下従公忠])(?:僕|ぼく)(?=[\s、。!?はがのをにとでへやよねっゃら]|$)|ボク(?=[\s、。!?はがのをにとでへやよねっゃら]|$)",
     {"male": 1.2}, {"child": .5, "teen": .8, "adult": .4}, ()),
    ("おいら", r"おいら|オイラ", {"male": 1.0}, {"child": .6, "teen": .6}, ()),
    ("儂",     r"(?:儂|わし)(?=[\s、。!?はがのをにとでへやよねっゃら]|$)|ワシ(?=[\s、。!?はがのをにとでへやよねっゃら]|$)",
     {"male": 1.4}, {"old": 1.6}, ("old_speech",)),
    ("我輩",   r"我輩|吾輩|わがはい|ワガハイ", {"male": 1.2}, {"old": .8, "adult": .5}, ("old_speech",)),
    ("拙者",   r"拙者|それがし|某(?=は|が|の)", {"male": 1.5}, {"adult": .8, "old": .4}, ("samurai",)),
    ("あたし", r"(?:あたし|アタシ)(?=[\s、。!?はがのをにとでへやよねっゃら]|$)",
     {"female": 1.0}, {"teen": .6, "adult": .5}, ()),
    ("わたくし", r"わたくし|あたくし|ワタクシ", {"female": .6}, {"adult": .6, "old": .3}, ("formal",)),
    ("わらわ", r"(?:わらわ|妾(?=は|が|の|も|を)|ワラワ)(?=[\s、。!?はがのをにとでへやよねっゃら]|$)",
     {"female": 1.2}, {"old": .9, "adult": .5}, ()),
    ("あたい", r"(?:あたい|アタイ)(?=[\s、。!?はがのをにとでへやよねっゃら]|$)",
     {"female": .8}, {"teen": .8, "child": .3}, ()),
    ("わて",   r"わて(?=[\s、。!?はがのをにとでへやよねっゃら]|$)", {"female": .6}, {"adult": .4}, ()),
    ("うち",   r"(?:^|(?<=[\s、。「『!?]))うち(?=[はがものを、]|$)",  # CHỈ match ở đầu câu hoặc sau khoảng trắng
     {"female": .5}, {"teen": .6, "adult": .3}, ()),
    ("わたし", r"(?:わたし|私)(?=[\s、。!?はがのをにとでへやよねっゃら]|$)",
     {"female": .35}, {"adult": .3}, ()),
    ("自分",   r"自分(?=は|が|の)", {"male": .2}, {}, ()),
    ("てめえ", r"てめえ|てめぇ|貴様|きさま|おのれ", {"male": 1.0}, {"teen": .4, "adult": .5}, ()),
    ("お前",   r"(?:お前|おまえ)(?=[\s、。!?はがのをにとでへやよねっゃら]|$)",
     {"male": .7}, {"teen": .3, "adult": .4}, ()),
    ("君",     r"きみ(?=[\s、。!?はがのをにとでへやよねっゃら]|$)|君(?=は|が|の|に|を|も|、)",
     {"male": .4}, {"teen": .2, "adult": .3}, ()),
]
_PRONOUNS = [(a, re.compile(b), c, d, e) for a, b, c, d, e in _PRONOUNS]

# Vĩ tố cuối câu — áp trên "tail" đã bỏ dấu câu cuối.
# (nhãn, regex, gender, age, flags)
_GOBI = [
    ("かしら",    r"かしら$", {"female": 1.5}, {"adult": .4}, ()),
    ("ですわ",    r"(?:です|ます)わ$", {"female": 1.5}, {"adult": .6}, ()),
    ("だわ/のよ", r"(?:だわ|のよ|のね|わよ|わね|ことよ)$", {"female": 1.2}, {"adult": .3, "teen": .3}, ()),
    # LOẠI BỎ "わ" vì quá ngắn và dễ nhầm
    ("てよ",      r"てよ$", {"female": .3}, {"teen": .3}, ()),
    ("ぜ/ぞ",     r"(?:だぜ|だぞ|ぜよ|ぜ|ぞ|やがる)$", {"male": 1.1}, {"teen": .3, "adult": .4}, ()),
    ("っす",      r"(?:っす|ッス|っすよ)$", {"male": 1.0}, {"teen": .6}, ()),
    ("だな/だろ", r"(?:だな|だろ|かよ|じゃねえ|ねえよ|ねぇよ)$", {"male": .75}, {"adult": .3}, ()),
    ("じゃ",      r"(?:のじゃ|じゃのう|じゃろう|じゃろ|じゃぞ|じゃよ|じゃ|のう|わい|ぞい|ておる)$",
     {"male": .8}, {"old": 1.6}, ("old_speech",)),
    ("ござる",    r"(?:ござる|ござろう|ござります)$", {"male": 1.2}, {"adult": .8, "old": .4}, ("samurai",)),
    ("のだ",      r"(?:なのだ|のだ)$", {"female": .2}, {"child": .7, "teen": .3}, ("nanoda",)),
    ("もん/なの", r"(?:だもん|もん|なの|でちゅ|ぴょん|にゃん|にゃ|だっちゃ)$",
     {"female": .35}, {"child": .7, "teen": .4}, ()),
    ("じゃん",    r"(?:じゃん|っしょ|だよね|ちゃう|ちゃった|ってば|やん|っけ|かも|だし)$",
     {}, {"teen": .6, "adult": .1}, ()),
]
_GOBI = [(a, re.compile(b), c, d, e) for a, b, c, d, e in _GOBI]

_FORMAL = re.compile(r"でございます|ございます|くださいませ|いたします|存じます|おります|でございました")
_POLITE_END = re.compile(r"(?:です|ます|ません|でした|ました|でしょう|ですか|ますか)$")
_CASUAL = re.compile(r"めっちゃ|マジ|まじで|やばい|ヤバ|ウケる|ガチ|うざい|キモ")

# Phân loại văn nói / văn viết
_K_TAIL = re.compile(r"(?:よね|よ|ね|な|さ|わ|ぞ|ぜ|かな|かしら|じゃん|っけ|の|ん|でしょ|だろ|ってば|もん|っす|ッス|じゃ)$")
_K_INTERJ = re.compile(r"^(?:え[っー]|あ[っー]|あの|ねえ|ねぇ|ちょっと|うん|ああ|おい|よし|ほら|さあ|まあ|もう|へえ|ふん|くっ|ちぇ|やった|わあ|きゃ|うわ)")
_K_CONTR = re.compile(r"ちゃう|ちゃった|じゃない|じゃん|てる|でる|んだ|んじゃ|っしょ|やん|なきゃ|ちゃ")
_B_FORMAL = re.compile(r"である|であった|であり|において|に対して|について|により|によって|ために|したがって|しかし|ところが|一方|さらに|ことが|ものである|ざるを得|という|ていた|ました。|でした。")
_B_PAST = re.compile(r"(?:ました|でした)(?:。|が、|ので|から|けれど)")
_KANJI = re.compile(r"[\u4e00-\u9fff]")

# Cảm xúc
_MOOD_LEX = {
    "anger":   r"怒|ふざけ|許さ|許せ|ざけんな|くそ|クソ|ちくしょう|畜生|馬鹿|バカ|うるさい|黙れ|死ね|腹立|ムカ|むかつ|憤|激怒",
    "sad":     r"悲し|哀し|泣|涙|つらい|辛い|寂し|淋し|虚し|空しい|痛感|後悔|孤独|絶望|死別|惨め|情けな|苦し|切な|申し訳",
    "joy":     r"嬉し|うれし|楽し|たのし|幸せ|しあわせ|やった|最高|ありがとう|ありがと|愉快|ワクワク|わくわく|大好き|良かった|よかった|感謝|喜",
    "fear":    r"怖|こわ|恐|ぞっと|震え|ビクビク|びくびく|不安|おびえ|怯",
    "shy":     r"あのう|えっと|えーと|どうしよう|恥ずかし|照れ",
    "whisper": r"内緒|ひそひそ|ヒソヒソ|ここだけの話|こっそり|そっと|小声",
    "calm":    r"落ち着|穏やか|のんびり|ゆっくり|安らぎ|ほっと",
    "excited": r"行くぞ|やるぞ|燃え|熱い|勝つ|負けない|頑張|がんばれ|すごい|凄い",
    "tired":   r"疲れ|だるい|ぐったり|へとへと|眠い|ねむい",
}
_MOOD_LEX = {k: re.compile(v) for k, v in _MOOD_LEX.items()}

_STAGE = re.compile(r"\(([^()]{1,12})\)")  # chỉ dẫn sân khấu sau NFKC: (囁き) (笑)
_STAGE_MOOD = [
    (r"囁|ささや|小声|ひそひそ", "whisper", 2.5),
    (r"笑", "joy", 1.5),
    (r"怒", "anger", 2.0),
    (r"泣|涙", "sad", 2.0),
    (r"叫", "excited", 2.0),
    (r"照れ|赤面", "shy", 1.5),
    (r"怖|震", "fear", 1.5),
    (r"ため息|溜息", "tired", 0.8),
]

# Header cảnh / nhãn nhân vật / tuổi tự xưng
_BR = re.compile(r"[([【]([^)）】]{2,40})[)）】]")
_AGE_U = re.compile(r"([0-9〇零一二三四五六七八九十百]{1,4})\s*(歳|才|代)")
_GEN_U = re.compile(r"男性|女性|男の子|女の子|男子|女子|おじいさん|おばあさん|少年|少女|男|女")
_SELF_AGE = re.compile(r"(?:^|[、。\s])(?:(?:私|僕|俺|わたし)は)?([0-9〇零一二三四五六七八九十百]{1,4})(?:歳|才)(?:になる|になり|です|だ|の|で)")

_LBL = [
    re.compile(r"^【([^】]{1,10})】\s*(.*)$"),
    re.compile(r"^([^\s、。!?「」『』()[]【】:：]{1,8})[:：]\s*([「『].*)$"),
    re.compile(r"^([^\s、。!?「」『』()[]【】:：]{1,8})([「『].*[」』])$"),
]
_LBL_BAD_END = "はがをにでとものへやてらば"  # FIX: "要" → "を"
_QUOTE_SPAN = re.compile(r"[「『].*?[」』]")
_PURE_QUOTE = re.compile(r"^[「『](.*)[」』]$")


@dataclass
class Scene:
    id: int = 0
    gender: str = None
    age_cat: str = None
    age_years: int = None
    header: str = ""


class Evidence:
    """Gom bằng chứng cho 1 dòng: điểm giới, điểm tuổi, điểm cảm xúc, cờ đặc trưng, lý do."""
    def __init__(self):
        self.gender, self.age, self.mood = Counter(), Counter(), Counter()
        self.flags, self.why = set(), []

    def add(self, g=None, a=None, factor=1.0, why=None, flags=()):
        for k, w in (g or {}).items():
            self.gender[k] += w * factor
        for k, w in (a or {}).items():
            self.age[k] += w * factor
        self.flags.update(flags)
        if why:
            self.why.append(why)


# =====================================================================
# PHÂN TÍCH CẤP DÒNG
# =====================================================================
def age_to_cat(years, cfg):
    if years <= cfg.child_max_age:
        return "child"
    if years <= cfg.young_max_age:
        return "teen"
    if years < cfg.old_min_age:
        return "adult"
    return "old"


def age_evidence(years, cfg, weight):
    """Tuổi số → phân bố 4 nhóm; gần ranh giới thì chia bớt sang nhóm kế bên."""
    cat = age_to_cat(years, cfg)
    ev = {cat: weight}
    bounds = [
        (cfg.child_max_age + .5, "child", "teen"),
        (cfg.young_max_age + .5, "teen", "adult"),
        (cfg.old_min_age - .5, "adult", "old"),
    ]
    for b, lo, hi in bounds:
        if abs(years - b) <= 4:
            ev[hi if cat == lo else lo] = ev.get(hi if cat == lo else lo, 0) + weight * .27
    return ev


def parse_header(t, cfg):
    """Nhận diện dòng tiêu đề cảnh kiểu '口コミ1（65歳・元介護福祉士・女性）'. Không phải header → None."""
    if len(t) > 80:
        return None
    for m in _BR.finditer(t):
        if m.start() > 30:
            break
        inner = m.group(1)
        am, gm = _AGE_U.search(inner), _GEN_U.search(inner)
        if not (am and gm):
            continue
        yrs = kanji_to_int(am.group(1))
        if yrs is None:
            continue
        if am.group(2) == "代":
            yrs += 4
        g = "male" if gm.group(0) in ("男性", "男の子", "男子", "おじいさん", "少年", "男") else "female"
        return {"gender": g, "years": yrs, "cat": age_to_cat(yrs, cfg), "text": inner}
    return None


def detect_register(core, is_quote):
    """Trả về ('kaiwa'|'bunshou', điểm_chênh). Dựa trên nhiều tín hiệu."""
    k = b = 0.0
    L = len(core)
    if is_quote:
        k += 1.8
    if L <= 30:
        k += .8
    if L <= 12:
        k += .4
    tail = re.sub(r"[\s!?.~…・。、「」『』()\[\]♪♡♥☆★w笑ー-]+$", "", core)
    if _K_TAIL.search(tail) and not _POLITE_END.search(tail):
        k += 1.2
    if _K_INTERJ.search(core):
        k += 1.0
    k += min(1.5, .5 * (core.count("!") + core.count("?")))
    if re.search(r"[ぁ-んァ-ン]ー", core):
        k += .4
    k += min(1.0, .5 * len(_K_CONTR.findall(core)))
    if _CASUAL.search(core):
        k += .6
    if re.search(r"(?<![A-Za-z])w+(?![A-Za-z])|笑$", core):
        k += .6
    if L >= 60:
        b += 1.5
    if L >= 100:
        b += .8
    b += min(3.0, .5 * len(_B_FORMAL.findall(core)))
    if core.count("、") >= 3:
        b += .8
    if core.count("。") >= 2:
        b += .8
    if L and len(_KANJI.findall(core)) / L > .35:
        b += .6
    if _B_PAST.search(core):
        b += .6
    if k == b == 0:
        return ("bunshou" if L > 40 else "kaiwa"), 0.0
    return ("kaiwa" if k - b >= .5 else "bunshou"), k - b


def detect_mood(raw_norm, core, reg, cfg):
    """Trả về (mood|None, strength). Dấu '...' đơn thuần KHÔNG còn bị coi là thì thầm."""
    m = Counter()
    f = 1.0 if reg == "kaiwa" else .6
    for sm in _STAGE.finditer(raw_norm):
        for pat, mood, w in _STAGE_MOOD:
            if re.search(pat, sm.group(1)):
                m[mood] += w
    for mood, rx in _MOOD_LEX.items():
        n = len(rx.findall(core))  # FIX: "c ore" → "core"
        if n:
            m[mood] += .6 * min(n, 3) * f
    ex = min(3, core.count("!"))
    if ex:
        m["excited"] += .5 * ex * (1.0 if reg == "kaiwa" else .3)
    if core.count("...") >= 2 and reg == "kaiwa":
        m["sad"] += .3
        m["shy"] += .3
    if re.search(r"[♪♡♥☆]", core):
        m["joy"] += .8
    if re.search(r"(?<![A-Za-z])w+$|笑$", core.rstrip(" !?. ")):
        m["joy"] += .6
    if not m:
        return None, 0.0
    mood, s = m.most_common(1)[0]
    thr = cfg.mood_threshold_kaiwa if reg == "kaiwa" else cfg.mood_threshold_bunshou
    return (mood, s) if s >= thr else (None, s)


# =====================================================================
# BỘ PHÂN TÍCH CÓ TRẠNG THÁI
# =====================================================================
class ContextAnalyzer:
    def __init__(self, cfg=None):
        self.cfg = cfg or AnalyzerConfig()
        self.reset()

    def reset(self):
        """Gọi khi nạp file/kịch bản mới."""
        self.scene = Scene()
        self._scene_seq = 0
        self._slots = {}                 # slot_key -> tên VA đã gán
        self._usage = Counter()          # tên VA -> số slot đã dùng
        self._chars = {}                 # nhãn nhân vật -> (Counter giới, Counter tuổi)
        self._cands, self._cands_key = [], None

    # ---------------- ứng viên (VA, style) ----------------
    def _candidates(self, speakers):
        key = (id(speakers), len(speakers))
        if key == self._cands_key:
            return self._cands
        out = []
        for sp in speakers:
            name = sp.get("name", "")
            prof = profile_of(name)
            for st in sp.get("styles", []):
                if st.get("type", "talk") != "talk":
                    continue
                sn = norm(st.get("name", ""))
                tags = {m for m, kws in MOOD_STYLES.items() if any(norm(kw) in sn for kw in kws)}
                out.append({
                    "sp": sp, "st": st, "name": name, "style": st.get("name", ""),
                    "gender": prof["gender"] if prof else "unknown",
                    "ages": ages_of(name, st.get("name")) or (("adult",) if not prof else prof["ages"]),
                    "known": bool(prof),
                    "quirk": bool(prof and prof["quirk"]),
                    "flair": prof["flair"] if prof else {},
                    "normal": any(norm(x) in sn for x in NORMAL_STYLES),
                    "narr": any(norm(x) in sn for x in NARRATION_STYLES),
                    "tags": tags,
                })
        self._cands, self._cands_key = out, key
        return out

    # ---------------- tách nhãn / thoại ----------------
    def _split(self, t):
        label = ""
        if self.cfg.enable_speaker_labels:
            for i, rx in enumerate(_LBL):
                m = rx.match(t)
                if not m:
                    continue
                lb, rest = m.group(1), m.group(2)
                if i == 2 and lb[-1] in _LBL_BAD_END:
                    continue
                if i == 0 or _PURE_QUOTE.match(rest.strip()):
                    label, t = lb, rest.strip()
                    break
        pq = _PURE_QUOTE.match(t)
        if pq:
            return label, t, pq.group(1), True
        core = _QUOTE_SPAN.sub(" ", t) if _QUOTE_SPAN.search(t) else t
        return label, t, core, False

    # ---------------- phân tích 1 dòng ----------------
    def analyze(self, text, speakers):
        cfg = self.cfg
        raw = _n(text)
        if not speakers:
            return None
        label, t, core, is_quote = self._split(raw)
        ev = Evidence()

        # (1) Header cảnh
        hd = parse_header(raw, cfg)
        if hd:
            self._scene_seq += 1
            self.scene = Scene(self._scene_seq, hd["gender"], hd["cat"], hd["years"], hd["text"])
            ev.why.append(f"header[{hd['text']}]")

        dialogue = is_quote
        sc = self.scene
        pf = .6 if dialogue else 3.0

        if sc.gender:
            ev.add({sc.gender: 1.0}, None, pf, f"scene:{sc.gender}")
        if sc.age_years is not None:
            ev.add(None, age_evidence(sc.age_years, cfg, 1.0), pf, f"scene-age:{sc.age_years}")
        elif sc.age_cat:
            ev.add(None, {sc.age_cat: 1.0}, pf)

        # (2) Nhân vật có nhãn: nhớ giới/tuổi qua các dòng
        if label and label in self._chars:
            cg, ca = self._chars[label]
            ev.add(dict(cg), dict(ca), 1.0, f"char:{label}")

        # (3) Văn nói / văn viết
        reg, _ = detect_register(core, is_quote)
        rf = 1.0 if reg == "kaiwa" else .2

        own = Evidence()  # bằng chứng riêng của dòng (để nhớ nhân vật)

        # (4) Đại từ
        for lbl, rx, g, a, fl in _PRONOUNS:
            if rx.search(core):
                own.add(g, a, 1.0, f"pron:{lbl}", fl)

        # (5) Vĩ tố cuối câu
        tail_src = _STAGE.sub("", core)
        tail = re.sub(r"[\s!?.~…・。、「」『』()\[\]♪♡♥☆★w笑ー-]+$", "", tail_src)[-10:]
        for lbl, rx, g, a, fl in _GOBI:
            if rx.search(tail):
                flags = fl if (reg == "kaiwa" or "samurai" in fl) else ()
                own.add(g, a, rf, f"gobi:{lbl}({reg[0]})", flags)

        # (6) Lịch sự / trang trọng
        if _FORMAL.search(core):
            own.add({"female": .15}, {"adult": .5, "old": .3}, 1.0, "formal", ("formal",))
        elif _POLITE_END.search(tail):
            own.add(None, {"adult": .3}, 1.0)
        if _CASUAL.search(core):
            own.add(None, {"teen": .5}, 1.0, "casual")

        # (7) Tuổi tự xưng / gợi ý hôn nhân, nghề (chỉ ở lời dẫn)
        if not is_quote:
            sm = _SELF_AGE.search(core[:40])
            if sm:
                yrs = kanji_to_int(sm.group(1))
                if yrs:
                    own.add(None, age_evidence(yrs, cfg, 2.5), 1.0, f"self-age:{yrs}")
                    if sc.age_years is None and not hd:
                        sc.age_years, sc.age_cat = yrs, age_to_cat(yrs, cfg)
            if re.search(r"妻(?=[はがとにのをも、])", core):
                own.add({"male": .35}, None, 1.0, "hint:妻")
            if re.search(r"夫(?=[はがとにのをも、])", core):
                own.add({"female": .35}, None, 1.0, "hint:夫")
            if "主婦" in core:
                own.add({"female": 1.0}, {"adult": .3}, 1.0, "hint:主婦")

        # Gộp
        for k, v in own.gender.items():
            ev.gender[k] += v
        for k, v in own.age.items():
            ev.age[k] += v
        ev.flags |= own.flags
        ev.why += own.why

        if label:
            cg, ca = self._chars.setdefault(label, (Counter(), Counter()))
            for k, v in own.gender.items():
                cg[k] += v * .7
            for k, v in own.age.items():
                ca[k] += v * .7

        # (8) Mặc định (prior rất nhẹ - GIẢM từ 0.6 → 0.2 để tránh bias)
        ev.gender[cfg.default_gender] += .2
        ev.age[cfg.default_age] += .2

        # (9) Cảm xúc
        mood, mstrength = detect_mood(raw, core, reg, cfg)

        # ---- phân phối giới / tuổi ----
        gm, gf = ev.gender["male"], ev.gender["female"]
        pm = gm / (gm + gf) if (gm + gf) > 0 else .5
        gP = {"male": pm, "female": 1 - pm}

        tot = sum(ev.age[a] for a in AGES) + .2
        aP = {a: (ev.age[a] + .05) / tot for a in AGES}

        # Làm mượt: tuổi lân cận có thể thay thế một phần
        aS = {}
        for i, a in enumerate(AGES):
            nb = (aP[AGES[i - 1]] if i > 0 else 0) + (aP[AGES[i + 1]] if i < 3 else 0)
            aS[a] = aP[a] + .35 * nb

        g_t = "male" if pm >= .5 else "female"
        a_t = max(AGES, key=lambda a: aP[a])

        # ---- slot (nhất quán VA) ----
        if label:
            slot = ("char", label)
        else:
            kind = "dlg" if (dialogue and cfg.distinct_dialogue_voice) else "narr"
            slot = (kind, sc.id, g_t, a_t)

        sticky = self._slots.get(slot)
        cands = self._candidates(speakers)
        if not cands:
            return None

        known = [c for c in cands if c["known"]] or cands
        scored = []
        for c in known:
            s = 50 * (gP.get(c["gender"], .5) if c["gender"] in gP else .5)
            s += 40 * max((aS[a] for a in c["ages"]), default=.2)

            if mood and mood in c["tags"]:
                s += 22
            elif mood and c["tags"] and not c["normal"]:
                s -= 12
            elif not mood:
                if c["normal"]:
                    s += 10
                elif reg == "bunshou" and c["narr"]:
                    s += 12
                elif reg == "bunshou" and "calm" in c["tags"]:
                    s += 6
                elif c["tags"] or c["narr"]:
                    s -= 10

            if c["quirk"]:
                s -= 12

            for fl, bonus in c["flair"].items():
                if fl in ev.flags:
                    s += bonus + (12 if c["quirk"] else 0)

            if sticky:
                if c["name"] == sticky:
                    s += cfg.sticky_bonus
            else:
                s -= cfg.new_slot_usage_penalty * self._usage[c["name"]]

            scored.append((s, c))

        scored.sort(key=lambda x: -x[0])
        best_s, best = scored[0]

        if not sticky:
            self._slots[slot] = best["name"]
            self._usage[best["name"]] += 1

        margin = (best_s - scored[1][0]) if len(scored) > 1 else best_s
        evidence_strength = abs(pm - .5) * 2 + max(aP.values())
        low_conf = (evidence_strength < 1.0) or margin < 3

        # STRICT MODE: nếu confidence quá thấp → trả về None
        if cfg.strict_mode and low_conf:
            return None

        st = best["st"]
        dbg = (f"Reg:{reg} | G:{g_t}({max(pm, 1 - pm):.2f}) A:{a_t}({aP[a_t]:.2f}) "
               f"| Mood:{mood or 'normal'} | Scene:{sc.id} | Slot:{slot[0]} | "
               + ", ".join(ev.why[:6]))

        return {
            "va_id": st["id"], "va_name": best["name"],
            "style_id": st["id"], "style_name": best["style"],
            "debug_info": dbg,
            "gender": g_t, "age": a_t, "mood": mood or "normal", "register": reg,
            "voice_ages": list(best["ages"]), "scene_id": sc.id, "speaker_label": label,
            "low_confidence": bool(low_conf), "score": round(best_s, 1),
            "top3": [(c["name"], c["style"], round(s, 1)) for s, c in scored[:3]],
        }

    def analyze_script(self, texts, speakers, progress=None):
        """
        Phân tích tuần tự cả kịch bản (CÓ TRẠNG THÁI - nhớ cảnh/nhân vật).
        Phải gọi thay vì analyze() từng dòng để có kết quả tốt nhất.

        Args:
            texts: list các chuỗi text theo thứ tự dòng
            speakers: list speaker từ VOICEVOX
            progress: optional callback(current_idx, total) để cập nhật UI

        Returns:
            list[dict] kết quả phân tích cùng thứ tự với texts
        """
        self.reset()
        out = []
        total = len(texts)
        for i, t in enumerate(texts):
            result = self.analyze(t, speakers) if (t or "").strip() else None
            out.append(result)
            if progress:
                try:
                    progress(i + 1, total)
                except Exception:
                    pass
        return out


def suggest_va_style_dynamic(text, current_speakers):
    """Giữ tương thích hàm cũ (KHÔNG nhớ cảnh/nhân vật). Dùng analyze_script() để có kết quả tốt nhất."""
    return ContextAnalyzer().analyze(text, current_speakers)