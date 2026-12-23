# -*- coding: utf-8 -*-
"""
voice_model.py — MÔ HÌNH DỮ LIỆU KỊCH BẢN (nguồn sự thật duy nhất) + UNDO/REDO

Vì sao cần: bản cũ lưu trạng thái "theo chỉ số dòng" (_line_settings[row]) và đọc/ghi thẳng vào các ô của
QTableWidget → chèn/xoá/di chuyển làm lệch thông số, Undo không khôi phục được hết. Giờ:

  * Mỗi dòng là một LineData BẤT BIẾN có `uid` ổn định (thông số, VA, style, vai trò đi theo `uid`, không theo chỉ số).
  * ScriptModel giữ danh sách dòng; MỌI thao tác sửa đều đi qua ScriptModel → tự động có Undo/Redo.
  * Undo/Redo kiểu snapshot: mỗi trạng thái là tuple tham chiếu tới các LineData bất biến → rẻ (không sao chép sâu).
  * QTableWidget chỉ là VIEW, được vẽ lại từ model.

VA/Style được lưu bằng TÊN JP chuẩn của engine (`va`, `style`), KHÔNG lưu chuỗi hiển thị hay style_id →
không vỡ khi cache dịch đổi hoặc engine đánh lại ID.
"""
import time
import uuid
from dataclasses import dataclass, field, replace, asdict

# Giá trị mặc định của các thông số theo dòng. Giá trị trùng mặc định ⇒ xoá override (dòng "không tuỳ chỉnh").
DEFAULTS = {"speed": 1.0, "pitch": 0.0, "intonation": 1.0, "volume": 1.0}
PARAM_KEYS = ("speed", "pitch", "intonation", "volume", "delay")


def new_uid():
    return uuid.uuid4().hex[:12]


@dataclass(frozen=True)
class LineData:
    uid: str
    text: str = ""
    va: str = ""                 # tên JP của VA ("" = chưa gán)
    style: str = ""              # tên JP của style
    settings: dict = field(default_factory=dict)   # override: speed/pitch/intonation/volume/delay — KHÔNG sửa tại chỗ
    narrator: bool = False       # dòng do Narrator/MC đọc (dùng cho "Đổi VA narrator")
    preset: str = ""             # tên preset đã áp (nếu có)
    section: str = ""            # "", "intro", "header", "body", "outro" (chế độ Ichikumi)
    group: int = 0               # số thứ tự testimonial (0 = ngoài testimonial)
    blank_before: bool = False   # trước dòng này có dòng trống trong file gốc
    start: str = ""              # thời gian SRT (không hiển thị, giữ lại để xuất sau này)
    end: str = ""
    note: str = ""               # ghi chú phân tích (debug)
    warn: bool = False           # cần người dùng kiểm tra (đã tô vàng)

    def with_(self, **kw):
        return replace(self, **kw)

    def has_voice(self):
        return bool(self.va and self.style)

    def to_dict(self):
        d = asdict(self)
        d["settings"] = dict(self.settings)
        return d

    @staticmethod
    def from_dict(d):
        known = {f for f in LineData.__dataclass_fields__}
        kw = {k: v for k, v in d.items() if k in known}
        kw.setdefault("uid", new_uid())
        kw["settings"] = dict(kw.get("settings") or {})
        return LineData(**kw)


def make_line(text="", **kw):
    return LineData(uid=new_uid(), text=text, **kw)


def effective(line, key, default=None):
    """Giá trị hiệu lực của 1 thông số: override của dòng, nếu không có thì mặc định."""
    if key in line.settings:
        return line.settings[key]
    return DEFAULTS.get(key, default)


