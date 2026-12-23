# -*- coding: utf-8 -*-
"""
va_knowledge.py — NGUỒN SỰ THẬT DUY NHẤT về giới tính / độ tuổi / style của 39 VA VOICEVOX.
"""
import json
import os
import sys
import unicodedata

AGES = ("child", "teen", "adult", "old")
AGE_VI = {"child": "Trẻ con", "teen": "Trẻ / Thanh thiếu niên",
          "adult": "Trưởng thành", "old": "Người già"}
GENDER_VI = {"male": "Nam", "female": "Nữ", "unknown": "Khác"}


def norm(s):
    return unicodedata.normalize("NFKC", s or "").strip()


def _p(gender, ages, latin, style_ages=None, flair=None, quirk=False):
    return {
        "gender": gender,
        "ages": tuple(ages),
        "latin": latin,
        "style_ages": {norm(k): tuple(v) for k, v in (style_ages or {}).items()},
        "flair": flair or {},
        "quirk": quirk,
    }


_RAW_PROFILE = {
    # ---- Nữ trẻ con ----
    "ずんだもん":   _p("female", ["child"], "Zundamon", flair={"nanoda": 18}),
    "雨晴はう":     _p("female", ["child"], "Amehare Hau"),
    "春歌ナナ":     _p("female", ["child"], "Haruka Nana"),
    "猫使ビィ":     _p("female", ["child"], "Nekotsukai Bi"),
    "櫻歌ミコ":     _p("female", ["child"], "Ouka Miko",
                       style_ages={"ロリ": ["child"], "第二形態": ["adult"]}),
    # ---- Nữ trẻ ----
    "四国めたん":   _p("female", ["teen"], "Shikoku Metan"),
    "春日部つむぎ": _p("female", ["teen"], "Kasukabe Tsumugi"),
    "冥鳴ひまり":   _p("female", ["teen"], "Meimei Himari"),
    "もち子さん":   _p("female", ["teen"], "Mochiko-san"),
    "WhiteCUL":     _p("female", ["teen"], "WhiteCUL"),
    "No.7":         _p("female", ["teen"], "No.7"),
    "小夜/SAYO":    _p("female", ["teen"], "Sayo"),
    "ナースロボ＿タイプＴ": _p("female", ["teen"], "Nurse Robo Type", quirk=True),
    "中国うさぎ":   _p("female", ["teen"], "Chugoku Usagi"),
    "あいえるたん": _p("female", ["teen"], "Aieru-tan"),
    "満別花丸":     _p("female", ["teen"], "Manbetsu Hanamaru"),
    "琴詠ニア":     _p("female", ["teen"], "Kotoyomi Nia"),
    "Voidoll":      _p("female", ["teen"], "Voidoll", quirk=True),
    "ぞん子":       _p("female", ["teen"], "Zonko"),
    "ユーレイちゃん": _p("female", ["teen"], "Yurei-chan"),
    "東北ずん子":   _p("female", ["teen"], "Tohoku Zunko"),
    # ---- Nữ trưởng thành ----
    "波音リツ":     _p("female", ["adult", "old"], "Namine Ritsu"),
    "九州そら":     _p("female", ["adult"], "Kyushu Sora"),
    "後鬼":         _p("female", ["adult"], "Goki"),
    "猫使アル":     _p("female", ["adult"], "Nekotsukai Aru",
                       style_ages={"おちつき": ["adult", "old"], "うきうき": ["adult"]}),
    "東北きりたん": _p("female", ["adult"], "Tohoku Kiritan"),
    "東北イタコ":   _p("female", ["adult"], "Tohoku Itako"),
    # ---- Nữ già ----
    "中部つるぎ":   _p("female", ["old"], "Chubu Tsurugi"),
    # ---- Nam trẻ ----
    "†聖騎士 紅桜†": _p("male", ["teen", "adult"], "Paladin Benizakura"),
    # ---- Nam trưởng thành ----
    "白上虎太郎":   _p("male", ["adult"], "Shirakami Kotaro"),
    "玄野武宏":     _p("male", ["adult"], "Takehiro Kurono"),
    "剣崎雌雄":     _p("male", ["adult"], "Kenzaki Mesuo"),
    "雀松朱司":     _p("male", ["adult"], "Suzumatsu Akashi"),
    "離途":         _p("male", ["adult"], "Rito"),
    "黒沢冴白":     _p("male", ["adult"], "Kurosawa Sae shiro"),
    "麒ヶ島宗麟":   _p("male", ["adult", "old"], "Kirigashima Sorin"),
    "栗田まろん":   _p("male", ["adult", "old"], "Kurita Maron"),
    # ---- Nam già ----
    "青山龍星":     _p("male", ["old"], "Aoyama Ryusei"),
    # ---- Khác (rối nam) ----
    "ちび式じい":   _p("male", ["old"], "Chibi Shiki-jii", flair={"old_speech": 18}, quirk=True),
}

