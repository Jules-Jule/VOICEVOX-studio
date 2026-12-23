# -*- coding: utf-8 -*-
"""
voice_workers.py — Thread nền + trình phát (bản v2)
"""
import hashlib
import io
import logging
import os
import shutil
import sys
import tempfile
import threading
import time
import wave
from collections import OrderedDict, deque

from PySide6.QtCore import QObject, QThread, QTimer, QUrl, Signal
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer

from voice_api import VoiceVoxConnectionError, VoiceVoxError
from voice_text import chunk_for_tts

try:
    from mp3_encoder import wav_to_mp3
    HAS_MP3 = True
except ImportError:
    wav_to_mp3 = None
    HAS_MP3 = False

log = logging.getLogger("workers")


class _Cancelled(Exception):
    pass


def silence_frames(seconds, fmt):
    nch, sw, fr = fmt
    return b"\x00" * (int(max(0.0, seconds) * fr) * sw * nch)


def read_wav(wav_bytes):
    """→ ((nch, sampwidth, framerate), frames)"""
    with wave.open(io.BytesIO(wav_bytes), "rb") as w:
        return (w.getnchannels(), w.getsampwidth(), w.getframerate()), w.readframes(w.getnframes())


def make_wav(fmt, frames):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(fmt[0]); w.setsampwidth(fmt[1]); w.setframerate(fmt[2])
        w.writeframes(frames)
    return buf.getvalue()


class AudioCache:
    """LRU theo dung lượng (mặc định 96 MB), an toàn đa luồng."""

    def __init__(self, max_bytes=96 * 1024 * 1024):
        self.max_bytes, self._size = max_bytes, 0
        self._d, self._lock = OrderedDict(), threading.Lock()

    @staticmethod
    def key(text, style_id, speed, pitch, intonation, volume, pre, post):
        raw = f"{style_id}|{speed:.3f}|{pitch:.3f}|{intonation:.3f}|{volume:.3f}|{pre}|{post}|{text}"
        return hashlib.sha1(raw.encode("utf-8")).hexdigest()

    def get(self, k):
        with self._lock:
            v = self._d.get(k)
            if v is not None:
                self._d.move_to_end(k)
            return v

    def put(self, k, v):
        with self._lock:
            if k in self._d:
                self._size -= len(self._d[k])
            self._d[k] = v
            self._size += len(v)
            while self._size > self.max_bytes and len(self._d) > 1:
                _, old = self._d.popitem(last=False)
                self._size -= len(old)

    def clear(self):
        with self._lock:
            self._d.clear()
            self._size = 0


def synth_chunk(api, text, row, cache=None, retries=3, cancelled=lambda: False):
    p = (row.get("speed", 1.0), row.get("pitch", 0.0), row.get("intonation", 1.0), row.get("volume", 1.0))
    pre, post = row.get("pre_silence"), row.get("post_silence")
    k = AudioCache.key(text, row["style_id"], *p, pre, post) if cache else None
    if cache:
        hit = cache.get(k)
        if hit:
            return hit
    for attempt in range(retries):
        if cancelled():
            raise _Cancelled()
        try:
            wav = api.synthesize(text, None, row["style_id"], *p, pre_silence=pre, post_silence=post)
            if cache:
                cache.put(k, wav)
            return wav
        except VoiceVoxConnectionError:
            if attempt == retries - 1:
                raise
            time.sleep(1.0 * (attempt + 1))


class _ControlledThread(QThread):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._run_evt = threading.Event()
        self._run_evt.set()
        self._cancel = False

    def pause(self):
        self._run_evt.clear()

    def resume(self):
        self._run_evt.set()

    def cancel(self):
        self._cancel = True
        self._run_evt.set()

    def is_cancelled(self):
        return self._cancel

    def _checkpoint(self):
        self._run_evt.wait()
        if self._cancel:
            raise _Cancelled()


