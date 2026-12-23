# -*- coding: utf-8 -*-
"""
voice_diag.py — Chẩn đoán phiên bản & dữ liệu (thuần Python, không phụ thuộc Qt).

  * verify_versions(): phát hiện THƯ MỤC LẪN file bản cũ/bản mới (nguyên nhân khiến "đã cập nhật mà lỗi vẫn y nguyên").
    Mỗi module của app có hằng MODULE_VERSION; app từ chối chạy nếu lệch.
  * build_report(): văn bản chẩn đoán (phiên bản, đường dẫn từng module, thống kê kịch bản) — gửi kèm khi báo lỗi.
"""
import importlib
import os
import platform
import sys

MODULE_VERSION = "2.0.2"
APP_MODULES = ["voice_main_app", "voice_workers", "voice_dialogs", "voice_model", "voice_presets", "voice_runtime",
               "voice_script_io", "voice_script_modes", "voice_text", "voice_ymm4", "voice_engine", "voice_diag"]
OTHER_MODULES = ["voice_analyzer", "voice_knowledge", "voice_cache", "voice_combo_widget", "voice_api", "auto_save",
                 "mp3_encoder"]


def verify_versions(expected=MODULE_VERSION, names=APP_MODULES):
    """→ list[(module, found_version|None, path)] cho các module KHÔNG khớp phiên bản mong đợi."""
    bad = []
    for n in names:
        try:
            m = sys.modules.get(n) or importlib.import_module(n)
        except Exception as e:                                  # lỗi import cũng là "không khớp"
            bad.append((n, f"lỗi import: {e}", ""))
            continue
        v = getattr(m, "MODULE_VERSION", None)
        if v != expected:
            bad.append((n, v, getattr(m, "__file__", "")))
    return bad


def build_report(app_version, lines=None, assign_report=None, mode=""):
    out = [f"VoiceVOX Studio Editor Pro v{app_version}", f"Python {platform.python_version()} · {platform.platform()}"]
    try:
        import PySide6
        out.append(f"PySide6 {PySide6.__version__}")
    except Exception:
        out.append("PySide6: không import được")
    out.append(f"Thư mục chạy: {os.path.dirname(os.path.abspath(sys.argv[0])) if sys.argv and sys.argv[0] else '?'}")
    out.append("")
    out.append("Module (phiên bản · đường dẫn):")
    for n in APP_MODULES + OTHER_MODULES:
        m = sys.modules.get(n)
        if m is None:
            out.append(f"  {n:<20} (chưa nạp)")
        else:
            out.append(f"  {n:<20} {getattr(m, 'MODULE_VERSION', '—'):<8} {getattr(m, '__file__', '?')}")
    bad = verify_versions(app_version)
    out.append("")
    out.append("Phiên bản module: " + ("ĐỒNG BỘ ✓" if not bad else "LỆCH ✗ → " + ", ".join(f"{n}={v}" for n, v, _ in bad)))
    if lines is not None:
        n = len(lines)
        out += ["", f"Kịch bản: {n} dòng · {len([l for l in lines if l.has_voice()])} đã gán · chế độ: {mode}"]
        heads = [l for l in lines if l.section == "header"]
        cand = [l for l in lines if l.text.lstrip().startswith(("口コミ", "【口コミ"))]
        out.append(f"Tiêu đề nhận diện: {len(heads)} · dòng bắt đầu bằng 口コミ: {len(cand)}")
        for l in cand:
            if l.section != "header":
                out.append(f"  ⚠ KHÔNG nhận là tiêu đề: {l.text[:50]!r}")
    if assign_report:
        out += ["", "Báo cáo gán: " + ", ".join(f"{k}={v}" for k, v in assign_report.items()
                                               if k not in ("warnings",) and not isinstance(v, (list, dict)))]
        for w in assign_report.get("warnings", [])[:20]:
            out.append("  • " + w)
    return "\n".join(out)
