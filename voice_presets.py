# -*- coding: utf-8 -*-
"""
voice_presets.py — Kho preset giọng (VA + style + thông số) lưu trong presets.json.

  * Lưu VA/Style bằng TÊN JP (`va`, `style`) — không phụ thuộc chuỗi hiển thị/cache dịch.
  * Tự nâng cấp preset cũ (chỉ có `va_disp`/`style_disp`) khi đã có NameResolver.
  * Preset có tên chứa "narrator" / "MC" / "ナレーター" ⇒ giọng Narrator (xem voice_script_modes).
  * Ghi file nguyên tử (tmp + os.replace); file hỏng được đổi tên .corrupt thay vì làm sập app.
"""
import json
import os

from voice_model import DEFAULTS
from voice_script_modes import VoiceRef, is_narrator_name

PARAMS = ("speed", "pitch", "intonation", "volume")


class PresetStore:
    def __init__(self, path):
        self.path = path
        self.items = []
        self.load()

    def load(self):
        self.items = []
        if not os.path.exists(self.path):
            return
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                data = json.load(f)
            self.items = [p for p in data if isinstance(p, dict) and p.get("name")]
        except Exception as e:
            try:
                os.replace(self.path, self.path + ".corrupt")
            except OSError:
                pass
            print(f"[Presets] presets.json hỏng ({e}) → bắt đầu danh sách mới.")

    def save(self):
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.items, f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.path)

    # ---- truy vấn ----
    def names(self):
        return [p["name"] for p in self.items]

    def get(self, name):
        return next((p for p in self.items if p["name"] == name), None)

    def narrator_names(self):
        return [n for n in self.names() if is_narrator_name(n)]

    # ---- sửa ----
    def upsert(self, name, va, style, params=None, va_disp="", style_disp=""):
        p = {"name": name.strip(), "va": va, "style": style, "va_disp": va_disp, "style_disp": style_disp}
        for k in PARAMS:
            p[k] = float((params or {}).get(k, DEFAULTS[k]))
        for i, old in enumerate(self.items):
            if old["name"] == p["name"]:
                self.items[i] = p
                break
        else:
            self.items.append(p)
        self.save()
        return p

    def delete(self, name):
        n = len(self.items)
        self.items = [p for p in self.items if p["name"] != name]
        if len(self.items) != n:
            self.save()
            return True
        return False

    # ---- nâng cấp preset cũ ----
    def ensure_canonical(self, resolver):
        """Điền `va`/`style` (tên JP) cho preset cũ chỉ có chuỗi hiển thị. Trả về số preset đã nâng cấp."""
        changed = 0
        for p in self.items:
            if p.get("va") and p.get("style"):
                continue
            sp = resolver.find_speaker(p.get("va_disp", ""))
            sid = resolver.find_style_id(sp, p.get("style_disp", "")) if sp else None
            if sp and sid is not None:
                st = next((s for s in sp["styles"] if s["id"] == sid), None)
                if st:
                    p["va"], p["style"] = sp["name"], st["name"]
                    changed += 1
        if changed:
            self.save()
        return changed

    # ---- chuyển thành VoiceRef ----
    def to_ref(self, name):
        p = self.get(name)
        if not p or not p.get("va") or not p.get("style"):
            return None
        settings = {k: float(p[k]) for k in PARAMS if k in p and abs(float(p[k]) - DEFAULTS[k]) > 1e-9}
        return VoiceRef(va=p["va"], style=p["style"], settings=settings, preset=p["name"])

MODULE_VERSION = "2.0.2"
