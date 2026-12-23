# -*- coding: utf-8 -*-
"""
voice_engine.py — Tự khởi chạy VOICEVOX Engine (run.exe) và chờ sẵn sàng.

Tìm run.exe theo thứ tự:
  1. settings["engine_path"]          2. biến môi trường VOICEVOX_ENGINE_PATH
  3. %app%\\VOICEVOX_ENGINE\\windows-nvidia\\run.exe   (đúng yêu cầu)
  4. các bản khác cùng thư mục: windows-directml, windows-cpu
  5. thư mục cha của %app%

Nếu engine đã chạy sẵn (port đang trả lời /version) thì DÙNG LẠI và không tắt khi thoát.
Chỉ tắt engine do chính app bật. Bản nvidia: thử `--use_gpu`; nếu tiến trình chết sớm thì tự chạy lại không GPU.
"""
import logging
import os
import subprocess
import sys
import time
import urllib.request
from urllib.parse import urlparse

log = logging.getLogger("engine")
ENGINE_FLAVORS = ("windows-nvidia", "windows-directml", "windows-cpu")


def find_engine_exe(app_dir, configured="", env=None):
    env = os.environ if env is None else env
    cands = []
    if configured:
        cands.append(configured)
    if env.get("VOICEVOX_ENGINE_PATH"):
        cands.append(env["VOICEVOX_ENGINE_PATH"])
    for base in (app_dir, os.path.dirname(app_dir)):
        for fl in ENGINE_FLAVORS:
            cands.append(os.path.join(base, "VOICEVOX_ENGINE", fl, "run.exe"))
    for c in cands:
        if c and os.path.isfile(c):
            return c
    return ""


def is_alive(host, timeout=1.5):
    try:
        with urllib.request.urlopen(host.rstrip("/") + "/version", timeout=timeout) as r:
            return r.status == 200
    except Exception:
        return False


class EngineLauncher:
    def __init__(self, exe, host="http://127.0.0.1:50021", use_gpu=True, command=None, cwd=None):
        self.exe, self.host, self.use_gpu = exe, host.rstrip("/"), use_gpu
        self.command = command            # ghi đè lệnh (dùng khi test)
        self.cwd = cwd
        self.proc = None
        self.started_by_us = False

    def _argv(self, gpu):
        if self.command:
            return list(self.command)
        u = urlparse(self.host)
        argv = [self.exe, "--host", u.hostname or "127.0.0.1", "--port", str(u.port or 50021)]
        if gpu:
            argv.append("--use_gpu")
        return argv

    def _spawn(self, gpu):
        kw = {"cwd": self.cwd or (os.path.dirname(self.exe) or None),
              "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL, "stdin": subprocess.DEVNULL}
        if sys.platform == "win32":
            kw["creationflags"] = 0x08000000        # CREATE_NO_WINDOW — không hiện cửa sổ console
        self.proc = subprocess.Popen(self._argv(gpu), **kw)
        self.started_by_us = True
        log.info("Đã chạy engine pid=%s gpu=%s", self.proc.pid, gpu)

    def start(self):
        """Khởi động không chặn. Trả False nếu engine đã chạy sẵn (dùng lại)."""
        if self.proc is not None and self.proc.poll() is None:
            return True                       # chính app đã bật rồi (đang khởi động) → không bật lần 2
        if is_alive(self.host):
            log.info("Engine đã chạy sẵn → dùng lại.")
            return False
        self._spawn(self.use_gpu and "nvidia" in (self.exe or "").lower())
        return True

    def wait_ready(self, timeout=120, on_status=None, cancelled=lambda: False, poll=0.5):
        """Chặn tới khi /version trả lời. Trả (ok, message). Gọi trong thread nền."""
        t0, retried = time.time(), False
        while time.time() - t0 < timeout:
            if cancelled():
                return False, "Đã huỷ chờ engine."
            if is_alive(self.host):
                return True, "VOICEVOX Engine đã sẵn sàng."
            if self.proc is not None and self.proc.poll() is not None:
                if not retried and self.use_gpu and "--use_gpu" in self._argv(True) and not self.command:
                    retried = True
                    if on_status:
                        on_status("Chạy GPU thất bại — thử lại bằng CPU…")
                    self._spawn(False)
                    continue
                return False, f"Engine thoát sớm (mã {self.proc.returncode}). Kiểm tra file run.exe / port."
            if on_status:
                on_status(f"Đang khởi động VOICEVOX Engine… {int(time.time() - t0)}s")
            time.sleep(poll)
        return False, f"Hết {timeout}s mà engine chưa sẵn sàng."

    def stop(self):
        """Tắt engine nếu do app bật (kể cả tiến trình con trên Windows)."""
        if not (self.started_by_us and self.proc and self.proc.poll() is None):
            return
        try:
            if sys.platform == "win32":
                subprocess.run(["taskkill", "/PID", str(self.proc.pid), "/T", "/F"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
            else:
                self.proc.terminate()
                self.proc.wait(timeout=5)
        except Exception as e:
            log.warning("Không tắt được engine: %s", e)
        self.proc = None

MODULE_VERSION = "2.0.2"
