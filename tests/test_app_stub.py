# -*- coding: utf-8 -*-
"""Chạy thử toàn bộ luồng VoiceTTSApp bằng stub PySide6 (bắt lỗi tên/logic, KHÔNG kiểm tra hiển thị thật).
python -m unittest tests.test_app_stub"""
import io, os, sys, tempfile, unittest, wave

# Luôn dùng stub Qt đi kèm (tests/qt_stub) để QThread chạy đồng bộ → test xác định, không cần PySide6 thật.
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "qt_stub"))
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from PySide6 import QtWidgets as QW, QtCore as QC
import voice_main_app as A
from voice_runtime import Settings
from voice_model import effective
from tests.test_core import speakers, sample_lines
from tests.test_workers import FakeAPI

SAMPLE = os.path.join(ROOT, "tests", "ichikumi_sample.txt")


class AppTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        st = Settings(os.path.join(self.tmp, "settings.json"))
        st["auto_start_engine"] = False
        A.app_dir = lambda: self.tmp
        import voice_runtime as R
        R.app_dir = lambda: self.tmp                      # watchdog/log/settings ghi vào thư mục tạm, không vào thư mục dự án
        self.app = A.VoiceTTSApp(st)
        a = self.app
        a._select_rows = lambda rows: (a.table.select_rows(rows))
        a.api = FakeAPI()
        a.auto_save.save_dir = os.path.join(self.tmp, "as"); os.makedirs(a.auto_save.save_dir, exist_ok=True)
        a.presets.path = os.path.join(self.tmp, "presets.json")
        a.presets.items = []
        QW.QMessageBox.answer = None
        a.on_speakers_loaded(speakers(), "ok")

    def mk_narrator(self):
        self.app.presets.upsert("Narrator - No.7", "No.7", "読み聞かせ", {"volume": 1.2})
        self.app.refresh_presets()

    def test_full_ichikumi_flow(self):
        a = self.app; self.mk_narrator()
        self.assertEqual(a.cb_narrator.currentData(), "Narrator - No.7")          # tự chọn narrator duy nhất
        a._open_path(SAMPLE)
        self.assertEqual(len(a.model), 53); self.assertEqual(a.table.rowCount(), 53)
        L = a.model.lines
        self.assertTrue(all(l.va == "No.7" for l in L if l.section in ("intro", "header", "outro")))
        self.assertTrue(all(l.va != "No.7" for l in L if l.section == "body"))
        self.assertEqual(a.table.item(1, A.COL_ROLE).text(), "🎙 Tiêu đề"); self.assertTrue(a.table.item(2, A.COL_ROLE).text().startswith("👤"))
        self.assertEqual(len(a.model.unassigned()), 1)                              # 口コミ24 (男女)
        self.assertIn("1 dòng CHƯA gán", a.status_label.text())

    def test_per_line_settings_ux(self):
        a = self.app; self.mk_narrator(); a._open_path(SAMPLE)
        a.table.select_rows([3])
        a.params["volume"][0].setValue(150)
        self.assertEqual(effective(a.model.lines[3], "volume"), 1.5)
        self.assertEqual(a.table.item(3, A.COL_CUSTOM).text(), "⚙️")
        a.table.select_rows([4]); self.assertEqual(a.params["volume"][0].value(), 100)     # dòng 2 chưa sửa → về 1.00
        self.assertEqual(a.table.item(4, A.COL_CUSTOM).text(), "")
        a.table.select_rows([3]); self.assertEqual(a.params["volume"][0].value(), 150)     # chọn lại → hiện 1.50
        a._reset_param("volume"); self.assertEqual(a.model.lines[3].settings, {})
        a.params["volume"][0].setValue(150); a.params["volume"][0].setValue(160)           # kéo slider = 1 bước undo
        a.do_undo(); self.assertEqual(a.model.lines[3].settings, {})

    def test_edit_ops_undo_redo_and_settings_follow(self):
        a = self.app; self.mk_narrator(); a._open_path(SAMPLE)
        uid = a.model.lines[5].uid
        a.table.select_rows([5]); a.params["pitch"][0].setValue(20)
        a.table.select_rows([0]); a.insert_rows([0], True)
        a.move_rows(a.model.uids and [a.model.index_of(uid)], -1)
        a.delete_rows([0]); self.assertEqual(effective(a.model.lines[a.model.index_of(uid)], "pitch"), 0.2)
        for _ in range(4): a.do_undo()
        self.assertEqual(len(a.model), 53)
        for _ in range(4): a.do_redo()
        self.assertEqual(len(a.model), 53); self.assertEqual(effective(a.model.lines[a.model.index_of(uid)], "pitch"), 0.2)
        self.assertTrue(a.act_undo._en and not a.act_redo._en)

    def test_swap_narrator_and_undo(self):
        a = self.app; self.mk_narrator(); a._open_path(SAMPLE)
        a.presets.upsert("MC - Metan", "四国めたん", "ノーマル", {"pitch": 0.1}); a.refresh_presets()
        QW.QInputDialog.nxt = ("MC - Metan", True)
        a.swap_narrator_dialog()
        self.assertTrue(all(l.va == "四国めたん" for l in a.model.lines if l.narrator))
        self.assertEqual(a.cb_narrator.currentData(), "MC - Metan")
        a.do_undo(); self.assertTrue(all(l.va == "No.7" for l in a.model.lines if l.narrator))

    def test_modes_off_and_multi(self):
        a = self.app; self.mk_narrator()
        a.cb_mode.setCurrentIndex(a.cb_mode.findData("off")); a._open_path(SAMPLE)
        self.assertTrue(all(l.va == "No.7" for l in a.model.lines))                      # tắt auto → narrator cho mọi dòng
        a.presets.items = []; a.refresh_presets()
        a.cb_mode.setCurrentIndex(a.cb_mode.findData("multi")); a.reassign()
        self.assertEqual(a.cb_mode.currentData(), "multi"); self.assertTrue(len(a.model.unassigned()) < 53)

    def test_preview_interrupts_previous(self):
        a = self.app; self.mk_narrator(); a._open_path(SAMPLE)
        import voice_workers as _W
        a.player.cleanup(); a.player = _W.QtAudioPlayer(a)
        a.table.select_rows([2]); a.on_preview(); s1 = a.player.session
        self.assertTrue(a.player._player.played)                                          # đã phát đoạn đầu
        a.table.select_rows([4]); a.on_preview(); self.assertEqual(a.player.session, s1 + 1)
        self.assertIn("Nghe thử xong", a.status_label.text())
        a.table.select_rows([1]); a.model.set_voice([1], "", ""); a.refresh_table([a.model.lines[1].uid])
        a.on_preview(); self.assertIn("chưa gán", a.status_label.text())

    def test_export_wav_with_blank_filled_by_narrator(self):
        a = self.app; self.mk_narrator(); a._open_path(SAMPLE)
        out = os.path.join(self.tmp, "out"); os.makedirs(out); QW.QFileDialog.nxt["dir"] = out
        a.cmb_format.setCurrentText("WAV"); a.sp_delay.setValue(0.2)
        a.on_export()
        self.assertEqual(len(a.model.unassigned()), 0)                                    # Yes → narrator điền dòng trống
        self.assertTrue(os.path.exists(os.path.join(out, "ichikumi_sample.wav")), os.listdir(out))
        self.assertTrue(os.path.exists(os.path.join(out, "ichikumi_sample_meta.json")))
        self.assertTrue(a.btn_export._enabled)

    def test_ymm4_export(self):
        a = self.app; self.mk_narrator(); a._open_path(SAMPLE)
        p = os.path.join(self.tmp, "k.csv"); QW.QFileDialog.nxt["save"] = (p, "")
        a.on_export_ymm4()
        if os.path.exists(p):
            raw = open(p, "rb").read().decode("utf-8-sig")
            self.assertTrue(raw.startswith("No.7（読み聞かせ）,")); self.assertIn("# 口コミ1", raw); self.assertNotIn("\n,", raw)
        else:
            self.fail(a.status_label.text())

    def test_new_session_autosave_restore_close(self):
        a = self.app; self.mk_narrator(); a._open_path(SAMPLE)
        a.table.select_rows([3]); a.params["volume"][0].setValue(140)
        self.assertTrue(a.model.dirty); path = a._do_autosave(); self.assertTrue(path)
        before = list(a.model.lines)
        a.new_session(); self.assertEqual(len(a.model), 0); self.assertEqual(a.table.rowCount(), 0)
        sid = a.auto_save.list_sessions()[0]["session_id"]; a._restore_session(sid)
        self.assertEqual(a.model.lines, before)
        class E:  # event giả
            def accept(s): s.ok = True
            def ignore(s): s.ok = False
        e = E(); QW.QMessageBox.answer = QW.QMessageBox.Discard; a.closeEvent(e)
        self.assertTrue(e.ok); self.assertEqual(a.auto_save.list_sessions(), [])


