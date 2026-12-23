# -*- coding: utf-8 -*-
"""
va_cache.py — CACHE JSON cho tên VA / style đã dịch + NameResolver tra cứu theo ID.

Mục tiêu
  * Lần chạy đầu: dịch tên style JP→VI (từ điển hạt giống → bộ dịch tuỳ chọn) rồi LƯU vào va_name_cache.json.
  * Các lần sau: nếu "dấu vân tay" danh sách speaker của VOICEVOX không đổi → đọc thẳng từ cache,
    KHÔNG gọi dịch, KHÔNG quét lại. Engine cập nhật (thêm VA/style mới) → chỉ dịch phần MỚI.
  * Mục người dùng tự sửa (src = "manual") không bao giờ bị ghi đè.
  * Không phụ thuộc Qt → gọi an toàn trong QThread (SpeakerLoaderThread).

Cấu trúc file cache
  {
    "schema": 1, "engine_version": "0.24.1", "fingerprint": "<sha1>", "updated": "2026-11-02T10:00:00",
    "vas":    { "<tên JP chuẩn hoá>": {"jp": "...", "latin": "...", "src": "seed|auto|fallback|manual",
                                        "styles": ["ノーマル", ...]} },
    "styles": { "<tên JP chuẩn hoá>": {"jp": "...", "vi": "...", "src": "seed|auto|fallback|manual"} }
  }
  src = "fallback" nghĩa là chưa dịch được (offline/chưa cài bộ dịch) → sẽ tự thử lại lần sau.
"""
import sys
import hashlib
import json
import os
import threading
from datetime import datetime

from voice_knowledge import (AGE_VI, AGES, GENDER_VI, STYLE_VI_SEED, ages_of, gender_of,
                          latin_of, norm, profile_of)

SCHEMA = 1
_BASE_DIR = os.path.dirname(os.path.abspath(sys.executable)) if getattr(sys, "frozen", False) else os.path.dirname(os.path.abspath(__file__))
_DEFAULT_PATH = os.path.join(_BASE_DIR, "va_name_cache.json")

# ------------------------------------------------------------------
# Bộ dịch tuỳ chọn (googletrans hỏng trên Python >= 3.13 → dùng deep-translator nếu có)
# ------------------------------------------------------------------
def make_default_translator():
    """Trả về hàm jp->vi hoặc None nếu chưa cài thư viện (pip install deep-translator)."""
    try:
        from deep_translator import GoogleTranslator
        tr = GoogleTranslator(source="ja", target="vi")
        return lambda s: tr.translate(s)
    except Exception:
        return None


def _romanize(jp):
    """Phiên âm Latin cho VA mới của engine (cần pykakasi, tuỳ chọn). Lỗi → ''."""
    try:
        import pykakasi
        kks = pykakasi.kakasi()
        return " ".join(x["hepburn"].capitalize() for x in kks.convert(jp))
    except Exception:
        return ""


def fingerprint(speakers):
    """Dấu vân tay danh sách speaker/style: đổi khi engine thêm/sửa/xoá VA hoặc style."""
    rows = []
    for sp in speakers:
        sts = sorted((st.get("id"), st.get("name"), st.get("type", "talk")) for st in sp.get("styles", []))
        rows.append((sp.get("speaker_uuid", sp.get("name")), sp.get("name"), sts))
    rows.sort(key=lambda r: str(r[0]))
    return hashlib.sha1(json.dumps(rows, ensure_ascii=False, default=str).encode("utf-8")).hexdigest()


