# -*- coding: utf-8 -*-
"""Test lõi (không cần Qt / VOICEVOX): python -m unittest tests.test_core  (chạy từ thư mục dự án)."""
import glob, io, os, socket, sys, tempfile, textwrap, threading, time, unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from voice_knowledge import PROFILE
from voice_model import ScriptModel, make_line, effective, UndoManager
from voice_text import split_sentences, chunk_for_tts, split_for_subtitle
from voice_script_io import parse_txt, parse_srt
from voice_script_modes import (IchikumiConfig, suspect_headers, assign, assign_ichikumi, segment_ichikumi, parse_header, detect_mode, VoiceRef,
                                is_narrator_name, is_narrator_line, MODE_ICHIKUMI, MODE_MULTI, MODE_OFF, MODE_MONO)
from voice_analyzer import ContextAnalyzer
from voice_ymm4 import Ymm4Options, export_ymm4, build_rows
from voice_presets import PresetStore
from voice_engine import EngineLauncher, find_engine_exe, is_alive

EXTRA = {"猫使アル": ["ノーマル", "おちつき", "うきうき"], "櫻歌ミコ": ["ノーマル", "第二形態", "ロリ"],
         "中部つるぎ": ["ノーマル", "怒り"], "青山龍星": ["ノーマル", "熱血"], "No.7": ["ノーマル", "読み聞かせ"]}


def speakers():
    out, sid = [], 0
    for i, p in enumerate(PROFILE.values()):
        sts = []
        for n in EXTRA.get(p["name"], ["ノーマル"]):
            sts.append({"name": n, "id": sid, "type": "talk"}); sid += 1
        out.append({"name": p["name"], "speaker_uuid": f"u{i}", "styles": sts})
    return out