# ----------------------------------------------------------------------------------
class UndoManager:
    """Undo/Redo kiểu snapshot với gộp thao tác liên tiếp (vd kéo slider = 1 bước)."""

    def __init__(self, limit=100, clock=time.monotonic, coalesce_window=1.0):
        self.limit, self._clock, self.window = limit, clock, coalesce_window
        self.reset(())

    def reset(self, snapshot):
        self._states = [tuple(snapshot)]
        self._labels = [""]
        self._pos = 0
        self._last_key, self._last_t = None, 0.0

    def push(self, snapshot, label, coalesce_key=None):
        now = self._clock()
        snapshot = tuple(snapshot)
        if (coalesce_key is not None and coalesce_key == self._last_key and now - self._last_t <= self.window
                and self._pos == len(self._states) - 1 and self._pos > 0):
            self._states[self._pos] = snapshot                      # gộp vào bước trước
        else:
            del self._states[self._pos + 1:], self._labels[self._pos + 1:]
            self._states.append(snapshot)
            self._labels.append(label)
            self._pos += 1
            if len(self._states) > self.limit + 1:
                del self._states[0], self._labels[0]
                self._pos -= 1
        self._last_key, self._last_t = coalesce_key, now

    def can_undo(self):
        return self._pos > 0

    def can_redo(self):
        return self._pos < len(self._states) - 1

    def undo_label(self):
        return self._labels[self._pos] if self.can_undo() else ""

    def redo_label(self):
        return self._labels[self._pos + 1] if self.can_redo() else ""

    def undo(self):
        if not self.can_undo():
            return None
        label = self._labels[self._pos]
        self._pos -= 1
        self._last_key = None
        return self._states[self._pos], label

    def redo(self):
        if not self.can_redo():
            return None
        self._pos += 1
        self._last_key = None
        return self._states[self._pos], self._labels[self._pos]


