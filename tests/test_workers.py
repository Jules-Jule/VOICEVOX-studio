# -*- coding: utf-8 -*-
"""Test worker (dùng stub PySide6 — QThread.start() chạy đồng bộ). Chạy: python -m unittest tests.test_workers"""
import io, os, sys, tempfile, threading, time, unittest, wave

# Luôn dùng stub Qt đi kèm (tests/qt_stub) để QThread chạy đồng bộ → test xác định, không cần PySide6 thật.
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "qt_stub"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import voice_workers as W
from voice_api import VoiceVoxError, VoiceVoxConnectionError


def mkwav(sec, sr=24000):
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes(b"\x01\x00" * int(sec * sr))
    return b.getvalue()


class FakeAPI:
    def __init__(self, mode="ok"):
        self.mode, self.calls, self.texts = mode, 0, []
    def is_alive(self, t=2): return self.mode != "dead"
    def synthesize(self, text, va, sid, speed, pitch, inton, volume=1.0, pre_silence=None, post_silence=None):
        self.calls += 1; self.texts.append(text)
        if text == "BAD": raise VoiceVoxError("bad")
        if self.mode == "drop" and self.calls >= 3: raise VoiceVoxConnectionError("rớt mạng")
        return mkwav(0.1)


def row(t, sid=1, delay=0.1, **kw):
    d = {"text": t, "style_id": sid, "delay": delay}; d.update(kw); return d


def emitted(th, name):
    return getattr(th, name).log


