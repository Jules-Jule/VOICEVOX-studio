# -*- coding: utf-8 -*-
"""
va_knowledge.py — NGUỒN SỰ THẬT DUY NHẤT về giới tính / độ tuổi / style của 39 VA VOICEVOX.

- Đồng bộ 1-1 với file ghi chú `VA_desc` của dự án.
- Dữ liệu ở cấp (VA, STYLE): có style làm ĐỔI LUÔN độ tuổi
  (vd 櫻歌ミコ "ロリ" = trẻ con, "第二形態" = trưởng thành; 猫使アル "おちつき" = trưởng thành/già).
- Chỉ chứa dữ liệu thuần Python (không phụ thuộc Qt / VOICEVOX) nên test được offline.
- Muốn chỉnh tay: tạo file `va_overrides.json` cạnh chương trình (xem load_overrides()).
"""
import json
import os
import unicodedata

# Thứ tự tuổi: càng về sau càng già (dùng cho độ đậm màu và tính "tuổi lân cận")
AGES = ("child", "teen", "adult", "old")
AGE_VI = {"child": "Trẻ con", "teen": "Trẻ / Thanh thiếu niên",
          "adult": "Trưởng thành", "old": "Người già"}
GENDER_VI = {"male": "Nam", "female": "Nữ", "unknown": "Khác"}


def norm(s):
    """Chuẩn hoá NFKC + bỏ khoảng trắng đầu/cuối để so khớp tên VA/style ổn định
    (full-width/half-width, '＿', 'Ｔ', '（）' ...)."""
    return unicodedata.normalize("NFKC", s or "").strip()


def _p(gender, ages, latin, style_ages=None, flair=None, quirk=False):
    return {
        "gender": gender,                      # 'male' | 'female'
        "ages": tuple(ages),                   # tuổi mặc định của VA (phần tử đầu = tuổi chính)
        "latin": latin,
        "style_ages": {norm(k): tuple(v) for k, v in (style_ages or {}).items()},
        "flair": flair or {},                  # thưởng điểm khi văn bản có "chất" đặc trưng
        "quirk": quirk,                        # giọng đặc biệt (robot/rối): chỉ chọn khi thật hợp
    }


# ------------------------------------------------------------------
# 39 VA — khớp VA_desc. Khoá = tên JP đúng như VOICEVOX trả về.
# ------------------------------------------------------------------
_RAW_PROFILE = {
    # ---- Nữ trẻ con ----
    "ずんだもん":   _p("female", ["child"], "Zundamon", flair={"nanoda": 18}),
    "雨晴はう":     _p("female", ["child"], "Amehare Hau"),
    "春歌ナナ":     _p("female", ["child"], "Haruka Nana"),
    "猫使ビィ":     _p("female", ["child"], "Nekotsukai Bii"),
    "櫻歌ミコ":     _p("female", ["child"], "Ouka Miko",
                       style_ages={"ロリ": ["child"], "第二形態": ["adult"]}),
    # ---- Nữ trẻ ----
    "四国めたん":   _p("female", ["teen"], "Shikoku Metan"),
    "春日部つむぎ": _p("female", ["teen"], "Kasugabe Tsumugi"),
    "冥鳴ひまり":   _p("female", ["teen"], "Meimei Himari"),
    "もち子さん":   _p("female", ["teen"], "Mochiko-san"),
    "WhiteCUL":     _p("female", ["teen"], "WhiteCUL"),
    "No.7":         _p("female", ["teen"], "No.7"),
    "小夜/SAYO":    _p("female", ["teen"], "Sayo"),
    "ナースロボ＿タイプＴ": _p("female", ["teen"], "Nurse Robo Type-T", quirk=True),
    "中国うさぎ":   _p("female", ["teen"], "Chuugoku Usagi"),
    "あいえるたん": _p("female", ["teen"], "Aieru-tan"),
    "満別花丸":     _p("female", ["teen"], "Mambetsu Hanamaru"),
    "琴詠ニア":     _p("female", ["teen"], "Kotouta Nia"),
    "Voidoll":      _p("female", ["teen"], "Voidoll", quirk=True),
    "ぞん子":       _p("female", ["teen"], "ZONKO"),
    "ユーレイちゃん": _p("female", ["teen"], "Yuurei-chan"),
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
    "†聖騎士 紅桜†": _p("male", ["teen", "adult"], "Holy Knight Beni Zakura"),
    # ---- Nam trưởng thành ----
    "白上虎太郎":   _p("male", ["adult"], "Shirakami Kotarou"),
    "玄野武宏":     _p("male", ["adult"], "Kurono Takehiro"),
    "剣崎雌雄":     _p("male", ["adult"], "Kenzaki Shiyuu"),
    "雀松朱司":     _p("male", ["adult"], "Suzumematsu Shuji"),
    "離途":         _p("male", ["adult"], "Rito"),
    "黒沢冴白":     _p("male", ["adult"], "Kurosawa Saehaku"),
    "麒ヶ島宗麟":   _p("male", ["adult", "old"], "Kikashima Sourin"),
    "栗田まろん":   _p("male", ["adult", "old"], "Kurita Maron"),
    # ---- Nam già ----
    "青山龍星":     _p("male", ["old"], "Aoyama Ryusei"),
    # ---- Khác (rối nam) ----
    "ちび式じい":   _p("male", ["old"], "Chibishiki Jii", flair={"old_speech": 18}, quirk=True),
}