class ExportThread(_ControlledThread):
    progress = Signal(int)
    line_failed = Signal(int, str)
    done = Signal(str, str)

    def __init__(self, api, lines, outdir, out_name, meta_lines=None, meta_fmt="json", meta_writer=None,
                 lead_silence=0.0, tail_silence=0.0, output_format="wav", mp3_bitrate=192, cache=None,
                 max_chunk_chars=200, parent=None):
        super().__init__(parent)
        self.api, self.lines, self.outdir, self.out_name = api, lines, outdir, out_name
        self.meta_lines, self.meta_fmt, self.meta_writer = meta_lines or [], meta_fmt, meta_writer
        self.lead, self.tail = lead_silence, tail_silence
        self.output_format, self.mp3_bitrate, self.cache, self.max_chunk = output_format, mp3_bitrate, cache, max_chunk_chars

    def run(self):
        wav_path = os.path.join(self.outdir, self.out_name + ".wav")
        part = wav_path + ".part"
        wf, fmt, failed, ok, n = None, None, [], 0, len(self.lines)
        try:
            if not self.api.is_alive():
                self.done.emit("", "Không kết nối được VOICEVOX. Hãy bật engine rồi thử lại.")
                return
            prev_delay = 0.0
            for idx, row in enumerate(self.lines):
                self._checkpoint()
                self.progress.emit(int(100 * idx / max(1, n)))
                text = (row.get("text") or "").strip()
                if not text:
                    continue
                if row.get("style_id") is None:
                    self._fail(failed, idx, "Chưa gán VA/Style hợp lệ")
                    continue
                try:
                    pieces = [read_wav(synth_chunk(self.api, c, row, self.cache, cancelled=self.is_cancelled))
                              for c in chunk_for_tts(text, self.max_chunk, self.max_chunk)]
                except VoiceVoxConnectionError:
                    raise
                except _Cancelled:
                    raise
                except (VoiceVoxError, ValueError) as e:
                    self._fail(failed, idx, str(e)[:120])
                    continue
                cur = pieces[0][0]
                if any(p[0] != cur for p in pieces):
                    self._fail(failed, idx, "Các đoạn có định dạng audio khác nhau")
                    continue
                if wf is None:
                    fmt = cur
                    wf = wave.open(part, "wb")
                    wf.setnchannels(cur[0]); wf.setsampwidth(cur[1]); wf.setframerate(cur[2])
                    if self.lead > 0:
                        wf.writeframes(silence_frames(self.lead, fmt))
                elif cur != fmt:
                    self._fail(failed, idx, f"Định dạng audio khác ({cur} ≠ {fmt})")
                    continue
                else:
                    wf.writeframes(silence_frames(prev_delay, fmt))
                for _, frames in pieces:
                    wf.writeframes(frames)
                prev_delay = float(row.get("delay", 0.0))
                ok += 1
                if idx < len(self.meta_lines):
                    self.meta_lines[idx]["status"] = "ok"
            if wf is None:
                self.done.emit("", "Không có audio nào được tạo thành công!")
                return
            if self.tail > 0:
                wf.writeframes(silence_frames(self.tail, fmt))
            wf.close(); wf = None
            main_path, msg = self._finalize(part, wav_path)
            msg = f"Đã xuất {ok}/{n} dòng → {main_path}\n" + msg
            msg += self._write_meta(failed)
            if failed:
                msg += f"\n⚠ {len(failed)} dòng lỗi: " + ", ".join(f"#{a}" for a, _ in failed[:12])
            self.progress.emit(100)
            self.done.emit(main_path, msg.strip())
        except _Cancelled:
            self.done.emit("", "Đã huỷ quá trình xuất.")
        except VoiceVoxConnectionError as e:
            self.done.emit("", f"Mất kết nối VOICEVOX giữa chừng — đã dừng. Chi tiết: {e}")
        except Exception as e:
            log.exception("Lỗi xuất audio")
            self.done.emit("", f"Lỗi xuất audio: {e}")
        finally:
            if wf is not None:
                try:
                    wf.close()
                except Exception:
                    pass
            if os.path.exists(part):
                try:
                    os.remove(part)
                except OSError:
                    pass

    def _fail(self, failed, idx, why):
        failed.append((idx + 1, why))
        if idx < len(self.meta_lines):
            self.meta_lines[idx]["status"] = "failed: " + why
        self.line_failed.emit(idx + 1, why)

    def _finalize(self, part, wav_path):
        want_mp3 = self.output_format in ("mp3", "both")
        if not want_mp3:
            os.replace(part, wav_path)
            return wav_path, ""
        mp3_path = os.path.join(self.outdir, self.out_name + ".mp3")
        try:
            if not HAS_MP3:
                raise ImportError("Chưa cài lameenc (pip install lameenc).")
            with open(part, "rb") as f:
                mp3 = wav_to_mp3(f.read(), self.mp3_bitrate)
            tmp = mp3_path + ".tmp"
            with open(tmp, "wb") as f:
                f.write(mp3)
            os.replace(tmp, mp3_path)
        except Exception as e:
            os.replace(part, wav_path)
            return wav_path, f"⚠ Không tạo được MP3 ({e}) — đã giữ bản WAV."
        if self.output_format == "both":
            os.replace(part, wav_path)
            return mp3_path, f"(kèm WAV: {wav_path})"
        return mp3_path, ""

    def _write_meta(self, failed):
        if not (self.meta_writer and self.meta_lines):
            return ""
        try:
            mp = os.path.join(self.outdir, f"{self.out_name}_meta.{self.meta_fmt}")
            self.meta_writer(self.meta_lines, mp, self.meta_fmt)
            return f"\nMeta: {mp}"
        except Exception as e:
            return f"\n(Không ghi được meta: {e})"