# ----------------------------------------------------------------------------------
class ScriptModel:
    """Danh sách dòng + toàn bộ thao tác chỉnh sửa (mỗi thao tác = 1 bước Undo)."""

    def __init__(self, clock=time.monotonic):
        self.lines = []
        self.undo_mgr = UndoManager(clock=clock)
        self.dirty = False

    # ---- trạng thái ----
    def __len__(self):
        return len(self.lines)

    def index_of(self, uid):
        for i, ln in enumerate(self.lines):
            if ln.uid == uid:
                return i
        return -1

    def uids(self, indices):
        return [self.lines[i].uid for i in indices if 0 <= i < len(self.lines)]

    def load(self, lines, record=False):
        """Nạp kịch bản mới (xoá lịch sử Undo)."""
        self.lines = list(lines)
        self.undo_mgr.reset(self.lines)
        self.dirty = False

    def clear(self):
        self.load([])

    def _commit(self, new_lines, label, coalesce_key=None):
        if tuple(new_lines) == tuple(self.lines):
            return False
        self.lines = list(new_lines)
        self.undo_mgr.push(self.lines, label, coalesce_key)
        self.dirty = True
        return True

    # ---- Undo / Redo ----
    def undo(self):
        r = self.undo_mgr.undo()
        if r:
            self.lines = list(r[0])
            self.dirty = True
            return r[1]
        return None

    def redo(self):
        r = self.undo_mgr.redo()
        if r:
            self.lines = list(r[0])
            self.dirty = True
            return r[1]
        return None

    # ---- thao tác ----
    def set_all(self, new_lines, label):
        """Thay toàn bộ nội dung (vd gán lại tự động) — 1 bước Undo."""
        return self._commit(new_lines, label)

    def replace_text(self, index, text):
        if not 0 <= index < len(self.lines):
            return False
        new = list(self.lines)
        new[index] = new[index].with_(text=text)
        return self._commit(new, "Sửa nội dung")

    def insert(self, index, count=1, template=None):
        """Chèn `count` dòng trống tại vị trí `index` (0..len). `template` (LineData) → dòng mới thừa hưởng
        VA/style/narrator/thông số để xuất được ngay. Trả về list uid mới."""
        index = max(0, min(index, len(self.lines)))
        keep = {}
        if template is not None:
            keep = dict(va=template.va, style=template.style, narrator=template.narrator,
                        preset=template.preset, settings=dict(template.settings))
        fresh = [make_line("", **keep) for _ in range(count)]
        new = self.lines[:index] + fresh + self.lines[index:]
        self._commit(new, "Chèn dòng")
        return [ln.uid for ln in fresh]

    def delete(self, indices):
        drop = set(i for i in indices if 0 <= i < len(self.lines))
        if not drop:
            return False
        return self._commit([ln for i, ln in enumerate(self.lines) if i not in drop], "Xoá dòng")

    def move(self, indices, delta):
        """Dịch khối dòng chọn lên (delta=-1) / xuống (+1). Thông số đi theo uid nên không bao giờ lệch."""
        idx = sorted(set(i for i in indices if 0 <= i < len(self.lines)))
        if not idx or delta not in (-1, 1):
            return False
        if (delta < 0 and idx[0] == 0) or (delta > 0 and idx[-1] == len(self.lines) - 1):
            return False
        new = list(self.lines)
        order = idx if delta < 0 else reversed(idx)
        for i in order:
            new[i], new[i + delta] = new[i + delta], new[i]
        return self._commit(new, "Di chuyển dòng")

    def set_voice(self, indices, va, style, narrator=None, preset=None, settings=None, label="Đổi VA/Style"):
        """Gán VA/style (tên JP) cho các dòng. `settings` (nếu có) thay toàn bộ override của dòng (áp preset)."""
        new, changed = list(self.lines), False
        for i in indices:
            if not 0 <= i < len(new):
                continue
            kw = {"va": va, "style": style, "warn": False}
            if narrator is not None:
                kw["narrator"] = narrator
            if preset is not None:
                kw["preset"] = preset
            if settings is not None:
                kw["settings"] = _clean_settings(settings)
            new[i] = new[i].with_(**kw)
            changed = True
        return changed and self._commit(new, label)

    def set_settings(self, indices, label="Chỉnh thông số", coalesce=None, **kw):
        """Đặt override cho các dòng. Giá trị == mặc định ⇒ xoá override (dòng trở về 'không tuỳ chỉnh')."""
        new, changed = list(self.lines), False
        for i in indices:
            if not 0 <= i < len(new):
                continue
            s = dict(new[i].settings)
            for k, v in kw.items():
                if k in DEFAULTS and abs(float(v) - DEFAULTS[k]) < 1e-9:
                    s.pop(k, None)
                else:
                    s[k] = round(float(v), 4)
            if s != new[i].settings:
                new[i] = new[i].with_(settings=s, preset="")
                changed = True
        return changed and self._commit(new, label, coalesce_key=coalesce)

    def unset_settings(self, indices, *keys, label="Đặt lại thông số"):
        """Xoá override của các khoá chỉ định (vd double-click slider → về mặc định)."""
        new, changed = list(self.lines), False
        for i in indices:
            if 0 <= i < len(new) and any(k in new[i].settings for k in keys):
                s = {k: v for k, v in new[i].settings.items() if k not in keys}
                new[i] = new[i].with_(settings=s, preset="")
                changed = True
        return changed and self._commit(new, label)

    def clear_settings(self, indices):
        new, changed = list(self.lines), False
        for i in indices:
            if 0 <= i < len(new) and (new[i].settings or new[i].preset):
                new[i] = new[i].with_(settings={}, preset="")
                changed = True
        return changed and self._commit(new, "Xoá tuỳ chỉnh")

    def swap_narrator(self, is_narrator_fn, va, style, settings, preset):
        """Đổi giọng cho MỌI dòng narrator (1 bước Undo). Trả về số dòng đã đổi."""
        new, n = list(self.lines), 0
        for i, ln in enumerate(new):
            if is_narrator_fn(ln):
                new[i] = ln.with_(va=va, style=style, settings=_clean_settings(settings), preset=preset,
                                  narrator=True, warn=False)
                n += 1
        if n:
            self._commit(new, "Đổi VA narrator")
        return n

    def unassigned(self):
        return [i for i, ln in enumerate(self.lines) if ln.text.strip() and not ln.has_voice()]


def _clean_settings(s):
    out = {}
    for k, v in (s or {}).items():
        if k in PARAM_KEYS and not (k in DEFAULTS and abs(float(v) - DEFAULTS[k]) < 1e-9):
            out[k] = round(float(v), 4)
    return out

MODULE_VERSION = "2.0.2"
