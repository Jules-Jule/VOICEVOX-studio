# -*- coding: utf-8 -*-
"""
voice_workers.py — Thread nền + trình phát (bản v2)

Thay đổi chính so với bản cũ
  * NGHE THỬ PHÁT DẦN: đoạn văn dài được tách thành đoạn nhỏ; đoạn ĐẦU tổng hợp xong là phát ngay,
    các đoạn sau tổng hợp song song lúc đang phát → bớt chờ.
  * NGẮT NGAY: AudioPlayer.start_session() dừng âm đang phát + xoá hàng đợi; PreviewThread.cancel() dừng việc đang
    tổng hợp. Mã phiên (session) làm các kết quả đến muộn của lần nghe trước bị BỎ, không phát chồng.
  * Cache âm thanh LRU (theo text + style + thông số): nghe lại / xuất lại dòng không đổi là tức thì.
  * Xuất: ghi streaming ra .part rồi đổi tên; "Trễ giữa câu" và "Lặng đầu/cuối file" áp dụng ĐÚNG ở cả
    nghe thử lẫn xuất (dùng cùng 1 hàm); khoảng lặng tự nhiên của engine (pre/post phoneme) được hạ thấp để
    "Trễ" chính xác. Thiếu lameenc → KHÔNG mất công: vẫn giữ file WAV và báo rõ.
  * EngineStartThread: chờ VOICEVOX Engine sẵn sàng mà không chặn giao diện.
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
except ImportError:                      # lameenc chưa cài → vẫn chạy, chỉ không xuất MP3
    wav_to_mp3 = None
    HAS_MP3 = False

log = logging.getLogger("workers")


class _Cancelled(Exception):
    pass


# ----------------------------------------------------------------------------- WAV tiện ích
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


# ----------------------------------------------------------------------------- Cache âm thanh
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
    """Tổng hợp 1 đoạn (có cache + retry khi mất kết nối). row: dict thông số hiệu lực của dòng."""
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
    """Gốc chung: pause / resume / cancel an toàn (cancel đánh thức cả khi đang pause)."""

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


# ----------------------------------------------------------------------------- Xuất audio
class ExportThread(_ControlledThread):
    progress = Signal(int)
    line_failed = Signal(int, str)
    done = Signal(str, str)                      # (đường dẫn file chính | '', thông báo)

    def __init__(self, api, lines, outdir, out_name, meta_lines=None, meta_fmt="json", meta_writer=None,
                 lead_silence=0.0, tail_silence=0.0, output_format="wav", mp3_bitrate=192, cache=None,
                 max_chunk_chars=200, parent=None):
        """
        lines: list dict {text, style_id, speed, pitch, intonation, volume, delay, pre_silence, post_silence}
        lead/tail_silence: lặng ở ĐẦU/CUỐI file kết quả; dòng có `delay` = khoảng lặng SAU dòng đó.
        output_format: "wav" | "mp3" | "both".
        """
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
        """Đổi .part thành WAV và/hoặc MP3. Không bao giờ để mất kết quả khi thiếu lameenc."""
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
        except Exception as e:                       # giữ WAV để không mất công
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


# ----------------------------------------------------------------------------- Nghe thử phát dần
class PreviewThread(_ControlledThread):
    """Tổng hợp tuần tự từng đoạn nhỏ và PHÁT NGAY qua tín hiệu chunk_ready (không đợi cả đoạn văn)."""
    chunk_ready = Signal(bytes, int)             # (wav, session)
    status = Signal(str, int)
    done = Signal(str, int)                      # (thông báo, session)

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


# ----------------------------------------------------------------------------- Tải speaker / chạy engine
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
    """Khởi động (nếu cần) và chờ VOICEVOX Engine sẵn sàng — không chặn UI."""
    status = Signal(str)
    ready = Signal(bool, str)

    def __init__(self, launcher, timeout=120, parent=None):
        super().__init__(parent)
        self.launcher, self.timeout, self._cancel = launcher, timeout, False

    def cancel(self):
        self._cancel = True

    def run(self):
        try:
            self.launcher.start()                                   # đã chạy sẵn → bỏ qua
            ok, msg = self.launcher.wait_ready(self.timeout, on_status=self.status.emit,
                                               cancelled=lambda: self._cancel)
            self.ready.emit(ok, msg)
        except FileNotFoundError:
            self.ready.emit(False, "Không tìm thấy file chạy VOICEVOX Engine.")
        except Exception as e:
            log.exception("Lỗi chạy engine")
            self.ready.emit(False, f"Không chạy được engine: {e}")


# ----------------------------------------------------------------------------- Trình phát
class QtAudioPlayer(QObject):
    """
    [Dự phòng cho hệ điều hành KHÔNG phải Windows] Phát WAV theo HÀNG ĐỢI bằng 1 QMediaPlayer duy nhất. start_session() = ngắt ngay + bỏ hàng đợi.

    Thiết kế an toàn (sửa lỗi treo sau khi nghe thử):
      * Nguồn phát là FILE WAV TẠM (setSource) thay cho nguồn QIODevice (QBuffer) — backend đa phương tiện đọc
        QIODevice từ luồng riêng, đóng/xoá buffer lúc đang đọc là nguồn treo kinh điển.
      * Chuyển sang đoạn kế KHÔNG làm trực tiếp trong handler mediaStatusChanged (đổi nguồn ngay trong callback của
        chính player có thể gây kẹt) mà hoãn bằng QTimer.singleShot(0) và kèm mã phiên để bỏ lệnh cũ.
      * Lỗi phát (errorOccurred) → ghi log và nhảy sang đoạn kế, không bao giờ đứng chờ mãi.
    """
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
        """Dừng mọi thứ đang phát, trả về mã phiên mới."""
        self.stop()
        self._session += 1
        self._out.setVolume(max(0.0, min(1.0, volume)))
        return self._session

    @property
    def session(self):
        return self._session

    def enqueue(self, wav, session):
        if session != self._session or not wav:
            return                                  # kết quả muộn của lần nghe trước → bỏ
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
            QTimer.singleShot(0, lambda s=self._session: self._advance(s))     # hoãn, không đổi nguồn trong callback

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
                    pass                            # file còn bị giữ → thử lại ở lần sau

    def is_playing(self):
        return self._playing

    def stop(self):
        self._queue.clear()
        self._playing = False
        self._player.stop()
        self._player.setSource(QUrl())              # nhả file đang giữ
        self._purge(None)

    def cleanup(self):
        """Gọi khi thoát app: dừng và xoá thư mục tạm."""
        self.stop()
        shutil.rmtree(self._dir, ignore_errors=True)


# ----------------------------------------------------------------------------- Trình phát trên Windows
class WinAudioPlayer:
    """
    Phát WAV bằng `winsound` (thư viện chuẩn, KHÔNG dùng Qt Multimedia) trong MỘT THREAD PHÁT RIÊNG.

    Vì sao: Qt Multimedia (backend FFmpeg/WASAPI) có nhiều lỗi treo giao diện quanh lúc phát xong / đổi nguồn. Ở đây
    giao diện KHÔNG bao giờ chạm vào âm thanh: thread phát tự lấy từng đoạn từ hàng đợi, ghi file tạm rồi
    `PlaySound(file, SND_FILENAME)` (chặn trong thread đó tới khi hết). Ngắt ngay bằng `PlaySound(None, SND_PURGE)`.
    Mọi hàm công khai an toàn khi gọi từ bất kỳ luồng nào (không phải QObject ⇒ tín hiệu nối vào `enqueue` chạy thẳng
    ở luồng worker, không phải xếp hàng qua vòng lặp sự kiện giao diện).
    stop() luôn tăng mã phiên ⇒ đoạn đến muộn của lần nghe đã bị ngắt/huỷ sẽ bị bỏ.
    """

    def __init__(self, parent=None, winsound_mod=None):          # `parent` chỉ để tương thích chữ ký với QtAudioPlayer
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
            self._session += 1                      # vô hiệu hoá mọi đoạn đang chờ / đến muộn
            self._q.clear()
        try:
            self._ws.PlaySound(None, self._ws.SND_PURGE)
        except Exception:
            log.exception("PlaySound(PURGE) lỗi")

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
            path = os.path.join(self._dir, f"c{self._n}.wav")
            self._n += 1
            try:
                with open(path, "wb") as f:
                    f.write(wav)
                log.info("phát đoạn %s (%d byte)", os.path.basename(path), len(wav))
                self._ws.PlaySound(path, self._ws.SND_FILENAME)          # chặn tới khi phát xong hoặc bị PURGE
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