# ------------------------------------------------------------------
class VACache:
    def __init__(self, path=None, translator=None):
        self.path = path or _DEFAULT_PATH
        self.translator = translator          # callable(str)->str hoặc None
        self._lock = threading.RLock()
        self.data = {"schema": SCHEMA, "engine_version": "", "fingerprint": "", "updated": "",
                     "vas": {}, "styles": {}}
        self._load()

    # ---------- I/O an toàn ----------
    def _load(self):
        if not os.path.exists(self.path):
            return
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                d = json.load(f)
            if d.get("schema") == SCHEMA:
                self.data.update(d)
        except Exception as e:                # file hỏng → đổi tên để điều tra, tạo mới
            try:
                os.replace(self.path, self.path + ".corrupt")
            except OSError:
                pass
            print(f"[VACache] cache hỏng ({e}) → tạo lại.")

    def save(self):
        with self._lock:
            self.data["updated"] = datetime.now().isoformat(timespec="seconds")
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.data, f, ensure_ascii=False, indent=2)
            os.replace(tmp, self.path)        # ghi nguyên tử: mất điện cũng không hỏng file

    # ---------- đồng bộ với engine ----------
    def _pending(self):
        return self.translator is not None and any(
            s.get("src") == "fallback" for s in self.data["styles"].values())

    def sync(self, speakers, engine_version=""):
        """
        Gọi 1 lần sau khi tải speaker (trong thread nền). Trả về báo cáo:
        {"reused": bool, "new_styles": n, "translated": n, "failed": n}
        """
        with self._lock:
            fp = fingerprint(speakers)
            if self.data.get("fingerprint") == fp and not self._pending():
                return {"reused": True, "new_styles": 0, "translated": 0, "failed": 0}

            vas, styles = self.data["vas"], self.data["styles"]
            new = translated = failed = 0
            for sp in speakers:
                name = sp.get("name", "")
                k = norm(name)
                v = vas.get(k)
                if not v or v.get("src") not in ("manual",):
                    latin = latin_of(name)
                    src = "seed"
                    if not latin:
                        latin = (v or {}).get("latin") or _romanize(name)
                        src = "auto" if latin else "fallback"
                    if v and v.get("src") == "auto" and v.get("latin"):
                        latin, src = v["latin"], "auto"
                    vas[k] = {"jp": name, "latin": latin or name, "src": src, "styles": []}
                vas[k]["styles"] = [st.get("name", "") for st in sp.get("styles", [])
                                    if st.get("type", "talk") == "talk"]
                for st in sp.get("styles", []):
                    if st.get("type", "talk") != "talk":      # bỏ qua style hát/frame_decode
                        continue
                    sn = st.get("name", "")
                    sk = norm(sn)
                    cur = styles.get(sk)
                    if cur and (cur["src"] in ("manual", "seed", "auto")):
                        continue
                    if sk in STYLE_VI_SEED:
                        styles[sk] = {"jp": sn, "vi": STYLE_VI_SEED[sk], "src": "seed"}
                        new += 1
                        continue
                    vi, src = sn, "fallback"
                    if self.translator:
                        try:
                            out = (self.translator(sn) or "").strip()
                            if out:
                                vi, src = out, "auto"
                                translated += 1
                        except Exception:
                            failed += 1
                    else:
                        failed += 1
                    styles[sk] = {"jp": sn, "vi": vi, "src": src}
                    new += 1
            self.data["fingerprint"] = fp
            self.data["engine_version"] = engine_version or self.data.get("engine_version", "")
            self.save()
            return {"reused": False, "new_styles": new, "translated": translated, "failed": failed}

    # ---------- tra cứu ----------
    def style_vi(self, jp_name):
        s = self.data["styles"].get(norm(jp_name))
        return (s or {}).get("vi") or STYLE_VI_SEED.get(norm(jp_name)) or jp_name

    def va_latin(self, jp_name):
        v = self.data["vas"].get(norm(jp_name))
        return (v or {}).get("latin") or latin_of(jp_name)