def sample_lines():
    f = glob.glob(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tests", "ichikumi_sample.txt"))
    return parse_txt(open(f[0], encoding="utf-8").read())


class TextTests(unittest.TestCase):
    def test_sentences_keep_closing_quote(self):
        self.assertEqual(split_sentences("「今日は晴れです。明日は雨です。」彼は言った。"),
                         ["「今日は晴れです。", "明日は雨です。」", "彼は言った。"])

    def test_first_chunk_short(self):
        ch = chunk_for_tts("あ" * 30 + "。" + "い" * 30 + "。" + "う" * 30 + "。", 100, 50)
        self.assertEqual(len(ch[0]), 31); self.assertTrue(all(len(c) <= 100 for c in ch))

    def test_subtitle_split(self):
        self.assertEqual(split_for_subtitle("朝起きて、顔を洗い、歯を磨いて、朝食を食べてから、仕事に出かけました。", 12)[0], "朝起きて、顔を洗い、")


class ModelTests(unittest.TestCase):
    def setUp(self):
        self.t = [0.0]
        self.m = ScriptModel(clock=lambda: self.t[0])
        self.m.load([make_line("a"), make_line("b"), make_line("c")])

    def test_settings_follow_uid_on_insert_move_delete(self):
        b = self.m.lines[1].uid
        self.m.set_settings([1], volume=1.5)
        self.m.insert(0)                                   # chèn trên cùng → b dịch xuống
        self.assertEqual(effective(self.m.lines[self.m.index_of(b)], "volume"), 1.5)
        self.m.move([self.m.index_of(b)], -1)
        self.assertEqual(effective(self.m.lines[self.m.index_of(b)], "volume"), 1.5)
        self.m.delete([0])
        self.assertEqual(effective(self.m.lines[self.m.index_of(b)], "volume"), 1.5)
        others = [l for l in self.m.lines if l.uid != b]
        self.assertTrue(all(effective(l, "volume") == 1.0 for l in others))   # dòng khác về mặc định

    def test_default_value_clears_override(self):
        self.m.set_settings([0], volume=1.5); self.m.set_settings([0], volume=1.0)
        self.assertEqual(self.m.lines[0].settings, {})

    def test_undo_redo_everything(self):
        base = list(self.m.lines)
        self.m.replace_text(0, "X"); self.m.set_voice([1], "ずんだもん", "ノーマル"); self.m.delete([2]); self.m.insert(1)
        for _ in range(4): self.assertIsNotNone(self.m.undo())
        self.assertEqual(self.m.lines, base)
        for _ in range(4): self.assertIsNotNone(self.m.redo())
        self.assertEqual(len(self.m.lines), 3); self.assertEqual(self.m.lines[0].text, "X")
        self.assertIsNone(self.m.redo())

    def test_coalesce_slider_drag_single_step(self):
        for v in (1.1, 1.2, 1.3, 1.4):
            self.t[0] += 0.1
            self.m.set_settings([0], coalesce=("p", "volume"), volume=v)
        self.m.undo()
        self.assertEqual(self.m.lines[0].settings, {})       # 1 lần undo là về hẳn trạng thái ban đầu

    def test_new_edit_after_undo_drops_redo(self):
        self.m.replace_text(0, "X"); self.m.undo(); self.m.replace_text(1, "Y")
        self.assertFalse(self.m.undo_mgr.can_redo())

    def test_move_block_and_edges(self):
        self.assertFalse(self.m.move([0], -1)); self.assertFalse(self.m.move([2], 1))
        self.m.move([1, 2], -1); self.assertEqual([l.text for l in self.m.lines], ["b", "c", "a"])

    def test_insert_inherits_template_and_unset(self):
        self.m.set_voice([0], "ずんだもん", "ノーマル"); self.m.set_settings([0], volume=1.4, delay=0.5)
        uid = self.m.insert(1, 1, template=self.m.lines[0])[0]
        n = self.m.lines[self.m.index_of(uid)]
        self.assertEqual((n.va, n.settings["volume"]), ("ずんだもん", 1.4)); self.assertEqual(n.text, "")
        self.m.unset_settings([0], "volume"); self.assertEqual(self.m.lines[0].settings, {"delay": 0.5})

    def test_undo_limit(self):
        m = ScriptModel(); m.load([make_line("a")])
        for i in range(150): m.replace_text(0, f"t{i}")
        n = 0
        while m.undo(): n += 1
        self.assertEqual(n, 100)


class ScriptTests(unittest.TestCase):
    def test_blank_flags(self):
        ls = parse_txt("a\n\nb\nc\n\n\nd\n")
        self.assertEqual([l.blank_before for l in ls], [False, True, False, True])

    def test_srt(self):
        ls = parse_srt("1\n00:00:01,000 --> 00:00:02,000\nこんにちは\nね\n\n2\n00:00:03,000 --> 00:00:04,000\nさよなら\n")
        self.assertEqual([l.text for l in ls], ["こんにちはね", "さよなら"]); self.assertEqual(ls[0].start, "00:00:01,000")


class IchikumiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sp = speakers()
        cls.narr = VoiceRef("No.7", "読み聞かせ", {"volume": 1.2}, "Narrator No7")
        cls.lines = sample_lines()
        cls.out, cls.rep = assign_ichikumi(cls.lines, cls.sp, cls.narr)

    def test_header_parse(self):
        h = parse_header("口コミ3（76歳・無職・女性）")
        self.assertEqual((h["index"], h["years"], h["gender"]), (3, 76, "female"))
        self.assertEqual(parse_header("口コミ24（67歳・民生委員・男女）")["gender"], "unknown")
        self.assertEqual(parse_header("口コミ１２（七十歳・パート・男性）")["years"], 70)
        self.assertIsNone(parse_header("これは普通の文です。"))

    def test_detect(self):
        self.assertEqual(detect_mode([l.text for l in self.lines]), MODE_ICHIKUMI)
        self.assertEqual(detect_mode(["こんにちは。", "さよなら。"]), MODE_MULTI)

    def test_structure(self):
        self.assertEqual(len(self.lines), 53)
        sec = [o.section for o in self.out]
        self.assertEqual(sec[0], "intro"); self.assertEqual(sec[1], "header"); self.assertEqual(sec[-2:], ["outro", "outro"])
        self.assertEqual(sec.count("header"), 25); self.assertEqual(sec.count("body"), 25)

    def test_narrator_reads_intro_headers_outro(self):
        for o in self.out:
            if o.section in ("intro", "header", "outro"):
                self.assertEqual((o.va, o.style, o.narrator), ("No.7", "読み聞かせ", True), o.text[:20])
                self.assertEqual(o.settings, {"volume": 1.2}); self.assertEqual(o.preset, "Narrator No7")

    def test_one_voice_per_testimonial_and_never_narrator(self):
        by = {}
        for o in self.out:
            if o.section == "body":
                by.setdefault(o.group, set()).add((o.va, o.style))
                self.assertNotEqual(o.va, "No.7")
        self.assertTrue(all(len(v) == 1 for v in by.values()))

    def test_gender_age_match_and_rotation(self):
        from voice_knowledge import gender_of, ages_of
        want = {1: ("female", "old"), 2: ("male", "old"), 5: ("male", "adult"), 12: ("female", "old"), 22: ("female", "old")}
        for o in self.out:
            if o.section == "body" and o.group in want:
                g, a = want[o.group]
                self.assertEqual(gender_of(o.va), g); self.assertIn(a, ages_of(o.va, o.style), (o.group, o.va, o.style))
        # liên tiếp cùng (giới, tuổi) → khác VA
        v = {o.group: o.va for o in self.out if o.section == "body"}
        self.assertNotEqual(v[2], v[4]); self.assertNotEqual(v[1], v[3])

    def test_ambiguous_gender_left_blank(self):
        o = next(x for x in self.out if x.section == "body" and x.group == 24)
        self.assertEqual((o.va, o.warn), ("", True)); self.assertIn(23, [i for i in range(25)][:25])
        self.assertTrue(any("男女" in w for w in self.rep["warnings"]))

    def test_no_narrator_leaves_blank_and_warns(self):
        out, rep = assign_ichikumi(self.lines, self.sp, None)
        self.assertEqual(out[1].va, ""); self.assertTrue(out[1].warn)

    def test_multi_paragraph_testimonial_not_split_except_last(self):
        ls = parse_txt("導入です。\n\n口コミ1（30歳・会社員・男性）\n一段落目。\n\n二段落目。\n\n口コミ2（30歳・会社員・女性）\n本文。\n\nまた次の段落。\n\nチャンネル登録お願いします。")
        sec = [s[0] for s in segment_ichikumi(ls)]
        self.assertEqual(sec, ["intro", "header", "body", "body", "header", "body", "outro", "outro"])


class HeaderVariantTests(unittest.TestCase):
    """Các kiểu tiêu đề thực tế (ảnh chụp của người dùng): thiếu nghề, 夫婦, 代, full-width."""
    SCRIPT = ("導入です。\n\n口コミ1（74歳・元大企業部長・男性）\n本文1です。\n本文1の続き。\n\n"
              "口コミ2（69歳・元自営業・男性）\n本文2。\n\n口コミ3（71歳・女性）\n本文3。\n\n"
              "口コミ4（76歳・元地方銀行員・男性）\n本文4。\n\n口コミ5（83歳・女性）\n本文5。\n\n"
              "口コミ13（79歳・元中学校教師・夫婦）\n本文13。\n\n口コミ６（70代・パート・清掃員・女性）\n本文6。\n\n結びです。チャンネル登録をお願いします。")

    def test_parse_variants(self):
        h = parse_header("口コミ3（71歳・女性）")
        self.assertEqual((h["years"], h["gender"], h["job"]), (71, "female", ""))
        h = parse_header("口コミ13（79歳・元中学校教師・夫婦）")
        self.assertEqual((h["years"], h["gender"], h["gender_raw"], h["job"]), (79, "unknown", "夫婦", "元中学校教師"))
        h = parse_header("口コミ６（70代・パート・清掃員・女性）")
        self.assertEqual((h["index"], h["years"], h["gender"], h["job"]), (6, 74, "female", "パート・清掃員"))
        self.assertEqual(parse_header("口コミ9（男性）")["years"], None)
        self.assertIsNone(parse_header("口コミ25選をご紹介します。"))
        self.assertIsNone(parse_header("私の口コミ1（70歳・女性）"))

    def test_no_header_is_missed_so_le(self):
        ls = parse_txt(self.SCRIPT)
        sec = [s[0] for s in segment_ichikumi(ls)]
        self.assertEqual(sec.count("header"), 7)                  # 7 tiêu đề, không bỏ sót cái nào
        out, rep = assign_ichikumi(ls, speakers(), VoiceRef("No.7", "読み聞かせ"))
        self.assertEqual(rep["testimonials"], 7)
        for o in out:
            if o.section == "header": self.assertEqual((o.va, o.narrator), ("No.7", True), o.text)
        self.assertEqual(len({o.va for o in out if o.group == 3 and o.section == "body"}), 1)

    def test_couple_blank_by_default_and_configurable(self):
        ls = parse_txt(self.SCRIPT)
        out, rep = assign_ichikumi(ls, speakers(), VoiceRef("No.7", "読み聞かせ"))
        b13 = next(o for o in out if o.section == "body" and "本文13" in o.text)
        self.assertEqual((b13.va, b13.warn), ("", True)); self.assertTrue(any("夫婦" in w for w in rep["warnings"]))
        out, rep = assign_ichikumi(ls, speakers(), VoiceRef("No.7", "読み聞かせ"), IchikumiConfig(unknown_gender="female"))
        b13 = next(o for o in out if o.section == "body" and "本文13" in o.text)
        from voice_knowledge import gender_of
        self.assertEqual(gender_of(b13.va), "female"); self.assertEqual(rep["warnings"], [])

    def test_unreadable_header_is_reported_not_silent(self):
        ls = parse_txt("導入。\n口コミ1（74歳・男性）\n本文。\n口コミ2 ※欠番\n本文。\n口コミ3（60歳・女性）\n本文。")
        self.assertEqual(suspect_headers([l.text for l in ls]), [3])
        _, rep = assign_ichikumi(ls, speakers(), VoiceRef("No.7", "読み聞かせ"))
        self.assertTrue(any("không đọc được" in w for w in rep["warnings"]))


class Real004Tests(unittest.TestCase):
    """Kịch bản thật 004 (ảnh chụp: bản cũ chỉ nhận 17/25 tiêu đề)."""
    @classmethod
    def setUpClass(cls):
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ichikumi_sample_004.txt")
        cls.lines = parse_txt(open(path, encoding="utf-8-sig").read())
        cls.out, cls.rep = assign_ichikumi(cls.lines, speakers(), VoiceRef("四国めたん", "ノーマル", {}, "Narrator - 四国めたん"))

    def test_all_25_headers_found(self):
        self.assertEqual(sum(1 for o in self.out if o.section == "header"), 25)
        self.assertEqual(self.rep["testimonials"], 25)
        self.assertEqual(suspect_headers([l.text for l in self.lines]), [])
        self.assertEqual(self.rep["header_candidates"], 25)

    def test_headers_intro_outro_all_narrator(self):
        for o in self.out:
            if o.section in ("intro", "header", "outro"):
                self.assertEqual(o.va, "四国めたん", o.text[:20])
        self.assertEqual([o.section for o in self.out].count("outro"), 7)

    def test_each_testimonial_one_voice_matching_gender(self):
        from voice_knowledge import gender_of
        by = {}
        for o in self.out:
            if o.section == "body": by.setdefault(o.group, set()).add(o.va)
        self.assertTrue(all(len(v) == 1 for v in by.values()))
        for o in self.out:
            if o.section == "header":
                h = parse_header(o.text)
                va = next(iter(by[o.group]))
                if h["gender"] != "unknown": self.assertEqual(gender_of(va), h["gender"], o.text)

    def test_only_couple_header_is_blank(self):
        self.assertEqual([i for i, o in enumerate(self.out) if not o.va], [27])
        self.assertTrue(any("夫婦" in w for w in self.rep["warnings"]))


class OtherModesTests(unittest.TestCase):
    def test_off_uses_narrator_then_fallback_then_blank(self):
        ls = [make_line("a"), make_line("b")]
        n = VoiceRef("No.7", "ノーマル", {}, "MC")
        self.assertTrue(all(l.narrator and l.va == "No.7" for l in assign(ls, MODE_OFF, speakers(), None, n)[0]))
        fb = VoiceRef("ずんだもん", "ノーマル")
        o = assign(ls, MODE_OFF, speakers(), None, None, fb)[0]
        self.assertEqual((o[0].va, o[0].narrator), ("ずんだもん", False))
        self.assertEqual(assign(ls, MODE_OFF, speakers(), None)[0][0].va, "")

    def test_multi_and_mono_run(self):
        ls = [make_line("お主、なかなかやるのじゃ！"), make_line("わたくしにお任せくださいませ。")]
        o, _ = assign(ls, MODE_MULTI, speakers(), ContextAnalyzer())
        self.assertEqual(o[0].va, "ちび式じい"); self.assertTrue(all(l.has_voice() for l in o))
        o, _ = assign(ls, MODE_MONO, speakers(), ContextAnalyzer(), VoiceRef("No.7", "ノーマル"))
        self.assertEqual({l.va for l in o}, {"No.7"})

    def test_narrator_tag_names(self):
        for n in ("Narrator A", "my narrator", "MC chính", "Giọng MC", "ナレーター1"):
            self.assertTrue(is_narrator_name(n), n)
        for n in ("MCU", "Zundamon", "Camcorder", ""):
            self.assertFalse(is_narrator_name(n), n)

    def test_swap_narrator_one_undo_step(self):
        m = ScriptModel()
        ls, _ = assign_ichikumi(sample_lines(), speakers(), VoiceRef("No.7", "ノーマル", {}, "Narrator 1"))
        m.load(ls)
        before = list(m.lines)
        n = m.swap_narrator(is_narrator_line, "四国めたん", "ノーマル", {"pitch": 0.1}, "MC Metan")
        self.assertEqual(n, 1 + 25 + 2)
        self.assertTrue(all(l.va == "四国めたん" for l in m.lines if l.narrator))
        self.assertTrue(all(l.va != "四国めたん" for l in m.lines if not l.narrator))
        m.undo(); self.assertEqual(m.lines, before)


class Ymm4Tests(unittest.TestCase):
    def lines(self):
        ls, _ = assign_ichikumi(sample_lines()[:4], speakers(), VoiceRef("ずんだもん", "ノーマル"))
        return ls

    def test_txt_format_and_escape(self):
        ls = [make_line("「引用」です。次の文。", va="ずんだもん", style="ノーマル")]
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "a.txt")
            rep = export_ymm4(ls, p, Ymm4Options(fmt="txt", encoding="utf-8"))
            self.assertEqual(open(p, encoding="utf-8").read(), "ずんだもん「\\「引用\\」です。」\nずんだもん「次の文。」\n")
            self.assertEqual(rep["lines"], 2)

    def test_csv_no_header_utf8_bom_and_quoting(self):
        ls = [make_line("あ、い。う", va="四国めたん", style="ささやき")]
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "a.csv")
            export_ymm4(ls, p, Ymm4Options(fmt="csv", split_sentences=False))
            raw = open(p, "rb").read()
            self.assertTrue(raw.startswith(b"\xef\xbb\xbf"))
            self.assertEqual(raw.decode("utf-8-sig"), '四国めたん（ささやき）,"あ、い。う"'.replace('"あ、い。う"', "あ、い。う") + "\r\n")

    def test_missing_voice_reported_not_written(self):
        ls = [make_line("x", va="ずんだもん", style="ノーマル"), make_line("y")]
        rows, rep = build_rows(ls, Ymm4Options())
        self.assertEqual(rep["missing"], [1]); self.assertEqual(len(rows), 1)

    def test_narrator_name_and_comments(self):
        ls = self.lines()
        rows, rep = build_rows(ls, Ymm4Options(fmt="txt", narrator_name="ナレーター"))
        self.assertEqual(rows[0][0], "line"); self.assertEqual(rows[0][1], "ナレーター")
        self.assertTrue(any(r[0] == "comment" and r[1].startswith("口コミ1") for r in rows))