class ExportTests(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(); W.time.sleep = lambda x: None

    def dur(self, p):
        with wave.open(p) as w: return w.getnframes() / w.getframerate()

    def test_wav_lengths_delay_lead_tail_and_failures(self):
        lines = [row("a", delay=0.2), row("BAD"), row(""), row("b", sid=None), row("c", delay=0.5), row("d")]
        meta = [{"index": i + 1} for i in range(6)]
        t = W.ExportThread(FakeAPI(), lines, self.d, "kq", meta, "json", lambda l, p, f: open(p, "w").close(),
                           lead_silence=0.3, tail_silence=0.2)
        t.start()
        path, msg = emitted(t, "done")[-1]
        self.assertTrue(path.endswith("kq.wav"), msg)
        # 3 dòng ok (0.1s) + trễ a→c 0.2 + trễ c→d 0.5 + lead 0.3 + tail 0.2
        self.assertAlmostEqual(self.dur(path), 0.3 + 0.1 + 0.2 + 0.1 + 0.5 + 0.1 + 0.2, places=2)
        self.assertEqual([m.get("status", "")[:6] for m in meta], ["ok", "failed", "", "failed", "ok", "ok"])
        self.assertEqual(sorted(os.listdir(self.d)), ["kq.wav", "kq_meta.json"])

    def test_mp3_without_lameenc_keeps_wav(self):
        t = W.ExportThread(FakeAPI(), [row("a")], self.d, "m", output_format="mp3")
        t.start(); path, msg = emitted(t, "done")[-1]
        try:
            import lameenc; has = True
        except ImportError:
            has = False
        if has: self.assertTrue(path.endswith(".mp3"))
        else:
            self.assertTrue(path.endswith(".wav")); self.assertIn("giữ bản WAV", msg)
        self.assertFalse([f for f in os.listdir(self.d) if f.endswith(".part")])

    def test_cache_makes_second_export_free(self):
        api, cache = FakeAPI(), W.AudioCache()
        for name in ("x", "y"):
            W.ExportThread(api, [row("あ。い。"), row("う")], self.d, name, cache=cache).start()
        self.assertEqual(api.calls, 2)                      # lần 2 hoàn toàn từ cache

    def test_cache_key_changes_with_params(self):
        api, cache = FakeAPI(), W.AudioCache()
        W.ExportThread(api, [row("あ")], self.d, "x", cache=cache).start()
        W.ExportThread(api, [row("あ", volume=1.5)], self.d, "y", cache=cache).start()
        self.assertEqual(api.calls, 2)

    def test_long_paragraph_is_chunked(self):
        api = FakeAPI()
        W.ExportThread(api, [row("あ" * 90 + "。" + "い" * 90 + "。" + "う" * 90 + "。")], self.d, "x", max_chunk_chars=200).start()
        self.assertEqual(api.calls, 2)

    def test_connection_drop_cleans_part(self):
        t = W.ExportThread(FakeAPI("drop"), [row("a")] * 5, self.d, "d"); t.start()
        self.assertIn("Mất kết nối", emitted(t, "done")[-1][1]); self.assertEqual(os.listdir(self.d), [])

    def test_engine_dead(self):
        t = W.ExportThread(FakeAPI("dead"), [row("a")], self.d, "d"); t.start()
        self.assertIn("Không kết nối", emitted(t, "done")[-1][1])

    def test_cancel_while_paused_exits(self):
        t = W.ExportThread(FakeAPI(), [row("a")] * 20, self.d, "p")
        t.pause(); th = threading.Thread(target=t.run); th.start(); time.sleep(0.15); t.cancel(); th.join(2)
        self.assertFalse(th.is_alive()); self.assertEqual(emitted(t, "done")[-1][1], "Đã huỷ quá trình xuất.")
        self.assertEqual(os.listdir(self.d), [])


class PreviewTests(unittest.TestCase):
    def test_progressive_chunks_and_gap(self):
        api = FakeAPI()
        t = W.PreviewThread(api, [row("あ" * 30 + "。" + "い" * 30 + "。" + "う" * 30 + "。", delay=0.2), row("え")], 7, first_chunk=45, chunk=90)
        t.start()
        chunks = emitted(t, "chunk_ready")
        self.assertTrue(all(s == 7 for _, s in chunks))
        self.assertEqual(len(chunks), 2 + 1 + 1)                 # 2 đoạn dòng 1 + khoảng lặng + dòng 2
        self.assertEqual(emitted(t, "done")[-1], ("Nghe thử xong.", 7))

    def test_cancel_stops_synthesis(self):
        api = FakeAPI()
        t = W.PreviewThread(api, [row("a")] * 50, 1)
        orig = api.synthesize
        def syn(*a, **k):
            r = orig(*a, **k)
            if api.calls == 3: t.cancel()
            return r
        api.synthesize = syn
        t.start()
        self.assertEqual(api.calls, 3); self.assertEqual(emitted(t, "done")[-1], ("", 1))

    def test_unassigned_rows_skipped(self):
        t = W.PreviewThread(FakeAPI(), [row("a", sid=None)], 1); t.start()
        self.assertIn("Không có dòng hợp lệ", emitted(t, "done")[-1][0])


class PlayerTests(unittest.TestCase):
    def _run_deferred(self):
        while W.QTimer.singles:
            W.QTimer.singles.pop(0)()

    def test_session_drops_stale_and_stop_clears(self):
        p = W.QtAudioPlayer()
        s1 = p.start_session(); p.enqueue(b"A", s1); p.enqueue(b"B", s1)
        self.assertTrue(p.is_playing())
        s2 = p.start_session()                                  # bấm nghe thử lần 2 → ngắt ngay
        self.assertFalse(p.is_playing()); self.assertNotEqual(s1, s2)
        p.enqueue(b"LATE", s1)                                  # kết quả muộn của lần 1 → bị bỏ
        self.assertFalse(p.is_playing())
        p.enqueue(b"C", s2); self.assertTrue(p.is_playing())
        p._on_status(W.QMediaPlayer.MediaStatus.EndOfMedia)     # hết đoạn → CHỈ hoãn, chưa đổi nguồn trong callback
        self.assertTrue(p.is_playing()); self._run_deferred()
        self.assertFalse(p.is_playing())
        p.cleanup(); self.assertFalse(os.path.exists(p._dir))

    def test_chunks_play_in_order_via_temp_files_and_get_cleaned(self):
        p = W.QtAudioPlayer(); s = p.start_session()
        p.enqueue(b"1", s); p.enqueue(b"2", s); p.enqueue(b"3", s)
        played = []
        for _ in range(3):
            played.append(open(os.path.join(p._dir, f"c{len(played)}.wav"), "rb").read() if os.path.exists(os.path.join(p._dir, f"c{len(played)}.wav")) else None)
            p._on_status(W.QMediaPlayer.MediaStatus.EndOfMedia); self._run_deferred()
        self.assertEqual(played[0], b"1"); self.assertFalse(p.is_playing())
        self.assertEqual(os.listdir(p._dir), [])                # không rác file tạm
        p.cleanup()

    def test_player_error_does_not_stall(self):
        p = W.QtAudioPlayer(); s = p.start_session(); p.enqueue(b"1", s); p.enqueue(b"2", s)
        p._on_error("boom", "lỗi giả"); self._run_deferred()    # lỗi → nhảy sang đoạn kế
        self.assertTrue(p.is_playing())
        p._on_status(W.QMediaPlayer.MediaStatus.EndOfMedia); self._run_deferred()
        self.assertFalse(p.is_playing()); p.cleanup()

    def test_stale_deferred_advance_ignored_after_new_session(self):
        p = W.QtAudioPlayer(); s = p.start_session(); p.enqueue(b"1", s)
        p._on_status(W.QMediaPlayer.MediaStatus.EndOfMedia)     # lệnh hoãn còn treo…
        s2 = p.start_session(); p.enqueue(b"X", s2)             # …rồi nghe thử mới chen vào
        self._run_deferred()
        self.assertTrue(p.is_playing())                         # lệnh cũ KHÔNG được làm đứt phiên mới
        p.cleanup()


class FakeWinsound:
    SND_FILENAME, SND_PURGE = 0x20000, 0x40
    def __init__(self):
        self.played, self.purges, self.release = [], 0, threading.Event()
    def PlaySound(self, what, flags):
        if flags & self.SND_PURGE:
            self.purges += 1; self.release.set(); return
        self.played.append(open(what, "rb").read())
        ev = self.release = threading.Event()
        ev.wait(5)                                              # "đang phát" tới khi test cho phép hoặc bị PURGE


def wait_for(cond, timeout=3.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        if cond(): return True
        time.sleep(0.01)
    return False


class WinPlayerTests(unittest.TestCase):
    def setUp(self):
        self.ws = FakeWinsound(); self.p = W.WinAudioPlayer(winsound_mod=self.ws)

    def tearDown(self):
        self.p.cleanup()

    def test_plays_in_order_without_blocking_caller(self):
        s = self.p.start_session()
        t0 = time.time()
        for c in (b"1", b"2", b"3"): self.p.enqueue(c, s)
        self.assertLess(time.time() - t0, 0.2)                  # gọi từ UI không bao giờ bị chặn
        for i in range(3):
            self.assertTrue(wait_for(lambda: len(self.ws.played) == i + 1), self.ws.played)
            self.ws.release.set()
        self.assertEqual(self.ws.played, [b"1", b"2", b"3"])
        self.assertTrue(wait_for(lambda: not self.p.is_playing()))
        self.assertTrue(wait_for(lambda: os.listdir(self.p._dir) == []))

    def test_stop_purges_and_drops_everything_pending_and_late(self):
        s = self.p.start_session()
        for c in (b"1", b"2", b"3"): self.p.enqueue(c, s)
        self.assertTrue(wait_for(lambda: self.ws.played == [b"1"]))
        before = self.ws.purges
        self.p.stop()                                           # Esc / nghe thử mới
        self.assertEqual(self.ws.purges, before + 1)
        self.p.enqueue(b"LATE", s)                              # đoạn đến muộn sau khi huỷ → bị bỏ
        time.sleep(0.3)
        self.assertEqual(self.ws.played, [b"1"])
        s2 = self.p.start_session(); self.assertGreater(s2, s)
        self.p.enqueue(b"NEW", s2)
        self.assertTrue(wait_for(lambda: self.ws.played == [b"1", b"NEW"]))

    def test_cleanup_stops_thread_and_removes_dir(self):
        d = self.p._dir; self.p.cleanup()
        self.assertFalse(self.p._th.is_alive()); self.assertFalse(os.path.exists(d))


if __name__ == "__main__":
    unittest.main(verbosity=2)