# ------------------------------------------------------------------
class NameResolver:
    """
    Chỉ mục dựng MỘT LẦN khi tải speaker. Thay thế toàn bộ việc dò chuỗi hiển thị:
      - display ⇄ speaker, (speaker, display style) ⇄ style_id   (O(1))
      - Không bao giờ fallback âm thầm sang giọng đầu tiên: không tìm thấy → trả None để GUI báo lỗi.
      - Style trùng tên Việt trong cùng 1 VA được phân biệt bằng hậu tố "(tên JP)".
    """

    ALL = "Tất cả"

    def __init__(self, cache):
        self.cache = cache
        self.speakers = []
        self._va_disp, self._disp_va, self._by_jp = {}, {}, {}
        self._sty_disp, self._sty_by_disp, self._sty_by_id = {}, {}, {}

    # ---------- dựng chỉ mục ----------
    def build(self, speakers):
        self.speakers = [sp for sp in speakers if any(
            st.get("type", "talk") == "talk" for st in sp.get("styles", []))]
        self._va_disp.clear(); self._disp_va.clear(); self._by_jp.clear()
        self._sty_disp.clear(); self._sty_by_disp.clear(); self._sty_by_id.clear()
        for sp in self.speakers:
            uid = sp.get("speaker_uuid", sp["name"])
            disp = f"{sp['name']} / {self.cache.va_latin(sp['name'])}"
            self._va_disp[uid] = disp
            self._disp_va[disp] = sp
            self._by_jp[norm(sp["name"])] = sp
            seen = {}
            for st in sp["styles"]:
                if st.get("type", "talk") != "talk":
                    continue
                vi = self.cache.style_vi(st["name"])
                seen.setdefault(vi, []).append(st)
            for vi, group in seen.items():
                for st in group:
                    label = vi if len(group) == 1 else f"{vi} ({st['name']})"
                    self._sty_disp[(uid, st["id"])] = label
                    self._sty_by_disp[(uid, label)] = st["id"]
                    self._sty_by_id[st["id"]] = (sp, st)

    # ---------- hiển thị ----------
    def va_display(self, sp):
        return self._va_disp.get(sp.get("speaker_uuid", sp["name"]), sp["name"])

    def style_display(self, sp, st):
        return self._sty_disp.get((sp.get("speaker_uuid", sp["name"]), st["id"]), st["name"])

    def style_choices(self, sp):
        """[(chuỗi hiển thị, style_id)] của 1 VA — dùng cho cb_style / hộp chọn style."""
        return [(self.style_display(sp, st), st["id"]) for st in sp["styles"] if st.get("type", "talk") == "talk"]

    def display_for_style_id(self, style_id):
        """style_id → (va_display, style_display) hoặc (None, None)."""
        sp, st = self._sty_by_id.get(style_id, (None, None))
        return (self.va_display(sp), self.style_display(sp, st)) if sp else (None, None)

    # ---------- tra ngược ----------
    def find_speaker(self, va_display):
        if not va_display:
            return None
        sp = self._disp_va.get(va_display)
        if sp:
            return sp
        return self._by_jp.get(norm(va_display.split(" / ")[0]))

    def find_style_id(self, sp, style_display):
        if not sp or not style_display:
            return None
        uid = sp.get("speaker_uuid", sp["name"])
        sid = self._sty_by_disp.get((uid, style_display))
        if sid is not None:
            return sid
        for st in sp["styles"]:                                  # cho phép truyền thẳng tên JP
            if norm(st["name"]) == norm(style_display) and st.get("type", "talk") == "talk":
                return st["id"]
        return None

    def resolve(self, va_display, style_display):
        """(style_id | None). KHÔNG fallback ngầm — caller phải xử lý None và báo người dùng."""
        sp = self.find_speaker(va_display)
        return self.find_style_id(sp, style_display) if sp else None

    def speaker_of_style(self, style_id):
        return self._sty_by_id.get(style_id, (None, None))

    # ---------- siêu dữ liệu giới/tuổi (cho màu sắc, lọc, meta) ----------
    @staticmethod
    def gender_age(sp, st=None):
        """(gender, tuổi_chính, tuple_các_tuổi) — tuổi của STYLE nếu style đổi tuổi."""
        ages = ages_of(sp["name"], st["name"] if st else None)
        return gender_of(sp["name"]), (ages[0] if ages else None), ages

    # ---------- bộ lọc (thay cho VoiceVoxAPI.filter_speakers bị hỏng) ----------
    def filter_speakers(self, gender=ALL, age=ALL, style_vi=ALL):
        g_map = {"Nam": "male", "Nữ": "female", "unknown": "unknown", "Khác": "unknown"}
        a_map = {v: k for k, v in AGE_VI.items()}
        out = []
        for sp in self.speakers:
            g, _, ages = self.gender_age(sp)
            if gender != self.ALL and g != g_map.get(gender, gender):
                continue
            if age != self.ALL:
                want = a_map.get(age, age)
                all_ages = set(ages)
                for st in sp["styles"]:
                    all_ages |= set(ages_of(sp["name"], st["name"]))
                if want not in all_ages:
                    continue
            if style_vi != self.ALL:
                if not any(style_vi == self.cache.style_vi(st["name"]) or style_vi == st["name"]
                           for st in sp["styles"] if st.get("type", "talk") == "talk"):
                    continue
            out.append(sp)
        return out

    def all_style_filter_labels(self):
        return sorted({self.cache.style_vi(st["name"]) for sp in self.speakers for st in sp["styles"]
                       if st.get("type", "talk") == "talk"})