class PreviewThread(_ControlledThread):
    chunk_ready = Signal(bytes, int)
    status = Signal(str, int)
    done = Signal(str, int)

    def __init__(self, api, rows, session, gap=0.3, cache=None, first_chunk=45, chunk=90, parent=None):
        super().__init__(parent)
        self.api, self.rows, self.session, self.gap, self.cache = api, rows, session, gap, cache
        self.first_chunk, self.chunk = first_chunk, chunk

    def run(self):
        sent = 0
        log.info("nghe thử: bắt đầu session=%s, %d dòng", self.session, len(self.rows))
        try:
            fmt = None
            for r_i, row in enumerate(self.rows):
                self._checkpoint()
                text = (row.get("text") or "").strip()
                if not text or row.get("style_id") is None:
                    continue
                for c in chunk_for_tts(text, self.chunk, self.first_chunk):
                    self._checkpoint()
                    wav = synth_chunk(self.api, c, row, self.cache, cancelled=self.is_cancelled)
                    fmt = fmt or read_wav(wav)[0]
                    self.chunk_ready.emit(wav, self.session)
                    sent += 1
                    self.status.emit(f"Đang phát… (dòng {r_i + 1}/{len(self.rows)})", self.session)
                gap = float(row.get("delay", self.gap))
                if gap > 0 and fmt and r_i < len(self.rows) - 1:
                    self.chunk_ready.emit(make_wav(fmt, silence_frames(gap, fmt)), self.session)
            log.info("nghe thử: tổng hợp xong %d đoạn (session=%s)", sent, self.session)
            self.done.emit("Nghe thử xong." if sent else "Không có dòng hợp lệ để nghe thử.", self.session)
        except _Cancelled:
            self.done.emit("", self.session)
        except VoiceVoxConnectionError as e:
            self.done.emit(f"Mất kết nối VOICEVOX: {e}", self.session)
        except Exception as e:
            log.exception("Lỗi nghe thử")
            self.done.emit(f"Lỗi nghe thử: {e}", self.session)


class SpeakerLoaderThread(QThread):
    loaded = Signal(list, str)

    def __init__(self, api, cache, parent=None):
        super().__init__(parent)
        self.api, self.cache = api, cache

    def run(self):
        try:
            if not self.api.is_alive(3.0):
                self.loaded.emit([], "Chưa kết nối được VOICEVOX (bật engine hoặc dùng menu Công cụ → Khởi động engine).")
                return
            speakers = self.api.get_speakers()
            rep = self.cache.sync(speakers, self.api.get_version())
            note = "dùng cache" if rep["reused"] else (
                f"cập nhật cache: +{rep['new_styles']} style, dịch {rep['translated']}, lỗi {rep['failed']}")
            self.loaded.emit(speakers, f"Đã tải {len(speakers)} giọng đọc ({note}).")
        except Exception as e:
            log.exception("Lỗi tải VA")
            self.loaded.emit([], f"Lỗi tải VA: {e}")


