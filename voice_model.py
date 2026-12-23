# -*- coding: utf-8 -*-
"""
voice_model.py — MÔ HÌNH DỮ LIỆU KỊCH BẢN (nguồn sự thật duy nhất) + UNDO/REDO
"""
import time
import uuid
from dataclasses import dataclass, field, replace, asdict

DEFAULTS = {"speed": 1.0, "pitch": 0.0, "intonation": 1.0, "volume": 1.0}
PARAM_KEYS = ("speed", "pitch", "intonation", "volume", "delay")


def new_uid():
    return uuid.uuid4().hex[:12]


@dataclass(frozen=True)
class LineData:
    uid: str
    text: str = ""
    va: str = ""
    style: str = ""
    settings: dict = field(default_factory=dict)
    narrator: bool = False
    preset: str = ""
    section: str = ""
    group: int = 0
    blank_before: bool = False
    start: str = ""
    end: str = ""
    note: str = ""
    warn: bool = False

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
    if key in line.settings:
        return line.settings[key]
    return DEFAULTS.get(key, default)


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
            self._states[self._pos] = snapshot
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


class ScriptModel:
    """Danh sách dòng + toàn bộ thao tác chỉnh sửa (mỗi thao tác = 1 bước Undo)."""

    def __init__(self, clock=time.monotonic):
        self.lines = []
        self.undo_mgr = UndoManager(clock=clock)
        self.dirty = False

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

    def set_all(self, new_lines, label):
        return self._commit(new_lines, label)

    def replace_text(self, index, text):
        if not 0 <= index < len(self.lines):
            return False
        new = list(self.lines)
        new[index] = new[index].with_(text=text)
        return self._commit(new, "Sửa nội dung")

    def insert(self, index, count=1, template=None):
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
        new, n = list(self.lines), 0
        for i, ln in enumerate(new):
            if is_narrator_fn(ln):
                new[i] = ln.with_(va=va, style=style, settings=_clean_settings(settings), preset=preset,
                                  narrator=True, warn=False)
                n += 1
        if n:
            self._commit(new, "Đổi VA narrator")
        return n

    def split_lines(self, indices, splitter_fn, zero_mid_delay=True, label="Bẻ dòng ngắn"):
        """Tách các dòng được chọn thành nhiều dòng bằng splitter_fn(text) -> list[str], giữ nguyên VA/style/vai trò."""
        target = set(i for i in indices if 0 <= i < len(self.lines))
        if not target:
            return []
        new, created_uids, changed = [], [], False
        for i, ln in enumerate(self.lines):
            if i not in target or not ln.text.strip():
                new.append(ln)
                continue
            parts = splitter_fn(ln.text)
            if len(parts) <= 1:
                new.append(ln)
                continue
            changed = True
            for k, p in enumerate(parts):
                s = dict(ln.settings)
                if zero_mid_delay and k < len(parts) - 1:
                    s["delay"] = 0.0
                child = LineData(
                    uid=new_uid(), text=p, va=ln.va, style=ln.style, settings=s,
                    narrator=ln.narrator, preset=ln.preset, section=ln.section,
                    group=ln.group, blank_before=(ln.blank_before if k == 0 else False),
                    start=ln.start if k == 0 else "", end=ln.end if k == len(parts) - 1 else "",
                    note=ln.note, warn=ln.warn,
                )
                new.append(child)
                created_uids.append(child.uid)
        if not changed:
            return []
        self._commit(new, label)
        return created_uids

    def unassigned(self):
        return [i for i, ln in enumerate(self.lines) if ln.text.strip() and not ln.has_voice()]


def _clean_settings(s):
    out = {}
    for k, v in (s or {}).items():
        if k in PARAM_KEYS and not (k in DEFAULTS and abs(float(v) - DEFAULTS[k]) < 1e-9):
            out[k] = round(float(v), 4)
    return out


MODULE_VERSION = "2.0.2"