class DiagTests(unittest.TestCase):
    def test_versions_in_sync_and_mismatch_detected(self):
        import voice_diag, voice_model
        self.assertEqual(voice_diag.verify_versions(), [])
        old = voice_model.MODULE_VERSION
        try:
            voice_model.MODULE_VERSION = "1.0.0"                     # giả lập file bản cũ lẫn vào
            bad = voice_diag.verify_versions()
            self.assertEqual([b[0] for b in bad], ["voice_model"])
            self.assertIn("LỆCH", voice_diag.build_report("2.0.2"))
        finally:
            voice_model.MODULE_VERSION = old
        self.assertIn("ĐỒNG BỘ", voice_diag.build_report("2.0.2"))

    def test_report_flags_unrecognised_header(self):
        import voice_diag
        from voice_script_io import parse_txt
        from voice_script_modes import assign_ichikumi, VoiceRef
        ls = parse_txt("導入。\n口コミ1（60歳・男性）\n本文。\n口コミ２ ※欠番\n本文。\n口コミ3（60歳・女性）\n本文。")
        out, rep = assign_ichikumi(ls, speakers(), VoiceRef("No.7", "読み聞かせ"))
        txt = voice_diag.build_report("2.0.2", out, rep, "ichikumi")
        self.assertIn("KHÔNG nhận là tiêu đề", txt); self.assertEqual(rep["header_candidates"], 3)


class ThreadSafetyLint(unittest.TestCase):
    """Lambda nối vào tín hiệu của THREAD NỀN sẽ chạy ở luồng nền → đụng widget từ sai luồng → treo UI."""
    def test_no_lambda_on_worker_signals(self):
        import re
        src = open(os.path.join(ROOT, "voice_main_app.py"), encoding="utf-8").read()
        bad = re.findall(r"\b(?:th|th_loader|ethread|pthread)\.\w+\.connect\(\s*(?:lambda|functools)", src)
        self.assertEqual(bad, [], "Không dùng lambda cho tín hiệu của worker — dùng phương thức của QWidget")
        self.assertNotIn("setSourceDevice", open(os.path.join(ROOT, "voice_workers.py"), encoding="utf-8").read())


if __name__ == "__main__":
    unittest.main(verbosity=2)