PROFILE = {norm(k): dict(v, name=k) for k, v in _RAW_PROFILE.items()}


def profile_of(name):
    """Tra hồ sơ VA theo tên JP (đã chuẩn hoá). Không có → None (VA mới của engine)."""
    return PROFILE.get(norm(name))


def ages_of(name, style_name=None):
    """Các độ tuổi mà (VA, style) có thể đóng — style có thể đổi tuổi so với mặc định."""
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


# ------------------------------------------------------------------
# Từ khoá style theo cảm xúc (khớp bằng "chứa" trên tên đã NFKC)
# ------------------------------------------------------------------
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

# ------------------------------------------------------------------
# Bảng dịch style JP -> VI (hạt giống). Cache JSON sẽ bổ sung phần còn thiếu.
# Gộp STYLE_VI_MAP cũ + phần dịch trong VA_desc + style phổ biến của engine.
# ------------------------------------------------------------------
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
    # --- từ VA_desc ---
    "絶望と敗北": "Tuyệt vọng và thất bại", "怒り": "Giận dữ",
    "おどおど": "Lo lắng, rụt rè", "ぬいぐるみver.": "Phiên bản thú bông",
    "人間ver.": "Phiên bản con người", "人間(怒り)ver.": "Phiên bản con người (giận dữ)",
    "鬼ver.": "Phiên bản Quỷ", "おちつき": "Điềm tĩnh", "うきうき": "Phấn khởi vui tươi",
    # --- style phổ biến khác ---
    "アナウンス": "Thông báo", "読み聞かせ": "Đọc truyện", "楽々": "Thoải mái",
    "恐怖": "Sợ hãi", "低血圧": "Uể oải", "覚醒": "Tỉnh táo", "実況": "Bình luận",
    "元気": "Hoạt bát", "つよつよ": "Mạnh mẽ", "人見知り": "Nhút nhát",
    "こわがり": "Sợ sệt", "だるそう": "Uể oải", "テンション高め": "Hứng khởi",
    "シリアス": "Nghiêm túc", "ぶりっ子": "Làm nũng", "ボーイ": "Kiểu con trai",
    "のんびり": "Thong thả", "ロリ": "Bé gái (Loli)", "第二形態": "Dạng thứ hai",
}
STYLE_VI_SEED = {norm(k): v for k, v in STYLE_VI_SEED.items()}


def load_overrides(path=None):
    """
    Nạp `va_overrides.json` (nếu có) để người dùng tự sửa mà không động vào code. Ví dụ:
    {
      "猫使アル": {"gender": "female", "ages": ["adult"], "style_ages": {"おちつき": ["old"]}},
      "青山龍星": {"ages": ["adult", "old"]}
    }
    Trả về số VA đã áp dụng. Gọi 1 lần lúc khởi động.
    """
    path = path or os.path.join(os.path.dirname(os.path.abspath(__file__)), "va_overrides.json")
    if not os.path.exists(path):
        return 0
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception as e:                     # file hỏng → bỏ qua, không làm sập app
        print(f"[va_knowledge] va_overrides.json lỗi, bỏ qua: {e}")
        return 0
    n = 0
    for name, o in data.items():
        p = PROFILE.get(norm(name))
        if not p:
            continue
        if "gender" in o:
            p["gender"] = o["gender"]
        if "ages" in o:
            p["ages"] = tuple(a for a in o["ages"] if a in AGES) or p["ages"]
        if "style_ages" in o:
            for s, ages in o["style_ages"].items():
                p["style_ages"][norm(s)] = tuple(a for a in ages if a in AGES)
        n += 1
    return n