class EngineStartThread(QThread):
    status = Signal(str)
    ready = Signal(bool, str)

    def __init__(self, launcher, timeout=120, parent=None):
        super().__init__(parent)
        self.launcher, self.timeout, self._cancel = launcher, timeout, False

    def cancel(self):
        self._cancel = True

    def run(self):
        try:
            self.launcher.start()
            ok, msg = self.launcher.wait_ready(self.timeout, on_status=self.status.emit,
                                               cancelled=lambda: self._cancel)
            self.ready.emit(ok, msg)
        except FileNotFoundError:
            self.ready.emit(False, "Không tìm thấy file chạy VOICEVOX Engine.")
        except Exception as e:
            log.exception("Lỗi chạy engine")
            self.ready.emit(False, f"Không chạy được engine: {e}")


class AssignThread(QThread):
    """Phân tích ngữ cảnh chế độ Multi trên luồng nền để không đơ giao diện với kịch bản lớn."""
    progress = Signal(int, int)
    done = Signal(list, dict, bool)

    def __init__(self, lines, speakers, analyzer, is_initial=False, parent=None):
        super().__init__(parent)
        self.lines, self.speakers, self.analyzer, self.is_initial = list(lines), speakers, analyzer, is_initial

    def run(self):
        from voice_script_modes import MODE_MULTI
        self.analyzer.reset()
        texts = [ln.text for ln in self.lines]
        results = self.analyzer.analyze_script(texts, self.speakers, progress=self.progress.emit)
        out, report = [], {"mode": MODE_MULTI, "blank": [], "low_confidence": []}
        for i, (ln, r) in enumerate(zip(self.lines, results)):
            if not r:
                out.append(ln.with_(va="", style="", narrator=False, warn=True, note="Không tìm được VA phù hợp"))
                report["blank"].append(i)
                continue
            low = bool(r.get("low_confidence"))
            if low:
                report["low_confidence"].append(i)
            out.append(ln.with_(va=r["va_name"], style=r["style_name"], narrator=False, warn=low,
                                note=r.get("debug_info", "")[:160]))
        self.done.emit(out, report, self.is_initial)


class QtAudioPlayer(QObject):
    idle = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._out = QAudioOutput(self)
        self._player = QMediaPlayer(self)
        self._player.setAudioOutput(self._out)
        self._player.mediaStatusChanged.connect(self._on_status)
        self._player.errorOccurred.connect(self._on_error)
        self._queue, self._playing, self._session = deque(), False, 0
        self._dir = tempfile.mkdtemp(prefix="voicetts_")
        self._n, self._files = 0, []

    def start_session(self, volume=1.0):
        self.stop()
        self._session += 1
        self._out.setVolume(max(0.0, min(1.0, volume)))
        return self._session

    @property
    def session(self):
        return self._session

    def enqueue(self, wav, session):
        if session != self._session or not wav:
            return
        self._queue.append(wav)
        if not self._playing:
            self._play_next()

    def _play_next(self):
        if not self._queue:
            self._playing = False
            self._purge(None)
            self.idle.emit()
            return
        wav = self._queue.popleft()
        path = os.path.join(self._dir, f"c{self._n}.wav")
        self._n += 1
        try:
            with open(path, "wb") as f:
                f.write(wav)
        except OSError as e:
            log.warning("Không ghi được file tạm để phát: %s", e)
            QTimer.singleShot(0, lambda s=self._session: self._advance(s))
            return
        self._files.append(path)
        self._playing = True
        self._player.setSource(QUrl.fromLocalFile(path))
        self._player.play()
        self._purge(keep=path)

    def _advance(self, session):
        if session == self._session and self._playing:
            self._play_next()

    def _on_status(self, status):
        MS = QMediaPlayer.MediaStatus
        if self._playing and status in (MS.EndOfMedia, MS.InvalidMedia):
            QTimer.singleShot(0, lambda s=self._session: self._advance(s))

    def _on_error(self, *args):
        log.warning("Lỗi phát âm thanh: %s", args[1:] or args)
        if self._playing:
            QTimer.singleShot(0, lambda s=self._session: self._advance(s))

    def _purge(self, keep):
        for p in list(self._files):
            if p != keep:
                try:
                    os.remove(p)
                    self._files.remove(p)
                except OSError:
                    pass

    def is_playing(self):
        return self._playing

    def stop(self):
        self._queue.clear()
        self._playing = False
        self._player.stop()
        self._player.setSource(QUrl())
        self._purge(None)

    def cleanup(self):
        self.stop()
        shutil.rmtree(self._dir, ignore_errors=True)


