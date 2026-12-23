# -*- coding: utf-8 -*-
"""
voice_runtime.py — Hạ tầng chạy app: đường dẫn, cài đặt, log, bắt lỗi toàn cục.

  * app_dir(): thư mục app (hỗ trợ cả khi đóng gói PyInstaller) — đây là `%app%` trong yêu cầu.
  * Settings: settings.json (ghi nguyên tử, có giá trị mặc định, chịu được file hỏng).
  * setup_logging(): log xoay vòng vào logs/app.log.
  * install_excepthook(): lỗi không bắt được trong slot Qt sẽ được GHI LOG + hiện hộp thoại,
    thay vì chỉ in ra console rồi im lặng (nguyên nhân gốc của kiểu lỗi "bấm mà không có gì xảy ra").
"""
import json
import logging
import os
import sys
import traceback
from logging.handlers import RotatingFileHandler

APP_NAME = "VoiceVOX Studio Editor Pro"
APP_VERSION = "2.0.2"
MODULE_VERSION = APP_VERSION


def app_dir():
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


DEFAULT_SETTINGS = {
    "auto_start_engine": True,          # tự chạy VOICEVOX Engine khi mở app
    "stop_engine_on_exit": True,        # chỉ tắt engine do CHÍNH app đã bật
    "engine_path": "",                  # để trống = tự tìm %app%\VOICEVOX_ENGINE\windows-nvidia\run.exe
    "engine_use_gpu": True,             # thêm --use_gpu khi dùng bản nvidia
    "engine_host": "http://127.0.0.1:50021",
    "engine_timeout_s": 120,
    "mode": "auto",                     # chế độ gán VA mặc định
    "ichikumi_unknown_gender": "blank", # giới tính 男女/夫婦/thiếu: blank | male | female
    "narrator_preset": "",              # tên preset Narrator hiện hành
    "engine_edge_silence": 0.05,        # pre/post phoneme của engine (s) — nhỏ để "Trễ giữa câu" chính xác
    "lead_silence": 0.0, "tail_silence": 0.0, "delay": 0.3,
    "output_format": "MP3", "mp3_bitrate": "192",
    "ymm4_format": "csv", "ymm4_encoding": "utf-8-sig", "ymm4_max_chars": 0, "ymm4_section_comments": True,
    "last_dir": "",
}


class Settings:
    def __init__(self, path=None):
        self.path = path or os.path.join(app_dir(), "settings.json")
        self.data = dict(DEFAULT_SETTINGS)
        try:
            if os.path.exists(self.path):
                with open(self.path, "r", encoding="utf-8") as f:
                    self.data.update({k: v for k, v in json.load(f).items() if k in DEFAULT_SETTINGS})
        except Exception as e:
            logging.getLogger("settings").warning("settings.json hỏng, dùng mặc định: %s", e)

    def __getitem__(self, k):
        return self.data[k]

    def __setitem__(self, k, v):
        self.data[k] = v

    def save(self):
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.path)


def setup_logging(directory=None):
    d = directory or os.path.join(app_dir(), "logs")
    os.makedirs(d, exist_ok=True)
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    if not any(isinstance(h, RotatingFileHandler) for h in root.handlers):
        h = RotatingFileHandler(os.path.join(d, "app.log"), maxBytes=1_000_000, backupCount=3, encoding="utf-8")
        h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
        root.addHandler(h)
    return os.path.join(d, "app.log")


def install_excepthook(show_dialog=None):
    """show_dialog(title, text) tuỳ chọn (GUI truyền vào QMessageBox)."""
    log = logging.getLogger("uncaught")

    def hook(exc_type, exc, tb):
        text = "".join(traceback.format_exception(exc_type, exc, tb))
        log.error("Lỗi không bắt được:\n%s", text)
        if show_dialog:
            try:
                show_dialog("Lỗi không mong muốn", f"{exc_type.__name__}: {exc}\n\nChi tiết đã ghi vào logs/app.log")
            except Exception:
                pass
    sys.excepthook = hook


_HANG_FILE = None


def enable_hang_watchdog(timeout=8.0, directory=None):
    """
    Bắt "treo": gọi hàm trả về (heartbeat) đều đặn từ LUỒNG GIAO DIỆN (QTimer 1 giây). Nếu luồng giao diện đứng
    > `timeout` giây, faulthandler TỰ GHI stack của MỌI luồng vào logs/hang.log — cho biết chính xác app đang kẹt ở đâu.
    Cũng ghi stack khi app chết do lỗi cấp thấp (segfault).
    """
    import faulthandler
    global _HANG_FILE
    d = directory or os.path.join(app_dir(), "logs")
    os.makedirs(d, exist_ok=True)
    _HANG_FILE = open(os.path.join(d, "hang.log"), "a", buffering=1, encoding="utf-8")
    faulthandler.enable(file=_HANG_FILE, all_threads=True)

    def beat():
        faulthandler.dump_traceback_later(timeout, repeat=False, file=_HANG_FILE)   # đặt lại đồng hồ đếm
    beat()
    return beat


def disable_hang_watchdog():
    import faulthandler
    faulthandler.cancel_dump_traceback_later()
