# -*- coding: utf-8 -*-
"""
voice_engine.py — Tìm, khởi chạy, chờ sẵn sàng và dừng VOICEVOX Engine (thuần Python).
"""
import logging
import os
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request

log = logging.getLogger("engine")

DEFAULT_HOST = "http://127.0.0.1:50021"
_REL_CANDIDATES = (
    os.path.join("VOICEVOX_ENGINE", "windows-nvidia", "run.exe"),
    os.path.join("VOICEVOX_ENGINE", "windows-directml", "run.exe"),
    os.path.join("VOICEVOX_ENGINE", "windows-cpu", "run.exe"),
    os.path.join("VOICEVOX_ENGINE", "run.exe"),
)


def _is_local_url(url):
    try:
        return (urllib.parse.urlparse(url).hostname or "") in ("127.0.0.1", "localhost", "::1")
    except Exception:
        return False


def find_engine_exe(base_dir, env=None):
    env_map = os.environ if env is None else env
    env_path = (env_map.get("VOICEVOX_ENGINE_PATH") or "").strip()
    if env_path and os.path.isfile(env_path):
        return os.path.abspath(env_path)
    for rel in _REL_CANDIDATES:
        p = os.path.join(base_dir, rel)
        if os.path.isfile(p):
            return os.path.abspath(p)
    return ""


def is_alive(host=DEFAULT_HOST, timeout=1.5):
    try:
        url = f"{host.rstrip('/')}/version"
        if _is_local_url(url):
            resp = urllib.request.build_opener(urllib.request.ProxyHandler({})).open(url, timeout=timeout)
        else:
            resp = urllib.request.urlopen(url, timeout=timeout)
        with resp:
            return resp.status == 200
    except Exception:
        return False


def _default_flags():
    return getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0


class EngineLauncher:
    def __init__(self, exe_path, host=DEFAULT_HOST, use_gpu=True, extra_args=(), popen=subprocess.Popen, command=None):
        self.exe_path = exe_path
        self.host = host.rstrip("/")
        self.use_gpu = use_gpu
        self.extra_args = tuple(extra_args)
        self._popen = popen
        self.command = list(command) if command else None
        self.proc = None
        self.started_by_us = False
        self._retried_cpu = False

    def _build_cmd(self, gpu):
        if self.command:
            return list(self.command)
        cmd = [self.exe_path]
        if gpu and ("nvidia" in self.exe_path.lower() or "directml" in self.exe_path.lower()):
            cmd.append("--use_gpu")
        cmd.extend(self.extra_args)
        return cmd

    def _spawn(self, gpu):
        cmd = self._build_cmd(gpu)
        log.info("Khởi động VOICEVOX Engine: %s", " ".join(cmd))
        cwd = None if self.command else (os.path.dirname(self.exe_path) or None)
        kw = {"cwd": cwd, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
        flags = _default_flags()
        if flags:
            kw["creationflags"] = flags
        self.proc = self._popen(cmd, **kw)
        self.started_by_us = True

    def start(self):
        if is_alive(self.host):
            log.info("VOICEVOX Engine đã chạy sẵn tại %s — dùng lại.", self.host)
            self.started_by_us = False
            return False
        if self.proc is not None and self.proc.poll() is None:
            return True
        if not self.command and (not self.exe_path or not os.path.isfile(self.exe_path)):
            raise FileNotFoundError(f"Không tìm thấy engine: {self.exe_path}")
        self._retried_cpu = False
        self._spawn(self.use_gpu)
        return True

    def wait_ready(self, timeout_s=120, interval_s=0.5, on_status=None, cancelled=lambda: False, timeout=None):
        if timeout is not None:
            timeout_s = timeout
        t0 = time.monotonic()
        last_msg = 0.0
        while not cancelled():
            if is_alive(self.host, timeout=min(2.0, interval_s + 1.0)):
                return True, "VOICEVOX Engine đã sẵn sàng."
            if self.proc is not None and self.proc.poll() is not None:
                code = self.proc.returncode
                if self.use_gpu and not self._retried_cpu and not self.command:
                    log.warning("Engine thoát (mã %s) với --use_gpu → thử lại không GPU", code)
                    self._retried_cpu = True
                    if on_status:
                        on_status("GPU không khả dụng — thử khởi động lại engine chế độ CPU…")
                    self._spawn(False)
                    continue
                return False, f"Engine thoát sớm (mã {code}). Thử mở run.exe trực tiếp để xem lỗi."
            elapsed = time.monotonic() - t0
            if elapsed >= timeout_s:
                return False, f"Chờ engine quá {int(timeout_s)}s nhưng chưa phản hồi."
            if on_status and elapsed - last_msg >= 2.0:
                last_msg = elapsed
                on_status(f"Đang chờ VOICEVOX Engine khởi động… ({int(elapsed)}s)")
            time.sleep(interval_s)
        return False, "Đã huỷ chờ engine."

    def stop(self):
        if not self.started_by_us or self.proc is None:
            return
        if self.proc.poll() is not None:
            self.proc = None
            return
        log.info("Đang tắt VOICEVOX Engine (PID %s)…", getattr(self.proc, "pid", "?"))
        try:
            if os.name == "nt" and getattr(self.proc, "pid", None):
                subprocess.run(["taskkill", "/PID", str(self.proc.pid), "/T", "/F"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               creationflags=_default_flags(), timeout=5)
            else:
                self.proc.terminate()
                self.proc.wait(timeout=5)
        except Exception:
            try:
                self.proc.kill()
            except Exception:
                pass
        finally:
            self.proc = None
            self.started_by_us = False

MODULE_VERSION = "2.0.2"