class WinAudioPlayer:
    """Phát WAV bằng winsound trong thread riêng; kiểm tra session trước khi phát & gộp khoảng lặng WAV."""

    def __init__(self, parent=None, winsound_mod=None):
        if winsound_mod is None:
            import winsound as winsound_mod
        self._ws = winsound_mod
        self._cv = threading.Condition()
        self._q, self._session, self._alive, self._busy = deque(), 0, True, False
        self._dir = tempfile.mkdtemp(prefix="voicetts_")
        self._n = 0
        self._th = threading.Thread(target=self._loop, name="AudioPlayback", daemon=True)
        self._th.start()

    @property
    def session(self):
        return self._session

    def start_session(self, volume=1.0):
        self.stop()
        with self._cv:
            return self._session

    def enqueue(self, wav, session):
        with self._cv:
            if session != self._session or not wav or not self._alive:
                return
            self._q.append((session, wav))
            self._cv.notify()

    def is_playing(self):
        with self._cv:
            return bool(self._q) or self._busy

    def stop(self):
        with self._cv:
            self._session += 1
            self._q.clear()
        try:
            self._ws.PlaySound(None, self._ws.SND_PURGE)
        except Exception:
            log.exception("PlaySound(PURGE) lỗi")

    def _coalesce_silence(self, sess, wav):
        try:
            fmt, frames = read_wav(wav)
        except Exception:
            return wav
        merged = False
        with self._cv:
            while self._q and self._q[0][0] == sess:
                try:
                    fmt2, frames2 = read_wav(self._q[0][1])
                except Exception:
                    break
                if fmt2 == fmt and frames2 == b"\x00" * len(frames2):
                    self._q.popleft()
                    frames += frames2
                    merged = True
                else:
                    break
        return make_wav(fmt, frames) if merged else wav

    def _loop(self):
        while True:
            with self._cv:
                while self._alive and not self._q:
                    self._cv.wait()
                if not self._alive:
                    return
                sess, wav = self._q.popleft()
                if sess != self._session:
                    continue
                self._busy = True
            wav = self._coalesce_silence(sess, wav)
            path = os.path.join(self._dir, f"c{self._n}.wav")
            self._n += 1
            try:
                with open(path, "wb") as f:
                    f.write(wav)
                with self._cv:
                    if sess != self._session or not self._alive:
                        continue
                log.info("phát đoạn %s (%d byte)", os.path.basename(path), len(wav))
                self._ws.PlaySound(path, self._ws.SND_FILENAME)
            except Exception:
                log.exception("Lỗi phát âm thanh")
            finally:
                try:
                    os.remove(path)
                except OSError:
                    pass
                with self._cv:
                    self._busy = False

    def cleanup(self):
        with self._cv:
            self._alive = False
            self._cv.notify_all()
        self.stop()
        self._th.join(timeout=2)
        shutil.rmtree(self._dir, ignore_errors=True)


def _make_player_class():
    if sys.platform == "win32":
        try:
            import winsound  # noqa: F401
            return WinAudioPlayer
        except ImportError:
            pass
    return QtAudioPlayer


AudioPlayer = _make_player_class()


MODULE_VERSION = "2.0.2"