class PresetTests(unittest.TestCase):
    def test_store_and_narrator(self):
        with tempfile.TemporaryDirectory() as d:
            s = PresetStore(os.path.join(d, "p.json"))
            s.upsert("Narrator Zunda", "ずんだもん", "ノーマル", {"volume": 1.3})
            s.upsert("Vui", "四国めたん", "あまあま", {})
            self.assertEqual(s.narrator_names(), ["Narrator Zunda"])
            r = PresetStore(os.path.join(d, "p.json")).to_ref("Narrator Zunda")
            self.assertEqual((r.va, r.style, r.settings), ("ずんだもん", "ノーマル", {"volume": 1.3}))

    def test_corrupt_file(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "p.json"); open(p, "w", encoding="utf-8").write("{hỏng")
            self.assertEqual(PresetStore(p).items, []); self.assertTrue(os.path.exists(p + ".corrupt"))


FAKE = textwrap.dedent('''
    import http.server, sys
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200); self.end_headers(); self.wfile.write(b'"0.0.0"')
        def log_message(self,*a): pass
    http.server.HTTPServer(("127.0.0.1", int(sys.argv[1])), H).serve_forever()
''')


class EngineTests(unittest.TestCase):
    def test_find_exe(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(find_engine_exe(d, env={}), "")
            p = os.path.join(d, "VOICEVOX_ENGINE", "windows-nvidia"); os.makedirs(p)
            open(os.path.join(p, "run.exe"), "w").close()
            self.assertEqual(find_engine_exe(d, env={}), os.path.join(p, "run.exe"))

    def test_start_wait_stop_real_process(self):
        s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
        with tempfile.TemporaryDirectory() as d:
            script = os.path.join(d, "fake.py"); open(script, "w").write(FAKE)
            host = f"http://127.0.0.1:{port}"
            L = EngineLauncher("x", host, command=[sys.executable, script, str(port)])
            self.assertFalse(is_alive(host))
            self.assertTrue(L.start())
            ok, msg = L.wait_ready(timeout=15)
            self.assertTrue(ok, msg); self.assertTrue(is_alive(host))
            L2 = EngineLauncher("x", host, command=[sys.executable, script, str(port)])
            self.assertFalse(L2.start()); L2.stop(); self.assertTrue(is_alive(host))      # không tắt engine không phải của mình
            L.stop(); time.sleep(0.5); self.assertFalse(is_alive(host))

    def test_start_twice_does_not_spawn_twice(self):
        L = EngineLauncher("x", "http://127.0.0.1:59998", command=[sys.executable, "-c", "import time; time.sleep(5)"])
        self.assertTrue(L.start()); pid = L.proc.pid
        self.assertTrue(L.start()); self.assertEqual(L.proc.pid, pid); L.stop()

    def test_dead_process_reports(self):
        L = EngineLauncher("x", "http://127.0.0.1:59999", use_gpu=False, command=[sys.executable, "-c", "raise SystemExit(3)"])
        L.start(); ok, msg = L.wait_ready(timeout=10)
        self.assertFalse(ok); self.assertIn("thoát sớm", msg)

class Wrap40AndCreditTests(unittest.TestCase):
    def test_wrap_40_levels_and_kinsoku(self):
        from voice_text import is_kinsoku_safe, wrap_japanese_lines
        self.assertEqual(wrap_japanese_lines("短い文です。", 40), ["短い文です。"])
        s2 = "十文字くらい。十五文字くらいの文です。さらに長い文が続きますがどうでしょうか。"
        out2 = wrap_japanese_lines(s2, 40)
        self.assertTrue(all(len(x) <= 40 for x in out2))
        self.assertEqual("".join(out2), s2)
        s3 = "彼は「もう大丈夫だよ」と言って、静かに部屋を出て行ったのですが、誰も気づきませんでした。"
        out3 = wrap_japanese_lines(s3, 40)
        self.assertTrue(all(len(x) <= 40 for x in out3))
        self.assertFalse(any(x.startswith("と言って") for x in out3))
        s4 = "昨日東京都庁の会議室で新しい介護保険制度について三時間ほど話し合いが行われました。"
        out4 = wrap_japanese_lines(s4, 40)
        self.assertTrue(all(len(x) <= 40 for x in out4))
        self.assertEqual("".join(out4), s4)
        for a, b in zip(out4, out4[1:]):
            self.assertTrue(is_kinsoku_safe(a, b))

    def test_model_split_lines_and_credits(self):
        from voice_model import ScriptModel, make_line
        from voice_text import wrap_japanese_lines
        from voice_ymm4 import render_credits
        m = ScriptModel()
        m.load([make_line("彼は「もう大丈夫だよ」と言って、静かに部屋を出て行ったのですが、誰も気づきませんでした。", va="青山龍星", style="ノーマル", group=5, section="body")])
        uids = m.split_lines([0], lambda t: wrap_japanese_lines(t, 40))
        self.assertEqual(len(uids), 2)
        self.assertEqual(m.lines[0].group, 5)
        self.assertEqual(m.lines[0].settings.get("delay"), 0.0)
        self.assertNotIn("delay", m.lines[1].settings)
        self.assertEqual(render_credits(m.lines), "VOICEVOX:青山龍星\n")
        m.undo()
        self.assertEqual(len(m), 1)

class KakiniwaTests(unittest.TestCase):
    def test_ymm4_char_map_and_json_loader(self):
        import json
        from voice_ymm4 import YMM4_CHAR_MAP, load_ymm4_characters_json, resolve_ymm4_name
        self.assertEqual(YMM4_CHAR_MAP["小夜/SAYO"], "Sayo")
        self.assertEqual(YMM4_CHAR_MAP["櫻歌ミコ"], "VOICEVOX/櫻歌ミコ - Ouka Miko")
        self.assertEqual(resolve_ymm4_name("四国めたん", "ノーマル"), "四国めたん - Shikoku Metan")
        self.assertEqual(resolve_ymm4_name("No.7", "読み聞かせ"), "No.7（読み聞かせ）")
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "ymm4-characters.json")
            with open(p, "w", encoding="utf-8") as f:
                json.dump({"characters": [
                    {"name": "Custom Sayo", "voice": {"Display": "VOICEVOX / 小夜/SAYO"}},
                ]}, f, ensure_ascii=False)
            cmap = load_ymm4_characters_json(p)
            self.assertEqual(cmap["小夜/SAYO"], "Custom Sayo")

    def test_export_kakiniwa_pack_spec_v1(self):
        import json
        from voice_kakiniwa import KakiniwaOptions, export_kakiniwa_pack
        from voice_model import make_line
        with tempfile.TemporaryDirectory() as d:
            se_src = os.path.join(d, "ting.wav")
            with open(se_src, "wb") as f:
                f.write(b"RIFF\x00\x00\x00\x00WAVE")
            pack_dir = os.path.join(d, "out_pack")
            lines = [
                make_line("口コミ1（65歳・女性）", va="四国めたん", style="ノーマル", section="header", group=1, narrator=True),
                make_line("彼は「もう大丈夫だよ」と言って、静かに部屋を出て行ったのですが、誰も気づきませんでした。",
                          va="波音リツ", style="ノーマル", section="body", group=1, settings={"delay": 1.2, "speed": 1.1}),
            ]
            opts = KakiniwaOptions(title="Test", episode="Ep1", serif_gap=0.2, split_mode="pack40", max_chars=40,
                                   header_se_path=se_src, copy_assets=True, include_stage_headers=True)
            rep = export_kakiniwa_pack(lines, pack_dir, opts)
            with open(rep["path"], "rb") as f:
                raw = f.read()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"))
            data = json.loads(raw.decode("utf-8"))
            self.assertEqual(data["version"], 1)
            self.assertEqual(data["characters"][0]["ymm4Name"], "四国めたん - Shikoku Metan")
            self.assertEqual(data["characters"][1]["ymm4Name"], "波音リツ - Namine Ritsu")
            for ch in data["characters"]:
                for pv in ch["voice"]["params"].values():
                    self.assertIsInstance(pv, (int, float))
            serifs = [e for e in data["events"] if e["type"] == "serif"]
            self.assertEqual(serifs[0]["se"][0]["path"], "assets/se/ting.wav")
            self.assertTrue(os.path.isfile(os.path.join(pack_dir, "assets", "se", "ting.wav")))
            self.assertAlmostEqual(serifs[-1]["pause"], 1.0, places=2)
            self.assertTrue(all(len(e["text"]) <= 40 for e in serifs))

if __name__ == "__main__":
    unittest.main(verbosity=2)