PROFILE = {norm(k): dict(v, name=k) for k, v in _RAW_PROFILE.items()}


def profile_of(name):
    return PROFILE.get(norm(name))


def ages_of(name, style_name=None):
    p = profile_of(name)
    if not p:
        return ()
    if style_name:
        sa = p["style_ages"].get(norm(style_name))
        if sa:
            return sa
    return p["ages"]


def gender_of(name):
    p = profile_of(name)
    return p["gender"] if p else "unknown"


def latin_of(name):
    p = profile_of(name)
    return p["latin"] if p else ""


NORMAL_STYLES = ("ノーマル", "ふつう", "普通", "通常")
NARRATION_STYLES = ("読み聞かせ", "アナウンス", "ナレーション")
MOOD_STYLES = {
    "joy":      ("喜び", "あまあま", "たのしい", "わーい", "元気", "うきうき"),
    "anger":    ("怒り", "おこ", "ツンツン", "ツンギレ", "不機嫌", "つよつよ", "鬼"),
    "sad":      ("悲しみ", "かなしみ", "かなしい", "なみだめ", "びえーん", "泣き", "絶望"),
    "fear":     ("びくびく", "こわがり", "恐怖", "おどおど"),
    "shy":      ("おどおど", "人見知り", "ぶりっ子"),
    "whisper":  ("ささやき", "囁き", "ヒソヒソ", "内緒話"),
    "calm":     ("おちつき", "しっとり", "のんびり", "楽々"),
    "excited":  ("熱血", "覚醒", "実況", "テンション高め"),
    "tired":    ("へろへろ", "ヘロヘロ", "だるそう", "低血圧"),
    "serious":  ("シリアス",),
}

STYLE_VI_SEED = {
    "ノーマル": "Bình thường", "ふつう": "Bình thường", "普通": "Bình thường",
    "あまあま": "Ngọt ngào", "ツンツン": "Tsundere", "セクシー": "Quyến rũ",
    "ささやき": "Thì thầm", "囁き": "Thì thầm", "ヒソヒソ": "Rì rầm", "内緒話": "Thì thầm bí mật",
    "ヘロヘロ": "Lười biếng", "へろへろ": "Lười biếng", "なみだめ": "Sắp khóc",
    "クイーン": "Nữ hoàng", "喜び": "Vui vẻ", "ツンギレ": "Tsundere lạnh lùng",
    "悲しみ": "Buồn", "かなしみ": "Buồn", "かなしい": "Buồn", "わーい": "Vui mừng",
    "たのしい": "Vui vẻ", "びくびく": "Lo lắng", "おこ": "Nổi giận",
    "びえーん": "Khóc nức nở", "泣き": "Khóc", "熱血": "Nhiệt huyết", "不機嫌": "Bực bội",
    "しっとり": "Trầm lắng",
    "絶望と敗北": "Tuyệt vọng và thất bại", "怒り": "Giận dữ",
    "おどおど": "Lo lắng, rụt rè", "ぬいぐるみver.": "Phiên bản thú bông",
    "人間ver.": "Phiên bản con người", "人間(怒り)ver.": "Phiên bản con người (giận dữ)",
    "鬼ver.": "Phiên bản Quỷ", "おちつき": "Điềm tĩnh", "うきうき": "Phấn khởi vui tươi",
    "アナウンス": "Thông báo", "読み聞かせ": "Đọc truyện", "楽々": "Thoải mái",
    "恐怖": "Sợ hãi", "低血圧": "Uể oải", "覚醒": "Tỉnh táo", "実況": "Bình luận",
    "元気": "Hoạt bát", "つよつよ": "Mạnh mẽ", "人見知り": "Nhút nhát",
    "こわがり": "Sợ sệt", "だるそう": "Uể oải", "テンション高め": "Hứng khởi",
    "シリアス": "Nghiêm túc", "ぶりっ子": "Làm nũng", "ボーイ": "Kiểu con trai",
    "のんびり": "Thong thả", "ロリ": "Bé gái (Loli)", "第二形態": "Dạng thứ hai",
}
STYLE_VI_SEED = {norm(k): v for k, v in STYLE_VI_SEED.items()}


def _base_dir():
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def load_overrides(path=None):
    path = path or os.path.join(_base_dir(), "va_overrides.json")
    if not os.path.isfile(path):
        return False
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return False
    for raw_name, ov in data.items():
        if not isinstance(ov, dict):
            continue
        cur = dict(PROFILE.get(norm(raw_name), {"gender": "unknown", "ages": ("adult",), "quirk": False, "flair": {}, "style_ages": {}}))
        for k in ("gender", "ages", "quirk", "flair", "style_ages"):
            if k in ov:
                cur[k] = tuple(ov[k]) if k == "ages" else ov[k]
        PROFILE[norm(raw_name)] = cur
    return True