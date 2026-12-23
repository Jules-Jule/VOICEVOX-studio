# -*- coding: utf-8 -*-
"""
voice_runtime.py — Cấu hình bền vững (settings.json) + logging xoay vòng + bắt lỗi toàn cục.
"""
import faulthandler
import json
import logging
import os
import sys
import threading
import time
from logging.handlers import RotatingFileHandler

APP_NAME = "VoiceVOX Studio Editor Pro"
APP_VERSION = "2.0.2"


def app_dir():
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


class Settings:
    DEFAULTS = {
        "engine_host": "http://127.0.0.1:50021",
        "engine_path": "",
        "engine_use_gpu": True,
        "auto_start_engine": True,
        "stop_engine_on_exit": True,
        "engine_timeout_s": 120,
        "last_dir": "",
        "mode": "auto",
        "narrator_preset": "",
        "ichikumi_unknown_gender": "blank",
        "delay": 0.3,
        "lead_silence": 0.0,
        "tail_silence": 0.0,
        "engine_edge_silence": 0.05,
        "output_format": "mp3",
        "mp3_bitrate": "192",
        "ymm4_format": "csv",
        "ymm4_encoding": "utf-8-sig",
        "ymm4_max_chars": 80,
        "ymm4_section_comments": True,
        "ymm4_split_sentences": True,
        "ymm4_narrator_name": "",
        "ymm4_wrap_mode": "sentence",
        "kakiniwa_layer_mode": "perCharacter",
        "kakiniwa_split_mode": "pack40",
        "kakiniwa_max_chars": 40,
        "kakiniwa_copy_assets": True,
        "kakiniwa_stage_headers": False,
        "kakiniwa_bg_path": "",
        "kakiniwa_bgm_path": "",
        "kakiniwa_header_se": "",
    }

    def __init__(self, path=None):
        self.path = path or os.path.join(app_dir(), "settings.json")
        self.data = dict(self.DEFAULTS)
        self.load()

    def load(self):
        if not os.path.isfile(self.path):
            return
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                raw = json.load(f)
            if isinstance(raw, dict):
                self.data.update({k: raw[k] for k in self.DEFAULTS if k in raw})
        except Exception:
            logging.getLogger("runtime").warning("settings.json hỏng — dùng mặc định")

    def save(self):
        os.makedirs(os.path.dirname(os.path.abspath(self.path)) or ".", exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.path)

    def __getitem__(self, k):
        return self.data.get(k, self.DEFAULTS.get(k))

    def __setitem__(self, k, v):
        self.data[k] = v


def setup_logging(log_dir=None, level=logging.INFO):
    log_dir = log_dir or os.path.join(app_dir(), "logs")
    os.makedirs(log_dir, exist_ok=True)
    log_path = os.path.join(log_dir, "app.log")
    root = logging.getLogger()
    root.setLevel(level)
    for h in list(root.handlers):
        root.removeHandler(h)
    fh = RotatingFileHandler(log_path, maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    fh.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s"))
    root.addHandler(fh)
    return log_path


def install_excepthook(on_error=None):
    log = logging.getLogger("unhandled")

    def _hook(exc_type, exc_value, exc_tb):
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_tb)
            return
        log.critical("Lỗi chưa bắt:", exc_info=(exc_type, exc_value, exc_tb))
        if on_error:
            try:
                on_error("Lỗi không mong muốn", f"{exc_type.__name__}: {exc_value}\n\nChi tiết đã lưu ở logs/app.log.")
            except Exception:
                pass

    sys.excepthook = _hook


_WD_STOP = threading.Event()
_WD_THREAD = None


def enable_hang_watchdog(hang_s=8.0, log_dir=None):
    global _WD_THREAD
    if _WD_THREAD is not None and _WD_THREAD.is_alive():
        return lambda: None
    log_dir = log_dir or os.path.join(app_dir(), "logs")
    os.makedirs(log_dir, exist_ok=True)
    hang_path = os.path.join(log_dir, "hang.log")
    last = [time.monotonic()]
    _WD_STOP.clear()

    def heartbeat():
        last[0] = time.monotonic()

    def _watch():
        dumped = False
        while not _WD_STOP.wait(2.0):
            gap = time.monotonic() - last[0]
            if gap >= hang_s and not dumped:
                dumped = True
                try:
                    with open(hang_path, "a", encoding="utf-8") as f:
                        f.write(f"\n=== UI KHÔNG PHẢN HỒI {gap:.1f}s @ {time.strftime('%Y-%m-%d %H:%M:%S')} ===\n")
                        faulthandler.dump_traceback(file=f, all_threads=True)
                except Exception:
                    pass
            elif gap < hang_s:
                dumped = False

    _WD_THREAD = threading.Thread(target=_watch, name="HangWatchdog", daemon=True)
    _WD_THREAD.start()
    return heartbeat


def disable_hang_watchdog():
    _WD_STOP.set()


MODULE_VERSION = "2.0.2"