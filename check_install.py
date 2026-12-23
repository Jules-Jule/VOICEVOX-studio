# -*- coding: utf-8 -*-
"""
check_install.py — Kiểm tra bộ file đã đủ & tương thích chưa. Chạy:  python check_install.py
(không cần engine; chỉ cần Python). Báo: file thiếu, file bị đổi tên sai (hậu tố _1 / mã hash), lỗi import.
"""
import importlib
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REQUIRED = ["voice_main_app", "voice_workers", "voice_dialogs", "voice_model", "voice_presets", "voice_runtime",
            "voice_script_io", "voice_script_modes", "voice_text", "voice_ymm4", "voice_engine", "voice_diag", "voice_analyzer",
            "voice_knowledge", "voice_cache", "voice_combo_widget", "voice_api", "auto_save", "mp3_encoder"]
# Dấu hiệu để nhận ra BẢN CŨ còn sót trong thư mục (file đủ tên nhưng chưa được thay bằng bản mới)
FEATURE_PROBES = {
    "voice_script_modes": ("suspect_headers", "Ichikumi: nhận diện tiêu đề thiếu nghề / 夫婦 (bản 2.0.1)"),
    "voice_runtime": ("enable_hang_watchdog", "watchdog ghi logs/hang.log (bản 2.0.1)"),
    "voice_workers": ("AudioPlayer", "trình phát an toàn bằng file tạm (bản 2.0.1)"),
}
OPTIONAL_LIBS = [("lameenc", "xuất MP3"), ("deep_translator", "tự dịch tên style mới"), ("pykakasi", "phiên âm VA mới")]


def main():
    ok = True
    present = {f[:-3] for f in os.listdir(HERE) if f.endswith(".py")}
    print(f"Thư mục: {HERE}\n")
    missing = [m for m in REQUIRED if m not in present]
    if missing:
        ok = False
        print("❌ THIẾU FILE:")
        for m in missing:
            cands = sorted(f for f in os.listdir(HERE) if re.fullmatch(re.escape(m) + r"(_[0-9a-zA-Z]{1,8})\.py", f))
            hint = f"  ← có file '{cands[0]}': hãy ĐỔI TÊN thành '{m}.py'" if cands else ""
            print(f"   - {m}.py{hint}")
        print()
    extra = [f for f in os.listdir(HERE) if re.fullmatch(r"(?:voice_\w+?|auto_save|mp3_encoder)_(?:\d|[0-9a-f]{6})\.py", f)]
    if extra:
        print("⚠ File có hậu tố lạ (Python KHÔNG import được tên này; cần đổi tên bỏ hậu tố):")
        for f in extra:
            print("   -", f)
        print()
    try:
        import PySide6  # noqa: F401
    except ImportError:
        ok = False
        print("❌ Chưa cài PySide6:  pip install -r requirements.txt\n")
    try:
        import requests  # noqa: F401
    except ImportError:
        ok = False
        print("❌ Chưa cài requests:  pip install -r requirements.txt\n")
    sys.path.insert(0, HERE)
    errors = []
    for m in REQUIRED:
        if m in missing:
            continue
        try:
            importlib.import_module(m)
        except Exception as e:
            errors.append((m, f"{type(e).__name__}: {e}"))
    if errors:
        ok = False
        print("❌ LỖI KHI IMPORT:")
        for m, e in errors:
            print(f"   - {m}: {e}")
        print()
    stale = []
    try:
        from voice_diag import verify_versions
        for n, v, pth in verify_versions():
            stale.append((n, f"MODULE_VERSION = {v!r} (cần khớp bản hiện tại) — {pth}"))
    except Exception:
        pass
    for m, (sym, why) in FEATURE_PROBES.items():
        if m in missing or any(e[0] == m for e in errors):
            continue
        mod = sys.modules.get(m)
        if mod is None or not hasattr(mod, sym):
            stale.append((m, why))
    try:
        import voice_workers as _w
        src = open(_w.__file__, encoding="utf-8").read()
        if "setSourceDevice" in src.replace("QIODevice (QBuffer)", ""):
            stale.append(("voice_workers", "vẫn dùng setSourceDevice (bản cũ, dễ treo sau nghe thử)"))
    except Exception:
        pass
    try:
        import voice_main_app as _a
        if "_reap_threads" not in open(_a.__file__, encoding="utf-8").read():
            stale.append(("voice_main_app", "chưa có sửa lỗi lambda/luồng (bản cũ, dễ treo)"))
    except Exception:
        pass
    if stale:
        ok = False
        print("❌ ĐANG DÙNG BẢN CŨ — các file sau CHƯA được thay bằng bản mới (thiếu: …):")
        for m, why in stale:
            print(f"   - {m}.py  → thiếu {why}")
        print("   Cách sửa: giải nén voice_app_v2.zip vào THƯ MỤC MỚI, chạy app từ đó (đừng trộn file cũ/mới).\n")
    try:
        from voice_runtime import APP_VERSION
        print(f"Phiên bản: {APP_VERSION}")
    except Exception:
        pass
    for lib, why in OPTIONAL_LIBS:
        try:
            importlib.import_module(lib)
        except ImportError:
            print(f"ℹ Chưa cài '{lib}' (tuỳ chọn — {why}): pip install {lib.replace('_', '-')}")
    print("\n" + ("✅ ĐỦ FILE VÀ IMPORT ĐƯỢC. Chạy:  python voice_main_app.py" if ok else
                  "⛔ Chưa chạy được — sửa các mục ❌ ở trên rồi chạy lại check_install.py."))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
