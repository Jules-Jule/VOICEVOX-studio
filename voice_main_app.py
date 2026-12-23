# -*- coding: utf-8 -*-
"""
voice_main_app.py — VoiceVOX Studio Editor Pro (v2)
"""
import csv
import json
import logging
import os
import sys

from PySide6.QtCore import QItemSelectionModel, Qt, QTimer, QUrl
from PySide6.QtGui import QAction, QColor, QDesktopServices, QKeySequence
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QGroupBox,
                               QHBoxLayout, QHeaderView, QInputDialog, QLabel, QMenu, QMenuBar, QMessageBox,
                               QProgressBar, QPushButton, QSlider, QTableWidget, QTableWidgetItem, QVBoxLayout,
                               QWidget)

from voice_analyzer import ContextAnalyzer
from voice_api import VoiceVoxAPI
from voice_cache import NameResolver, VACache, make_default_translator
from voice_combo_widget import ColorLegend, VAPickerDialog, fill_style_combo, fill_va_combo, tint_item
from voice_dialogs import KakiniwaDialog, SettingsDialog, Ymm4Dialog
from voice_diag import build_report, verify_versions
from voice_engine import EngineLauncher, find_engine_exe, is_alive
from voice_kakiniwa import export_kakiniwa_pack
from voice_knowledge import AGE_VI, norm
from voice_model import DEFAULTS, ScriptModel, effective
from voice_presets import PresetStore
from voice_runtime import (APP_NAME, APP_VERSION, Settings, app_dir, disable_hang_watchdog, enable_hang_watchdog,
                           install_excepthook, setup_logging)
from voice_script_io import ScriptLoadError, load_script
from voice_script_modes import (IchikumiConfig, MODE_AUTO, MODE_ICHIKUMI, MODE_LABELS, MODE_MULTI, VoiceRef, assign,
                                detect_mode, is_narrator_line, is_narrator_name)
from voice_text import wrap_japanese_lines
from voice_workers import (AssignThread, AudioCache, AudioPlayer, EngineStartThread, ExportThread, PreviewThread,
                           SpeakerLoaderThread)
from voice_ymm4 import (character_checklist, export_credits, export_ymm4, load_name_map,
                        load_ymm4_characters_json, render_credits, save_name_map)

try:
    from auto_save import AutoSaveManager
except ImportError:
    class AutoSaveManager:
        def __init__(self, *a, **k): self.max_files = 2
        def save_session(self, data): return None
        def list_sessions(self): return []
        def load_session(self, sid): return None
        def clear_all(self): pass

log = logging.getLogger("app")
COL_STT, COL_TEXT, COL_VA, COL_STYLE, COL_ROLE, COL_CUSTOM = range(6)
YELLOW, RED = QColor(255, 243, 176), QColor(255, 205, 205)
SB = QMessageBox.StandardButton


def export_meta(lines, out_path, fmt="json"):
    keys = ["index", "text", "va_disp", "style_disp", "role", "status", "note"]
    if fmt == "json":
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(lines, f, ensure_ascii=False, indent=2)
    elif fmt == "csv":
        with open(out_path, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=keys)
            w.writeheader()
            for r in lines:
                w.writerow({k: r.get(k, "") for k in keys})
    else:
        with open(out_path, "w", encoding="utf-8") as f:
            for r in lines:
                f.write(f"[{r['index']}] {r['text']} | VA: {r['va_disp']} | Style: {r['style_disp']} | {r.get('status', '')}\n")


class VoiceTTSApp(QWidget):
    def __init__(self, settings=None, launcher=None):
        super().__init__()
        self.settings = settings or Settings()
        self.launcher = launcher
        self.setGeometry(150, 100, 1320, 840)
        self.setAcceptDrops(True)

        self.api = VoiceVoxAPI(self.settings["engine_host"])
        self.cache = VACache(translator=make_default_translator())
        self.resolver = NameResolver(self.cache)
        self.analyzer = ContextAnalyzer()
        self.model = ScriptModel()
        self.presets = PresetStore(os.path.join(app_dir(), "presets.json"))
        self.audio_cache = AudioCache()
        self.player = AudioPlayer(self)
        self.auto_save = AutoSaveManager(os.path.join(app_dir(), ".autosave"))
        self.speakers = []
        self._file_path = ""
        self._pending_assign = False
        self._loading = False
        self._refreshing = False
        self._threads = []
        self.ethread = self.pthread = None
        self._last_report = None

        self.init_ui()
        self._create_menu_bar()
        self.refresh_presets()
        self.refresh_table()
        self._autosave_timer = QTimer(self)
        self._autosave_timer.timeout.connect(self._do_autosave)
        self._autosave_timer.start(60000)
        try:
            self._heartbeat = enable_hang_watchdog()
            self._hb_timer = QTimer(self)
            self._hb_timer.timeout.connect(self._heartbeat)
            self._hb_timer.start(1000)
        except Exception:
            log.exception("Không bật được watchdog")
        QTimer.singleShot(0, self._startup)

    def init_ui(self):
        root = QVBoxLayout()
        self._root = root

        top = QHBoxLayout()
        self.file_label = QLabel("Chưa chọn kịch bản (.txt / .srt) — có thể kéo thả file vào cửa sổ")
        self.btn_open = QPushButton("Mở kịch bản…")
        self.btn_new = QPushButton("Phiên mới")
        self.lbl_engine = QLabel("Engine: …")
        self.btn_engine = QPushButton("Khởi động engine")
        top.addWidget(self.file_label, 1)
        top.addWidget(self.btn_open); top.addWidget(self.btn_new)
        top.addWidget(self.lbl_engine); top.addWidget(self.btn_engine)
        root.addLayout(top)

        mode = QHBoxLayout()
        self.cb_mode = QComboBox()
        for k, label in MODE_LABELS.items():
            self.cb_mode.addItem(label, k)
        self.cb_mode.setCurrentIndex(max(0, self.cb_mode.findText(MODE_LABELS.get(self.settings["mode"], ""))))
        self.btn_reassign = QPushButton("Gán lại (F5)")
        self.cb_narrator = QComboBox()
        self.btn_set_narrator = QPushButton("Đặt giọng đang chọn làm Narrator…")
        self.btn_swap_narrator = QPushButton("Đổi VA narrator…")
        mode.addWidget(QLabel("Chế độ gán VA:")); mode.addWidget(self.cb_mode, 1); mode.addWidget(self.btn_reassign)
        mode.addWidget(QLabel("  Narrator:")); mode.addWidget(self.cb_narrator, 1)
        mode.addWidget(self.btn_set_narrator); mode.addWidget(self.btn_swap_narrator)
        root.addLayout(mode)

        self.table = QTableWidget()
        self.table.setColumnCount(6)
        self.table.setHorizontalHeaderLabels(["STT", "Nội dung", "VA", "Style", "Vai", "⚙️"])
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.ExtendedSelection)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.setColumnWidth(COL_STT, 45); self.table.setColumnWidth(COL_TEXT, 520)
        self.table.setColumnWidth(COL_VA, 190); self.table.setColumnWidth(COL_STYLE, 130)
        self.table.setColumnWidth(COL_ROLE, 90); self.table.setColumnWidth(COL_CUSTOM, 32)
        hdr = self.table.horizontalHeader()
        hdr.setStretchLastSection(False)
        hdr.setMinimumSectionSize(28)
        hdr.setSectionResizeMode(COL_STT, QHeaderView.ResizeMode.Fixed)
        hdr.setSectionResizeMode(COL_TEXT, QHeaderView.ResizeMode.Stretch)
        for col in (COL_VA, COL_STYLE, COL_ROLE, COL_CUSTOM):
            hdr.setSectionResizeMode(col, QHeaderView.ResizeMode.Interactive)
        root.addWidget(self.table, 1)
        self.lbl_summary = QLabel("")
        root.addWidget(self.lbl_summary)

        grp = QGroupBox("Bộ lọc & lựa chọn giọng đọc")
        h = QHBoxLayout()
        self.gender_filter = QComboBox(); self.gender_filter.addItems(["Tất cả", "Nam", "Nữ", "Khác"])
        self.age_filter = QComboBox(); self.age_filter.addItems(["Tất cả"] + [AGE_VI[a] for a in ("child", "teen", "adult", "old")])
        self.style_filter = QComboBox(); self.style_filter.addItem("Tất cả")
        self.cb_voice = QComboBox(); self.cb_voice.addItem("(Đang tải…)")
        self.cb_style = QComboBox(); self.cb_style.addItem("(Đang tải…)")
        self.btn_apply_voice = QPushButton("Gán giọng này cho dòng chọn")
        for lbl, w in (("Giới tính:", self.gender_filter), ("Độ tuổi:", self.age_filter), ("Phong cách:", self.style_filter),
                       ("VA:", self.cb_voice), ("Style:", self.cb_style)):
            h.addWidget(QLabel(lbl)); h.addWidget(w)
        h.addWidget(self.btn_apply_voice)
        grp.setLayout(h)
        root.addWidget(grp)
        root.addWidget(ColorLegend())

        pg = QGroupBox("Thông số phát âm — áp cho DÒNG ĐANG CHỌN (chọn nhiều dòng = áp cho tất cả; double-click slider = về mặc định)")
        pv = QVBoxLayout()
        r1, r2 = QHBoxLayout(), QHBoxLayout()
        self.params = {}
        for key, label, rng, scale, fmt in (("speed", "Tốc độ", (50, 200), 100, lambda v: f"{v:.2f}x"),
                                            ("pitch", "Cao độ", (-50, 50), 100, lambda v: f"{v:+.2f}"),
                                            ("intonation", "Ngữ điệu", (0, 200), 100, lambda v: f"{v:.2f}"),
                                            ("volume", "Âm lượng", (30, 200), 100, lambda v: f"{v:.2f}")):
            sld = QSlider(Qt.Orientation.Horizontal)
            sld.setRange(*rng)
            sld.setValue(int(round(DEFAULTS[key] * scale)))
            lbl = QLabel(fmt(DEFAULTS[key]))
            sld.valueChanged.connect(lambda v, k=key, l=lbl, sc=scale, f=fmt: self._on_param(k, v / sc, l, f))
            sld.mouseDoubleClickEvent = lambda e, k=key: self._reset_param(k)
            self.params[key] = (sld, lbl, scale, fmt)
            r1.addWidget(QLabel(label + ":")); r1.addWidget(sld, 1); r1.addWidget(lbl)
        self.sp_line_delay = self._spin(0.0, 10.0, 0.3, 0.05)
        self.sp_delay = self._spin(0.0, 10.0, float(self.settings["delay"]), 0.05)
        self.sp_lead = self._spin(0.0, 30.0, float(self.settings["lead_silence"]), 0.1)
        self.sp_tail = self._spin(0.0, 30.0, float(self.settings["tail_silence"]), 0.1)
        self.sp_line_delay.valueChanged.connect(self._on_line_delay)
        self.sp_delay.valueChanged.connect(self._on_global_changed)
        self.sp_lead.valueChanged.connect(self._on_global_changed)
        self.sp_tail.valueChanged.connect(self._on_global_changed)
        for lbl, w in (("Trễ sau dòng này (s):", self.sp_line_delay), ("Trễ giữa câu mặc định (s):", self.sp_delay),
                       ("Lặng đầu file (s):", self.sp_lead), ("Lặng cuối file (s):", self.sp_tail)):
            r2.addWidget(QLabel(lbl)); r2.addWidget(w)
        r2.addStretch()
        pv.addLayout(r1); pv.addLayout(r2)
        pg.setLayout(pv)
        root.addWidget(pg)

        pr = QHBoxLayout()
        self.cb_preset = QComboBox()
        self.btn_save_preset = QPushButton("Lưu preset")
        self.btn_del_preset = QPushButton("Xoá preset")
        self.btn_apply_preset = QPushButton("Áp preset cho dòng chọn")
        self.btn_wrap40 = QPushButton("Bẻ dòng ≤ 40 ký tự (Ctrl+L)")
        self.btn_wrap40.setToolTip("Tự tách/bẻ các dòng đang chọn (hoặc toàn bảng) theo 4 mức ≤ 40 ký tự + Kinsoku")
        for w in (QLabel("Preset:"), self.cb_preset, self.btn_save_preset, self.btn_del_preset, self.btn_apply_preset):
            pr.addWidget(w)
        pr.addStretch()
        pr.addWidget(self.btn_wrap40)
        root.addLayout(pr)

        bottom_ops = QHBoxLayout()
        g_audio = QGroupBox("Nghe thử & Xuất Audio (VOICEVOX)")
        ac = QHBoxLayout(g_audio)
        self.btn_preview = QPushButton("Nghe thử")
        self.btn_stop = QPushButton("Dừng nghe (Esc)")
        self.btn_export = QPushButton("Xuất audio (Ctrl+E)")
        self.btn_pause, self.btn_resume, self.btn_cancel = QPushButton("Tạm dừng"), QPushButton("Tiếp tục"), QPushButton("Huỷ xuất")
        self.cmb_format = QComboBox(); self.cmb_format.addItems(["WAV", "MP3", "Cả WAV và MP3"])
        self.cmb_format.setCurrentText({"wav": "WAV", "mp3": "MP3", "both": "Cả WAV và MP3"}.get(
            str(self.settings["output_format"]).lower(), "MP3"))
        self.cmb_bitrate = QComboBox(); self.cmb_bitrate.addItems(["128", "192", "256", "320"])
        self.cmb_bitrate.setCurrentText(str(self.settings["mp3_bitrate"]))
        self.cmb_meta = QComboBox(); self.cmb_meta.addItems(["json", "csv", "txt"])
        for lbl, w in (("Định dạng:", self.cmb_format), ("kbps:", self.cmb_bitrate), ("Meta:", self.cmb_meta)):
            ac.addWidget(QLabel(lbl)); ac.addWidget(w)
        for w in (self.btn_preview, self.btn_stop, self.btn_export, self.btn_pause, self.btn_resume, self.btn_cancel):
            ac.addWidget(w)

        g_script = QGroupBox("Xuất Kịch bản & Credit (không tạo audio)")
        sc = QHBoxLayout(g_script)
        self.btn_ymm4 = QPushButton("Xuất kịch bản YMM4…")
        self.btn_kakiniwa = QPushButton("Xuất gói Kakiniwa…")
        self.btn_credits = QPushButton("Xuất Credit…")
        sc.addWidget(self.btn_ymm4)
        sc.addWidget(self.btn_kakiniwa)
        sc.addWidget(self.btn_credits)

        bottom_ops.addWidget(g_audio, 1)
        bottom_ops.addWidget(g_script)
        root.addLayout(bottom_ops)

        self.progress = QProgressBar(); self.progress.setValue(0)
        self.status_label = QLabel("Sẵn sàng.")
        root.addWidget(self.progress); root.addWidget(self.status_label)
        self.setLayout(root)

        self.btn_open.clicked.connect(self.choose_file)
        self.btn_new.clicked.connect(self.new_session)
        self.btn_engine.clicked.connect(lambda: self.start_engine_async(force=True))
        self.btn_reassign.clicked.connect(self.reassign)
        self.btn_set_narrator.clicked.connect(self.set_current_as_narrator)
        self.btn_swap_narrator.clicked.connect(self.swap_narrator_dialog)
        self.cb_mode.currentIndexChanged.connect(self._on_mode_changed)
        self.cb_narrator.currentIndexChanged.connect(self._on_narrator_changed)
        for cb in (self.gender_filter, self.age_filter, self.style_filter):
            cb.currentTextChanged.connect(self.fill_va_list)
        self.cb_voice.currentIndexChanged.connect(self.on_va_changed)
        self.btn_apply_voice.clicked.connect(lambda: self._apply_current_voice(self._sel_rows()))
        self.btn_save_preset.clicked.connect(self.save_preset)
        self.btn_del_preset.clicked.connect(self.delete_preset)
        self.btn_apply_preset.clicked.connect(lambda: self.apply_preset_to_rows(self._sel_rows()))
        self.btn_wrap40.clicked.connect(lambda: self.wrap_rows_40(self._sel_rows()))
        self.cb_preset.currentIndexChanged.connect(self._on_preset_selected)
        self.btn_preview.clicked.connect(self.on_preview)
        self.btn_stop.clicked.connect(self.stop_preview)
        self.btn_export.clicked.connect(self.on_export)
        self.btn_ymm4.clicked.connect(self.on_export_ymm4)
        self.btn_kakiniwa.clicked.connect(self.on_export_kakiniwa)
        self.btn_credits.clicked.connect(self.on_export_credits)
        self.btn_pause.clicked.connect(lambda: self._ctl("pause", "Đã tạm dừng."))
        self.btn_resume.clicked.connect(lambda: self._ctl("resume", "Đang tiếp tục…"))
        self.btn_cancel.clicked.connect(lambda: self._ctl("cancel", "Đang huỷ…"))
        self.table.itemSelectionChanged.connect(self._on_selection_changed)
        self.table.itemDoubleClicked.connect(self._on_double_click)
        self.table.customContextMenuRequested.connect(self.show_table_context_menu)
        self._set_export_running(False)

    @staticmethod
    def _spin(lo, hi, val, step):
        s = QDoubleSpinBox()
        s.setRange(lo, hi); s.setSingleStep(step); s.setDecimals(2); s.setValue(val)
        return s

    def _act(self, text, fn, shortcut=None, table_ctx=False, shortcuts=None):
        a = QAction(text, self)
        a.triggered.connect(lambda *_: fn())
        if shortcuts:
            a.setShortcuts(shortcuts)
        elif shortcut:
            a.setShortcut(shortcut)
        if table_ctx:
            a.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            self.table.addAction(a)
        return a

    def _create_menu_bar(self):
        mb = QMenuBar(self)
        f = QMenu("&File", self)
        f.addAction(self._act("&Mở kịch bản…", self.choose_file, QKeySequence.StandardKey.Open))
        f.addAction(self._act("Phiên &mới (xoá kịch bản hiện tại)", self.new_session, QKeySequence.StandardKey.New))
        f.addSeparator()
        f.addAction(self._act("Xuất &audio…", self.on_export, "Ctrl+E"))
        f.addAction(self._act("Xuất kịch bản &YMM4…", self.on_export_ymm4, "Ctrl+Shift+Y"))
        f.addAction(self._act("Xuất gói &Kakiniwa (YMM4 Pack)…", self.on_export_kakiniwa, "Ctrl+Shift+K"))
        f.addAction(self._act("Xuất file &Credit VOICEVOX…", self.on_export_credits))
        f.addSeparator()
        self.recent_menu = QMenu("Phục hồi session &gần đây", self)
        f.addMenu(self.recent_menu)
        f.addAction(self._act("Xoá tất cả auto-save", self._clear_all_autosave))
        f.addSeparator()
        f.addAction(self._act("&Thoát", self.close, "Ctrl+Q"))
        mb.addMenu(f)

        e = QMenu("&Edit", self)
        self.act_undo = self._act("&Undo", self.do_undo, QKeySequence.StandardKey.Undo)
        self.act_redo = self._act("&Redo", self.do_redo, shortcuts=[QKeySequence(QKeySequence.StandardKey.Redo), QKeySequence("Ctrl+Shift+Z")])
        e.addAction(self.act_undo); e.addAction(self.act_redo); e.addSeparator()
        e.addAction(self._act("Chọn tất cả", lambda: self._select_rows(list(range(len(self.model)))), "Ctrl+A", table_ctx=True))
        e.addAction(self._act("Gán VA/Style…", lambda: self._pick_va(self._sel_rows()), "Ctrl+G", table_ctx=True))
        e.addAction(self._act("Áp preset…", lambda: self.apply_preset_to_rows(self._sel_rows()), "Ctrl+P", table_ctx=True))
        e.addAction(self._act("Bẻ dòng dài ≤ 40 ký tự…", lambda: self.wrap_rows_40(self._sel_rows()), "Ctrl+L", table_ctx=True))
        e.addAction(self._act("Sửa nội dung…", lambda: self.edit_text(self._sel_rows()), "F2", table_ctx=True))
        e.addAction(self._act("Chèn dòng trên", lambda: self.insert_rows(self._sel_rows(), True), "Ins", table_ctx=True))
        e.addAction(self._act("Chèn dòng dưới", lambda: self.insert_rows(self._sel_rows(), False), "Shift+Ins", table_ctx=True))
        e.addAction(self._act("Xoá dòng chọn", lambda: self.delete_rows(self._sel_rows()), "Del", table_ctx=True))
        e.addAction(self._act("Di chuyển lên", lambda: self.move_rows(self._sel_rows(), -1), "Ctrl+Up", table_ctx=True))
        e.addAction(self._act("Di chuyển xuống", lambda: self.move_rows(self._sel_rows(), 1), "Ctrl+Down", table_ctx=True))
        e.addAction(self._act("Xoá tuỳ chỉnh thông số dòng chọn", lambda: self.clear_settings(self._sel_rows())))
        mb.addMenu(e)

        n = QMenu("&Narrator", self)
        n.addAction(self._act("Đặt giọng đang chọn làm Narrator…", self.set_current_as_narrator))
        n.addAction(self._act("Đổi VA narrator…", self.swap_narrator_dialog))
        n.addAction(self._act("Gán lại theo chế độ hiện tại", self.reassign, "F5"))
        mb.addMenu(n)

        t = QMenu("&Công cụ", self)
        t.addAction(self._act("Khởi động VOICEVOX Engine", lambda: self.start_engine_async(force=True)))
        t.addAction(self._act("Cài đặt…", self.open_settings))
        t.addAction(self._act("Mở thư mục log", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.join(app_dir(), "logs")))))
        t.addAction(self._act("Dừng nghe thử", self.stop_preview, "Esc"))
        mb.addMenu(t)
        hm = QMenu("&Trợ giúp", self)
        hm.addAction(self._act("Chẩn đoán phiên bản & dữ liệu…", self.show_diagnostics))
        hm.addAction(self._act("Giới thiệu", lambda: QMessageBox.information(self, APP_NAME, f"{APP_NAME}\nPhiên bản {APP_VERSION}")))
        mb.addMenu(hm)
        self._root.insertWidget(0, mb)
        self._update_actions()
        self._refresh_recent_menu()

    def _startup(self):
        self.start_engine_async()
        QTimer.singleShot(500, self._check_autosave_on_startup)

    def _set_engine_state(self, kind, msg=""):
        icon = {"ok": "🟢", "wait": "🟡", "bad": "🔴"}.get(kind, "⚪")
        self.lbl_engine.setText(f"{icon} Engine")
        self.lbl_engine.setToolTip(msg)
        if msg:
            self.status_label.setText(msg)

    def start_engine_async(self, force=False):
        if is_alive(self.settings["engine_host"]):
            self._set_engine_state("ok", "VOICEVOX Engine đã chạy.")
            self.load_speakers_to_ui()
            return
        if self.launcher is None:
            exe = self.settings["engine_path"] or find_engine_exe(app_dir())
            if not exe:
                self._set_engine_state("bad", r"Không tìm thấy VOICEVOX_ENGINE\windows-nvidia\run.exe — chỉnh trong Công cụ → Cài đặt.")
                return
            self.launcher = EngineLauncher(exe, self.settings["engine_host"], bool(self.settings["engine_use_gpu"]))
        if not (self.settings["auto_start_engine"] or force):
            self._set_engine_state("bad", "Engine chưa chạy (đang tắt tự khởi động). Dùng nút 'Khởi động engine'.")
            return
        self._set_engine_state("wait", "Đang khởi động VOICEVOX Engine…")
        th = EngineStartThread(self.launcher, int(self.settings["engine_timeout_s"]))
        th.status.connect(self._on_engine_status)
        th.ready.connect(self._on_engine_ready)
        self._keep(th).start()

    def _on_engine_status(self, msg):
        self.status_label.setText(msg)

    def _on_engine_ready(self, ok, msg):
        self._set_engine_state("ok" if ok else "bad", msg)
        if ok:
            self.load_speakers_to_ui()

    def _keep(self, th):
        self._threads.append(th)
        th.finished.connect(self._reap_threads)
        return th

    def _reap_threads(self):
        self._threads = [t for t in self._threads if t.isRunning()]

    def load_speakers_to_ui(self):
        self.status_label.setText("Đang tải danh sách giọng đọc…")
        self.th_loader = self._keep(SpeakerLoaderThread(self.api, self.cache))
        self.th_loader.loaded.connect(self.on_speakers_loaded)
        self.th_loader.start()

    def on_speakers_loaded(self, speakers, msg):
        self.speakers = speakers
        if speakers:
            self.resolver.build(speakers)
            self.analyzer.reset()
            self.presets.ensure_canonical(self.resolver)
            self.fill_va_list()
            self._refresh_style_filter()
            self.refresh_presets()
            if self._pending_assign and len(self.model):
                self._assign_loaded()
            self._set_engine_state("ok")
        else:
            self.cb_voice.clear(); self.cb_voice.addItem("(Không có kết nối)")
            self.cb_style.clear(); self.cb_style.addItem("(Không có kết nối)")
            self._set_engine_state("bad")
        self.status_label.setText(msg)
        self.refresh_table()

    def _refresh_style_filter(self):
        cur = self.style_filter.currentText()
        self.style_filter.blockSignals(True)
        self.style_filter.clear()
        self.style_filter.addItem("Tất cả")
        self.style_filter.addItems(self.resolver.all_style_filter_labels())
        i = self.style_filter.findText(cur)
        self.style_filter.setCurrentIndex(i if i >= 0 else 0)
        self.style_filter.blockSignals(False)

    def fill_va_list(self, *_):
        if not self.resolver.speakers:
            return
        filtered = self.resolver.filter_speakers(gender=self.gender_filter.currentText(),
                                                 age=self.age_filter.currentText(), style_vi=self.style_filter.currentText())
        fill_va_combo(self.cb_voice, filtered, self.resolver)
        if filtered:
            fill_style_combo(self.cb_style, filtered[0], self.resolver)
        else:
            self.cb_style.clear(); self.cb_style.addItem("(Không có)")

    def on_va_changed(self, idx):
        sp = self.cb_voice.itemData(idx)
        if isinstance(sp, dict):
            fill_style_combo(self.cb_style, sp, self.resolver)

    def _current_voice_ref(self):
        sp = self.cb_voice.currentData()
        sid = self.cb_style.currentData()
        if not isinstance(sp, dict) or sid is None:
            return None
        st = next((s for s in sp["styles"] if s["id"] == sid), None)
        return VoiceRef(sp["name"], st["name"]) if st else None

    def open_settings(self):
        dlg = SettingsDialog(self, self.settings)
        if dlg.exec():
            dlg.apply()
            self.status_label.setText("Đã lưu cài đặt (một số thay đổi có hiệu lực ở lần chạy sau).")

    def _sel_rows(self):
        return sorted({i.row() for i in self.table.selectedIndexes()})

    def _select_rows(self, rows):
        self._refreshing = True
        self.table.clearSelection()
        if rows:
            sm, mdl = self.table.selectionModel(), self.table.model()
            for r in rows:
                sm.select(mdl.index(r, 0), QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows)
        self._refreshing = False
        self._sync_params()

    def _resolve(self, ln):
        sp = self.resolver.find_speaker(ln.va) if (ln.va and self.resolver.speakers) else None
        st = None
        if sp and ln.style:
            st = next((s for s in sp["styles"] if norm(s["name"]) == norm(ln.style) and s.get("type", "talk") == "talk"), None)
        return sp, st

    def _style_id(self, ln):
        sp, st = self._resolve(ln)
        return st["id"] if st else None

    def _item(self, text, tip=""):
        it = QTableWidgetItem(text)
        if tip:
            it.setToolTip(tip)
        return it

    def _set_custom_cell(self, i, ln):
        cust = self._item("")
        if ln.settings or ln.preset:
            cust.setText("🎨" if ln.preset else "⚙️")
            cust.setToolTip("\n".join([f"Preset: {ln.preset}"] * bool(ln.preset) + [f"{k}: {v}" for k, v in ln.settings.items()]))
            cust.setForeground(QColor(33, 100, 200))
        self.table.setItem(i, COL_CUSTOM, cust)

    def _fill_row(self, i, ln):
        t = self.table
        t.setItem(i, COL_STT, self._item(str(i + 1)))
        text_it = self._item(ln.text, ln.note)
        t.setItem(i, COL_TEXT, text_it)
        sp, st = self._resolve(ln)
        va_it, st_it = self._item(""), self._item("")
        if not ln.has_voice():
            va_it.setBackground(YELLOW); st_it.setBackground(YELLOW)
            va_it.setToolTip("Chưa gán VA — double-click để chọn." + (f"\n{ln.note}" if ln.note else ""))
        elif sp and st:
            va_it.setText(self.resolver.va_display(sp)); st_it.setText(self.resolver.style_display(sp, st))
            g, a, ages = self.resolver.gender_age(sp, st)
            tint_item(va_it, g, a, ages); tint_item(st_it, g, a, ages)
        else:
            va_it.setText(ln.va); st_it.setText(ln.style)
            va_it.setBackground(RED); st_it.setBackground(RED)
            va_it.setToolTip("VA/Style này không có trong engine hiện tại (hoặc chưa tải xong danh sách giọng).")
        t.setItem(i, COL_VA, va_it); t.setItem(i, COL_STYLE, st_it)
        if ln.warn and ln.has_voice():
            text_it.setBackground(YELLOW)
        role = ""
        if ln.section == "header":
            role = "🎙 Tiêu đề"
        elif ln.section in ("intro", "outro"):
            role = "🎙 " + ("Mở đầu" if ln.section == "intro" else "Kết")
        elif ln.narrator:
            role = "🎙 Narrator"
        elif ln.section == "body":
            role = f"👤 #{ln.group}"
        t.setItem(i, COL_ROLE, self._item(role))
        self._set_custom_cell(i, ln)

    def refresh_table(self, select_uids=None):
        uids = select_uids if select_uids is not None else self.model.uids(self._sel_rows())
        self._refreshing = True
        self.table.blockSignals(True)
        self.table.setUpdatesEnabled(False)
        try:
            self.table.setRowCount(len(self.model))
            for i, ln in enumerate(self.model.lines):
                self._fill_row(i, ln)
        finally:
            self.table.setUpdatesEnabled(True)
            self.table.blockSignals(False)
            self._refreshing = False
        rows = [self.model.index_of(u) for u in uids]
        self._select_rows([r for r in rows if r >= 0])
        self._update_actions()
        self._update_summary()

    def refresh_rows(self, rows):
        self._refreshing = True
        for i in rows:
            if 0 <= i < len(self.model):
                self._fill_row(i, self.model.lines[i])
        self._refreshing = False
        self._update_actions()
        self._update_summary()

    def refresh_custom(self, rows):
        self._refreshing = True
        for i in rows:
            if 0 <= i < len(self.model):
                self._set_custom_cell(i, self.model.lines[i])
        self._refreshing = False
        self._update_actions()
        self._update_summary()

    def _update_summary(self):
        n = len(self.model)
        miss = len(self.model.unassigned())
        mode = MODE_LABELS.get(self.cb_mode.currentData() or MODE_AUTO, "")
        self.lbl_summary.setText(f"{n} dòng • {n - miss} đã gán • {miss} CHƯA gán (tô vàng) • Chế độ: {mode}"
                                 + ("  ● chưa lưu" if self.model.dirty else ""))
        base = os.path.basename(self._file_path) if self._file_path else "Phiên mới"
        self.setWindowTitle(f"{APP_NAME} v{APP_VERSION} — {base}{' *' if self.model.dirty else ''}")

    def _update_actions(self):
        um = self.model.undo_mgr
        self.act_undo.setEnabled(um.can_undo()); self.act_redo.setEnabled(um.can_redo())
        self.act_undo.setText("&Undo" + (f": {um.undo_label()}" if um.can_undo() else ""))
        self.act_redo.setText("&Redo" + (f": {um.redo_label()}" if um.can_redo() else ""))

    def _on_selection_changed(self):
        if not self._refreshing:
            self._sync_params()

    def _sync_params(self):
        rows = self._sel_rows()
        ln = self.model.lines[rows[0]] if rows and rows[0] < len(self.model) else None
        self._loading = True
        try:
            for key, (sld, lbl, scale, fmt) in self.params.items():
                v = effective(ln, key) if ln else DEFAULTS[key]
                sld.blockSignals(True); sld.setValue(int(round(v * scale))); sld.blockSignals(False)
                lbl.setText(fmt(v))
            d = ln.settings.get("delay", self.sp_delay.value()) if ln else self.sp_delay.value()
            self.sp_line_delay.blockSignals(True); self.sp_line_delay.setValue(d); self.sp_line_delay.blockSignals(False)
        finally:
            self._loading = False

    def _on_param(self, key, value, lbl, fmt):
        lbl.setText(fmt(value))
        if self._loading:
            return
        rows = self._sel_rows()
        if rows and self.model.set_settings(rows, coalesce=("p", key, tuple(self.model.uids(rows))), **{key: value}):
            self.refresh_custom(rows)

    def _on_line_delay(self, v):
        if self._loading:
            return
        rows = self._sel_rows()
        if not rows:
            return
        if abs(v - self.sp_delay.value()) < 1e-9:
            changed = self.model.unset_settings(rows, "delay")
        else:
            changed = self.model.set_settings(rows, coalesce=("p", "delay", tuple(self.model.uids(rows))), delay=v)
        if changed:
            self.refresh_custom(rows)

    def _reset_param(self, key):
        rows = self._sel_rows()
        if rows and self.model.unset_settings(rows, key):
            self.refresh_custom(rows)
        self._sync_params()

    def _on_global_changed(self, *_):
        self.settings["delay"], self.settings["lead_silence"], self.settings["tail_silence"] = (
            self.sp_delay.value(), self.sp_lead.value(), self.sp_tail.value())
        try:
            self.settings.save()
        except OSError as e:
            log.warning("Không lưu được settings: %s", e)
        self._sync_params()

    def clear_settings(self, rows):
        if rows and self.model.clear_settings(rows):
            self.refresh_table()
            self._sync_params()

    def _confirm_discard(self):
        if self.model.dirty and len(self.model):
            r = QMessageBox.question(self, "Phiên hiện tại có thay đổi chưa lưu",
                                     "Bỏ phiên hiện tại và tiếp tục? (Có thể phục hồi từ auto-save nếu đã lưu.)",
                                     SB.Yes | SB.No)
            return r == SB.Yes
        return True

    def choose_file(self):
        if not self._confirm_discard():
            return
        fname, _ = QFileDialog.getOpenFileName(self, "Chọn kịch bản", self.settings["last_dir"], "Kịch bản (*.txt *.srt);;Tất cả (*)")
        if fname:
            self._open_path(fname)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        urls = [u.toLocalFile() for u in e.mimeData().urls()]
        if urls and self._confirm_discard():
            self._open_path(urls[0])

    def _open_path(self, fname):
        try:
            lines = load_script(fname)
        except ScriptLoadError as e:
            QMessageBox.warning(self, "Không mở được kịch bản", str(e))
            return
        except Exception as e:
            log.exception("Lỗi mở kịch bản")
            QMessageBox.critical(self, "Lỗi", f"Không đọc được file: {e}")
            return
        self._file_path = fname
        self.settings["last_dir"] = os.path.dirname(fname)
        self.file_label.setText(fname)
        self.model.load(lines)
        self.analyzer.reset()
        self.audio_cache.clear()
        self._pending_assign = True
        if self.speakers:
            self._assign_loaded()
        else:
            self.status_label.setText(f"Đã nạp {len(lines)} dòng — đang chờ VOICEVOX Engine để gán giọng…")
        self.refresh_table([])

    def _assign_loaded(self):
        self._pending_assign = False
        if self.model.dirty:
            return
        lines = list(self.model.lines)
        mode = self.cb_mode.currentData() or MODE_AUTO
        eff = detect_mode([l.text for l in lines]) if mode == MODE_AUTO else mode
        if eff == MODE_MULTI and len(lines) > 80:
            self._start_assign_async(lines, is_initial=True)
            return
        new = self._run_assign(lines)
        self.model.load(new)
        self.refresh_table([])

    def new_session(self):
        if not self._confirm_discard():
            return
        self.stop_preview()
        self.model.clear()
        self._file_path = ""
        self._pending_assign = False
        self.file_label.setText("Chưa chọn kịch bản (.txt / .srt) — có thể kéo thả file vào cửa sổ")
        self.progress.setValue(0)
        self.analyzer.reset()
        self.refresh_table([])
        self.status_label.setText("Đã bắt đầu phiên mới.")

    def _on_mode_changed(self, *_):
        self.settings["mode"] = self.cb_mode.currentData() or MODE_AUTO
        self._update_summary()

    def reassign(self):
        if not len(self.model):
            return
        if not self.speakers:
            self.status_label.setText("Chưa có danh sách giọng (engine chưa sẵn sàng).")
            return
        lines = list(self.model.lines)
        mode = self.cb_mode.currentData() or MODE_AUTO
        eff = detect_mode([l.text for l in lines]) if mode == MODE_AUTO else mode
        if eff == MODE_MULTI and len(lines) > 80:
            self._start_assign_async(lines, is_initial=False)
            return
        new = self._run_assign(lines)
        self.model.set_all(new, "Gán lại VA")
        self.refresh_table()

    def _start_assign_async(self, lines, is_initial=False):
        self.btn_reassign.setEnabled(False)
        self.status_label.setText(f"Đang phân tích ngữ cảnh ({len(lines)} dòng)…")
        th = AssignThread(lines, self.speakers, self.analyzer, is_initial=is_initial)
        th.progress.connect(self._on_assign_progress)
        th.done.connect(self._on_assign_done)
        self._keep(th).start()

    def _on_assign_progress(self, cur, total):
        if total > 0 and (cur == total or cur % 50 == 0):
            self.status_label.setText(f"Đang phân tích ngữ cảnh… ({cur}/{total})")

    def _on_assign_done(self, new_lines, rep, is_initial):
        self.btn_reassign.setEnabled(True)
        if is_initial:
            if not self.model.dirty:
                self.model.load(new_lines)
        else:
            self.model.set_all(new_lines, "Gán lại VA")
        self._apply_assign_report(new_lines, rep)
        self.refresh_table([] if is_initial else None)

    def _apply_assign_report(self, new, rep):
        blank = len(rep.get("blank", []))
        msg = f"Đã gán {len(new) - blank}/{len(new)} dòng • chế độ: {MODE_LABELS.get(rep['mode'], rep['mode'])}"
        if rep.get("testimonials"):
            msg += f" • {rep['testimonials']} testimonial (đọc được {rep['testimonials']}/{rep.get('header_candidates', '?')} dòng 口コミ)"
        if blank:
            msg += f" • {blank} dòng CHƯA gán (tô vàng)"
        self.status_label.setText(msg)
        self._last_report = rep
        warns = rep.get("warnings", [])
        if warns:
            QMessageBox.information(self, "Lưu ý khi gán VA", "\n".join(warns[:10]) + ("\n…" if len(warns) > 10 else ""))

    def _run_assign(self, lines):
        mode = self.cb_mode.currentData() or MODE_AUTO
        eff = detect_mode([l.text for l in lines]) if mode == MODE_AUTO else mode
        narrator = self._narrator_ref()
        if eff == MODE_ICHIKUMI and narrator is None:
            narrator = self._prompt_narrator()
        self.analyzer.reset()
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            new, rep = assign(lines, mode, self.speakers, self.analyzer, narrator, self._current_voice_ref(),
                              IchikumiConfig(unknown_gender=self.settings["ichikumi_unknown_gender"]))
        finally:
            QApplication.restoreOverrideCursor()
        self._apply_assign_report(new, rep)
        return new

    def _narrator_ref(self):
        name = self.cb_narrator.currentData()
        return self.presets.to_ref(name) if name else None

    def refresh_presets(self, select=None):
        cur = select or self.cb_preset.currentText()
        self.cb_preset.blockSignals(True)
        self.cb_preset.clear()
        self.cb_preset.addItems(self.presets.names())
        i = self.cb_preset.findText(cur)
        if i >= 0:
            self.cb_preset.setCurrentIndex(i)
        self.cb_preset.blockSignals(False)
        self._refresh_narrator_combo()

    def _refresh_narrator_combo(self, select=None):
        want = select or self.cb_narrator.currentData() or self.settings["narrator_preset"]
        names = self.presets.narrator_names()
        if not want and len(names) == 1:
            want = names[0]
        self.cb_narrator.blockSignals(True)
        self.cb_narrator.clear()
        self.cb_narrator.addItem("(chưa đặt Narrator)", "")
        for n in names:
            self.cb_narrator.addItem(f"🎙 {n}", n)
        i = next((k for k in range(self.cb_narrator.count()) if self.cb_narrator.itemData(k) == want), 0)
        self.cb_narrator.setCurrentIndex(i)
        self.cb_narrator.blockSignals(False)

    def _on_narrator_changed(self, *_):
        self.settings["narrator_preset"] = self.cb_narrator.currentData() or ""

    def _prompt_narrator(self):
        r = QMessageBox.question(self, "Chưa có Narrator",
                                 "Kịch bản Ichikumi cần giọng Narrator (đọc mở đầu, dòng 口コミ…, kết thúc).\nChọn giọng Narrator ngay?",
                                 SB.Yes | SB.No)
        if r != SB.Yes:
            return None
        res = VAPickerDialog.pick(self, self.resolver, self.speakers, "Chọn giọng Narrator")
        if not res:
            return None
        _, _, sid = res
        return self._save_narrator_from_style(sid)

    def _save_narrator_from_style(self, sid, params=None):
        sp, st = self.resolver.speaker_of_style(sid)
        if not sp:
            return None
        name = f"Narrator - {sp['name']}"
        self.presets.upsert(name, sp["name"], st["name"], params, self.resolver.va_display(sp), self.resolver.style_display(sp, st))
        self.refresh_presets(select=name)
        self._refresh_narrator_combo(select=name)
        self._on_narrator_changed()
        return self.presets.to_ref(name)

    def set_current_as_narrator(self):
        ref = self._current_voice_ref()
        if not ref:
            QMessageBox.warning(self, "Chưa chọn giọng", "Hãy chọn VA và Style ở khung 'Bộ lọc & lựa chọn giọng đọc' trước.")
            return
        default = f"Narrator - {ref.va}"
        name, ok = QInputDialog.getText(self, "Đặt Narrator", "Tên preset Narrator (phải chứa 'narrator' hoặc 'MC'):", text=default)
        if not ok or not name.strip():
            return
        name = name.strip()
        if not is_narrator_name(name):
            name = "Narrator - " + name
        sp = self.cb_voice.currentData()
        self.presets.upsert(name, ref.va, ref.style, self._current_params(), self.resolver.va_display(sp),
                            self.cb_style.currentText())
        self.refresh_presets(select=name)
        self._refresh_narrator_combo(select=name)
        self._on_narrator_changed()
        self.status_label.setText(f"Đã đặt Narrator: {name}. Dùng 'Đổi VA narrator…' để áp cho các dòng đã có.")

    def swap_narrator_dialog(self):
        names = self.presets.narrator_names() + [n for n in self.presets.names() if not is_narrator_name(n)]
        if not names:
            QMessageBox.information(self, "Chưa có preset", "Hãy tạo preset trước (nút 'Lưu preset' hoặc 'Đặt giọng đang chọn làm Narrator').")
            return
        name, ok = QInputDialog.getItem(self, "Đổi VA narrator", "Chọn preset thay thế cho TẤT CẢ dòng narrator:", names, 0, False)
        if not ok or not name:
            return
        ref = self.presets.to_ref(name)
        if not ref:
            QMessageBox.warning(self, "Preset lỗi", "Preset này chưa có VA/Style hợp lệ.")
            return
        n = self.model.swap_narrator(is_narrator_line, ref.va, ref.style, ref.settings, ref.preset)
        if not n:
            self.status_label.setText("Không có dòng narrator nào để đổi.")
            return
        if is_narrator_name(name):
            self._refresh_narrator_combo(select=name)
            self._on_narrator_changed()
        self.refresh_table()
        self.status_label.setText(f"Đã đổi {n} dòng narrator sang preset '{name}'.")

    def _on_double_click(self, item):
        r, c = item.row(), item.column()
        if c in (COL_VA, COL_STYLE):
            self._pick_va([r])
        elif c == COL_TEXT:
            self.edit_text([r])

    def _pick_va(self, rows):
        if not rows:
            return
        if not self.speakers:
            self.status_label.setText("Chưa có danh sách giọng (engine chưa sẵn sàng).")
            return
        sp, _ = self._resolve(self.model.lines[rows[0]])
        res = VAPickerDialog.pick(self, self.resolver, self.speakers, current_va=self.resolver.va_display(sp) if sp else None)
        if res:
            sp2, st2 = self.resolver.speaker_of_style(res[2])
            if sp2 and self.model.set_voice(rows, sp2["name"], st2["name"], narrator=False, preset=""):
                self.refresh_table()

    def _apply_current_voice(self, rows):
        ref = self._current_voice_ref()
        if not rows:
            self.status_label.setText("Chưa chọn dòng nào.")
        elif not ref:
            self.status_label.setText("Chưa chọn giọng ở khung lựa chọn.")
        elif self.model.set_voice(rows, ref.va, ref.style, narrator=False, preset=""):
            self.refresh_table()

    def insert_rows(self, rows, above=True):
        if not len(self.model):
            uids = self.model.insert(0, 1)
        elif not rows:
            return
        else:
            idx = min(rows) if above else max(rows) + 1
            tpl = self.model.lines[min(rows) if above else max(rows)]
            uids = self.model.insert(idx, len(rows), template=tpl)
        self.refresh_table(uids)

    def edit_text(self, rows):
        for r in rows:
            if r >= len(self.model):
                continue
            old = self.model.lines[r].text
            text, ok = QInputDialog.getMultiLineText(self, "Sửa nội dung", f"Dòng {r + 1}:", old)
            if ok:
                cleaned = text.replace("\r\n", "\n").strip()
                if cleaned != old:
                    self.model.replace_text(r, cleaned)
        self.refresh_table()

    def wrap_rows_40(self, rows):
        if not len(self.model):
            return
        targets = rows if rows else list(range(len(self.model)))
        uids = self.model.split_lines(targets, lambda t: wrap_japanese_lines(t, 40), zero_mid_delay=True)
        if not uids:
            self.status_label.setText("Các dòng được chọn đều đã ≤ 40 ký tự (hoặc không tách được thêm).")
            return
        self.refresh_table(uids)
        self.status_label.setText(f"Đã bẻ thành {len(uids)} dòng ngắn (≤ 40 ký tự, giữ nguyên VA/vai trò — Undo được).")

    def delete_rows(self, rows):
        if rows and self.model.delete(rows):
            self.refresh_table([])

    def move_rows(self, rows, delta):
        uids = self.model.uids(rows)
        if rows and self.model.move(rows, delta):
            self.refresh_table(uids)

    def do_undo(self):
        uids = self.model.uids(self._sel_rows())
        label = self.model.undo()
        self.status_label.setText(f"Undo: {label}" if label else "Không có gì để Undo.")
        self.refresh_table(uids)

    def do_redo(self):
        uids = self.model.uids(self._sel_rows())
        label = self.model.redo()
        self.status_label.setText(f"Redo: {label}" if label else "Không có gì để Redo.")
        self.refresh_table(uids)

    def show_table_context_menu(self, pos):
        rows = self._sel_rows()
        if not rows:
            r = self.table.rowAt(pos.y())
            if r < 0:
                return
            rows = [r]
        m = QMenu(self)
        m.addAction("Gán VA/Style…", lambda: self._pick_va(rows))
        m.addAction("Gán giọng đang chọn ở khung dưới", lambda: self._apply_current_voice(rows))
        m.addAction("Áp preset…", lambda: self.apply_preset_to_rows(rows))
        m.addSeparator()
        m.addAction("Bẻ dòng dài ≤ 40 ký tự", lambda: self.wrap_rows_40(rows))
        m.addAction("Chèn dòng trên", lambda: self.insert_rows(rows, True))
        m.addAction("Chèn dòng dưới", lambda: self.insert_rows(rows, False))
        m.addAction("Sửa nội dung…", lambda: self.edit_text(rows))
        m.addAction("Xoá dòng", lambda: self.delete_rows(rows))
        m.addAction("Di chuyển lên", lambda: self.move_rows(rows, -1))
        m.addAction("Di chuyển xuống", lambda: self.move_rows(rows, 1))
        m.addSeparator()
        m.addAction("Xoá tuỳ chỉnh thông số", lambda: self.clear_settings(rows))
        m.exec(self.table.viewport().mapToGlobal(pos))

    def _current_params(self):
        return {k: sld.value() / scale for k, (sld, _l, scale, _f) in self.params.items()}

    def _on_preset_selected(self, *_):
        p = self.presets.get(self.cb_preset.currentText())
        if not p or not self.resolver.speakers:
            return
        sp = self.resolver.find_speaker(p.get("va", "")) if p.get("va") else self.resolver.find_speaker(p.get("va_disp", ""))
        if not sp:
            return
        i = self.cb_voice.findText(self.resolver.va_display(sp))
        if i < 0:
            for flt in (self.gender_filter, self.age_filter, self.style_filter):
                flt.blockSignals(True); flt.setCurrentIndex(0); flt.blockSignals(False)
            self.fill_va_list()
            i = self.cb_voice.findText(self.resolver.va_display(sp))
        if i >= 0:
            self.cb_voice.setCurrentIndex(i)
            sid = self.resolver.find_style_id(sp, p.get("style", "")) or self.resolver.find_style_id(sp, p.get("style_disp", ""))
            if sid is not None:
                j = next((k for k in range(self.cb_style.count()) if self.cb_style.itemData(k) == sid), -1)
                if j >= 0:
                    self.cb_style.setCurrentIndex(j)

    def save_preset(self):
        ref = self._current_voice_ref()
        if not ref:
            QMessageBox.warning(self, "Chưa chọn giọng", "Hãy chọn VA và Style trước.")
            return
        name, ok = QInputDialog.getText(self, "Lưu preset", "Tên preset (chứa 'narrator'/'MC' để dùng làm Narrator):")
        if not ok or not name.strip():
            return
        sp = self.cb_voice.currentData()
        self.presets.upsert(name.strip(), ref.va, ref.style, self._current_params(),
                            self.resolver.va_display(sp), self.cb_style.currentText())
        self.refresh_presets(select=name.strip())

    def delete_preset(self):
        name = self.cb_preset.currentText()
        if name and self.presets.delete(name):
            self.refresh_presets()

    def apply_preset_to_rows(self, rows):
        if not rows or not self.presets.names():
            self.status_label.setText("Chưa chọn dòng hoặc chưa có preset.")
            return
        name, ok = QInputDialog.getItem(self, "Chọn preset", "Preset:", self.presets.names(), 0, False)
        ref = self.presets.to_ref(name) if ok and name else None
        if ref and self.model.set_voice(rows, ref.va, ref.style, narrator=is_narrator_name(name), preset=name,
                                        settings=ref.settings, label="Áp preset"):
            self.refresh_table()
            self._sync_params()

    def _build_rows(self, rows):
        edge = float(self.settings["engine_edge_silence"])
        out, bad = [], []
        for i in rows:
            ln = self.model.lines[i]
            if not ln.text.strip():
                continue
            sid = self._style_id(ln)
            if sid is None:
                bad.append(i)
                continue
            out.append({"text": ln.text, "style_id": sid, "speed": effective(ln, "speed"), "pitch": effective(ln, "pitch"),
                        "intonation": effective(ln, "intonation"), "volume": effective(ln, "volume"),
                        "delay": float(ln.settings.get("delay", self.sp_delay.value())),
                        "pre_silence": edge, "post_silence": edge, "_index": i})
        return out, bad

    def on_preview(self):
        rows = self._sel_rows()
        if not rows:
            self.status_label.setText("Chưa chọn dòng nào để nghe thử.")
            return
        data, bad = self._build_rows(rows)
        if bad:
            self._select_rows(bad)
            self.status_label.setText(f"⚠️ Dòng {bad[0] + 1}: chưa gán VA/Style hợp lệ.")
            return
        self.stop_preview()
        sess = self.player.start_session()
        th = PreviewThread(self.api, data, sess, gap=self.sp_delay.value(), cache=self.audio_cache)
        th.chunk_ready.connect(self.player.enqueue)
        th.status.connect(self._on_preview_status)
        th.done.connect(self._on_preview_done)
        self.pthread = self._keep(th)
        self.status_label.setText("Đang tổng hợp…")
        th.start()

    def _on_preview_status(self, msg, session):
        if session == self.player.session:
            self.status_label.setText(msg)

    def _on_preview_done(self, msg, session):
        if session == self.player.session and msg:
            self.status_label.setText(msg)

    def stop_preview(self):
        for th in list(self._threads):
            if isinstance(th, PreviewThread):
                th.cancel()
        self.player.stop()

    def _ensure_assigned(self):
        miss = self.model.unassigned()
        if not miss:
            return True
        ref = self._narrator_ref()
        if ref:
            r = QMessageBox.question(self, "Có dòng chưa gán VA",
                                     f"Có {len(miss)} dòng chưa gán VA. Dùng giọng Narrator '{ref.preset}' cho các dòng đó?",
                                     SB.Yes | SB.No)
            if r == SB.Yes:
                self.model.set_voice(miss, ref.va, ref.style, narrator=True, preset=ref.preset, settings=ref.settings,
                                     label="Gán Narrator cho dòng trống")
                self.refresh_table()
                return True
        else:
            QMessageBox.warning(self, "Có dòng chưa gán VA",
                                f"Có {len(miss)} dòng chưa gán VA (đã chọn sẵn). Hãy gán giọng hoặc đặt Narrator.")
        self._select_rows(miss)
        return False

    def on_export(self):
        if not len(self.model):
            self.status_label.setText("Chưa có dữ liệu!")
            return
        if not self._ensure_assigned():
            return
        outdir = QFileDialog.getExistingDirectory(self, "Chọn thư mục xuất", self.settings["last_dir"])
        if not outdir:
            return
        data, bad = self._build_rows(list(range(len(self.model))))
        if bad:
            self._select_rows(bad)
            self.status_label.setText(f"⚠️ Dòng {bad[0] + 1}: VA/Style không có trong engine hiện tại.")
            return
        meta = []
        for r in data:
            ln = self.model.lines[r["_index"]]
            sp, st = self._resolve(ln)
            meta.append({"index": r["_index"] + 1, "text": ln.text, "va_disp": self.resolver.va_display(sp),
                         "style_disp": self.resolver.style_display(sp, st), "role": "narrator" if ln.narrator else ln.section,
                         "status": "pending", "note": ln.note})
        base = os.path.splitext(os.path.basename(self._file_path))[0] if self._file_path else "output_audio"
        fmt = {"WAV": "wav", "MP3": "mp3"}.get(self.cmb_format.currentText(), "both")
        self.settings["output_format"], self.settings["mp3_bitrate"] = fmt, self.cmb_bitrate.currentText()
        self.settings["last_dir"] = outdir
        self.stop_preview()
        self.progress.setValue(0)
        self._set_export_running(True)
        self.status_label.setText("Đang xuất audio…")
        th = ExportThread(self.api, data, outdir, base, meta, self.cmb_meta.currentText(), export_meta,
                          self.sp_lead.value(), self.sp_tail.value(), fmt, int(self.cmb_bitrate.currentText()),
                          cache=self.audio_cache)
        th.progress.connect(self.progress.setValue)
        th.done.connect(self.on_export_done)
        self.ethread = self._keep(th)
        th.start()

    def on_export_done(self, out_path, msg):
        self._set_export_running(False)
        self.progress.setValue(100 if out_path else 0)
        self.status_label.setText(msg.splitlines()[0] if msg else "")
        if out_path:
            r = QMessageBox.question(self, "Xuất xong", msg + "\n\nMở thư mục chứa file?", SB.Yes | SB.No)
            if r == SB.Yes:
                QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(out_path)))
        else:
            QMessageBox.warning(self, "Xuất audio", msg)

    def _set_export_running(self, running):
        self.btn_export.setEnabled(not running)
        self.progress.setFormat("Đang xuất audio… %p%" if running else "%p%")
        for b in (self.btn_pause, self.btn_resume, self.btn_cancel):
            b.setEnabled(running)

    def _ctl(self, what, msg):
        th = self.ethread
        if th is not None and th in self._threads:
            getattr(th, what)()
            self.status_label.setText(msg)

    def _ymm4_char_map(self):
        return load_ymm4_characters_json(os.path.join(app_dir(), "ymm4-characters.json"))

    def on_export_ymm4(self):
        if not len(self.model):
            self.status_label.setText("Chưa có dữ liệu!")
            return
        if not self._ensure_assigned():
            return
        map_path = os.path.join(app_dir(), "ymm4_characters.json")
        dlg = Ymm4Dialog(self, self.model.lines, self.settings, load_name_map(map_path), self._ymm4_char_map())
        if not dlg.exec():
            return
        opts = dlg.options()
        ext = {"csv": "csv", "txt": "txt", "tsv": "tsv"}[opts.fmt]
        base = os.path.splitext(os.path.basename(self._file_path))[0] if self._file_path else "kich_ban"
        default = os.path.join(self.settings["last_dir"] or "", f"{base}_ymm4.{ext}")
        path, _ = QFileDialog.getSaveFileName(self, "Lưu kịch bản YMM4", default, f"Kịch bản (*.{ext})")
        if not path:
            return
        try:
            rep = export_ymm4(self.model.lines, path, opts)
            save_name_map(map_path, {**load_name_map(map_path), **opts.name_map})
            note = ""
            if dlg.want_checklist():
                cl = os.path.splitext(path)[0] + "_nhanvat.txt"
                with open(cl, "w", encoding="utf-8") as f:
                    f.write(character_checklist(rep))
                note = f"\nDanh sách nhân vật cần tạo: {cl}"
            for k, v in (("ymm4_format", opts.fmt), ("ymm4_encoding", opts.encoding),
                         ("ymm4_max_chars", opts.max_chars), ("ymm4_section_comments", opts.section_comments),
                         ("ymm4_split_sentences", opts.split_sentences), ("ymm4_narrator_name", opts.narrator_name),
                         ("ymm4_wrap_mode", opts.wrap_mode)):
                self.settings[k] = v
            self.settings.save()
        except Exception as e:
            log.exception("Lỗi xuất YMM4")
            QMessageBox.critical(self, "Xuất YMM4 thất bại", str(e))
            return
        self.status_label.setText(f"Đã xuất YMM4: {rep['lines']} dòng, {len(rep['characters'])} nhân vật → {path}")
        QMessageBox.information(self, "Xuất YMM4 xong",
                                f"Đã ghi {rep['lines']} dòng thoại, {len(rep['characters'])} nhân vật.\n{path}{note}\n\n"
                                "Trong YMM4: Công cụ → 台本編集/台本読み込み → chọn file → 「タイムラインに追加」.")

    def on_export_kakiniwa(self):
        if not len(self.model):
            self.status_label.setText("Chưa có dữ liệu!")
            return
        if not self._ensure_assigned():
            return
        map_path = os.path.join(app_dir(), "ymm4_characters.json")
        base = os.path.splitext(os.path.basename(self._file_path))[0] if self._file_path else "kich_ban"
        dlg = KakiniwaDialog(self, self.model.lines, self.settings, load_name_map(map_path), self._ymm4_char_map(),
                             default_title=base, default_gap=self.sp_delay.value())
        if not dlg.exec():
            return
        opts = dlg.options()
        parent_dir = QFileDialog.getExistingDirectory(self, "Chọn thư mục chứa gói Kakiniwa", self.settings["last_dir"])
        if not parent_dir:
            return
        pack_dir = os.path.join(parent_dir, f"{base}_kakiniwa")
        try:
            rep = export_kakiniwa_pack(self.model.lines, pack_dir, opts)
            save_name_map(map_path, {**load_name_map(map_path), **opts.name_map})
            for k, v in (("kakiniwa_layer_mode", opts.voice_layer_mode),
                         ("kakiniwa_split_mode", opts.split_mode),
                         ("kakiniwa_max_chars", opts.max_chars),
                         ("kakiniwa_copy_assets", opts.copy_assets),
                         ("kakiniwa_stage_headers", opts.include_stage_headers),
                         ("kakiniwa_bg_path", opts.bg_path),
                         ("kakiniwa_bgm_path", opts.bgm_path),
                         ("kakiniwa_header_se", opts.header_se_path),
                         ("ymm4_narrator_name", opts.narrator_name)):
                self.settings[k] = v
            self.settings["last_dir"] = parent_dir
            self.settings.save()
        except Exception as e:
            log.exception("Lỗi xuất gói Kakiniwa")
            QMessageBox.critical(self, "Xuất gói Kakiniwa thất bại", str(e))
            return
        self.status_label.setText(f"Đã xuất gói Kakiniwa: {rep['serifs']} thoại, {len(rep['characters'])} nhân vật → {pack_dir}")
        r = QMessageBox.question(
            self, "Xuất gói Kakiniwa xong",
            f"Đã ghi {rep['events']} sự kiện ({rep['serifs']} câu thoại, {len(rep['characters'])} nhân vật):\n{rep['path']}\n\n"
            "Trong YMM4: mở plugin 「書き庭 台本インポート」 → chọn thư mục gói này.\n\nMở thư mục gói?",
            SB.Yes | SB.No,
        )
        if r == SB.Yes:
            QDesktopServices.openUrl(QUrl.fromLocalFile(pack_dir))

    def on_export_credits(self):
        text = render_credits(self.model.lines)
        if not text:
            self.status_label.setText("Chưa có VA nào được gán để tạo credit.")
            return
        base = os.path.splitext(os.path.basename(self._file_path))[0] if self._file_path else "output"
        default = os.path.join(self.settings["last_dir"] or "", f"{base}_credit.txt")
        path, _ = QFileDialog.getSaveFileName(self, "Lưu Credit VOICEVOX", default, "Text (*.txt)")
        if not path:
            return
        try:
            cnt = export_credits(self.model.lines, path)
        except Exception as e:
            QMessageBox.critical(self, "Lỗi ghi credit", str(e))
            return
        self.status_label.setText(f"Đã ghi {cnt} dòng credit VOICEVOX → {path}")
        QMessageBox.information(self, "Credit VOICEVOX", f"Đã lưu {cnt} nhân vật vào:\n{path}\n\n{text}")

    def _do_autosave(self):
        if not self.model.dirty or not len(self.model):
            return None
        try:
            data = {"original_file": self._file_path, "table_data": [ln.to_dict() for ln in self.model.lines],
                    "line_settings": {}, "ui_state": {"app_version": APP_VERSION, "mode": self.cb_mode.currentData(), "delay": self.sp_delay.value(),
                                                     "lead": self.sp_lead.value(), "tail": self.sp_tail.value()}}
            path = self.auto_save.save_session(data)
            if path:
                self._refresh_recent_menu()
            return path
        except Exception as e:
            log.warning("Auto-save lỗi: %s", e)
            return None

    def _check_autosave_on_startup(self):
        sessions = self.auto_save.list_sessions()
        if not sessions or len(self.model):
            return
        s = sessions[0]
        r = QMessageBox.question(self, "Phục hồi session",
                                 f"Có session chưa đóng sạch từ {s['timestamp_str']}\nFile gốc: {s['original_file'] or '(không rõ)'}\n\nPhục hồi?",
                                 SB.Yes | SB.No)
        if r == SB.Yes:
            self._restore_session(s["session_id"])
        else:
            self.auto_save.clear_all()
            self._refresh_recent_menu()

    def _restore_session(self, session_id):
        from voice_model import LineData
        data = self.auto_save.load_session(session_id)
        if not data:
            return
        try:
            rows = data.get("table_data", [])
            lines = []
            for d in rows:
                if "uid" in d:
                    lines.append(LineData.from_dict(d))
                elif "c1" in d:
                    lines.append(LineData.from_dict({"text": d.get("c1", "")}))
            self.model.load(lines)
            self.model.dirty = True
            self._file_path = data.get("original_file", "") if os.path.isfile(data.get("original_file", "") or "") else ""
            self.file_label.setText(data.get("original_file") or "(phiên đã phục hồi)")
            ui = data.get("ui_state", {})
            i = self.cb_mode.findData(ui.get("mode")) if ui.get("mode") else -1
            if i >= 0:
                self.cb_mode.setCurrentIndex(i)
            self.refresh_table([])
            note = ""
            if ui.get("app_version") != APP_VERSION:
                note = f" ⚠ Session từ bản {ui.get('app_version') or 'cũ'} — kết quả gán VA là của bản đó; bấm F5 để gán lại bằng bản hiện tại."
            self.status_label.setText(f"Đã phục hồi {len(lines)} dòng từ {data.get('timestamp_str', '')}.{note}")
        except Exception as e:
            log.exception("Lỗi phục hồi")
            QMessageBox.critical(self, "Lỗi phục hồi", f"Không thể phục hồi: {e}")

    def _refresh_recent_menu(self):
        self.recent_menu.clear()
        sessions = self.auto_save.list_sessions()
        if not sessions:
            a = self.recent_menu.addAction("(Chưa có session nào)")
            a.setEnabled(False)
            return
        for s in sessions:
            label = f"{s['timestamp_str']} — {os.path.basename(s['original_file']) if s['original_file'] else '(không rõ)'}"
            self.recent_menu.addAction(label, lambda *_, sid=s["session_id"]: self._restore_session(sid))

    def _clear_all_autosave(self):
        if QMessageBox.question(self, "Xác nhận", "Xoá TẤT CẢ auto-save?", SB.Yes | SB.No) == SB.Yes:
            self.auto_save.clear_all()
            self._refresh_recent_menu()

    def show_diagnostics(self):
        text = build_report(APP_VERSION, self.model.lines, self._last_report, self.cb_mode.currentData() or "")
        path = os.path.join(app_dir(), "logs", "diagnostic.txt")
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                f.write(text + "\n")
        except OSError:
            path = "(không ghi được file)"
        box = QMessageBox(self)
        box.setWindowTitle("Chẩn đoán")
        box.setText(f"Đã ghi: {path}")
        box.setDetailedText(text)
        box.exec()

    def closeEvent(self, event):
        if self.model.dirty and len(self.model):
            r = QMessageBox.question(self, "Thoát", "Có thay đổi chưa lưu.\nLưu phiên (để phục hồi lần sau) rồi thoát?",
                                     SB.Save | SB.Discard | SB.Cancel)
            if r == SB.Cancel:
                event.ignore()
                return
            if r == SB.Save:
                self._do_autosave()
            else:
                self.auto_save.clear_all()
        else:
            self.auto_save.clear_all()
        self.stop_preview()
        disable_hang_watchdog()
        for th in list(self._threads):
            if hasattr(th, "cancel"):
                th.cancel()
        for th in list(self._threads):
            th.wait(3000)
        self.player.cleanup()
        if hasattr(self.api, "close"):
            self.api.close()
        try:
            self.settings.save()
        except OSError:
            pass
        if self.launcher is not None and self.settings["stop_engine_on_exit"]:
            self.launcher.stop()
        event.accept()


MODULE_VERSION = "2.0.2"


def main():
    settings = Settings()
    setup_logging()
    log.info("%s %s khởi động — chạy từ %s", APP_NAME, APP_VERSION, app_dir())
    launcher = None
    if settings["auto_start_engine"] and not is_alive(settings["engine_host"]):
        exe = settings["engine_path"] or find_engine_exe(app_dir())
        if exe:
            try:
                launcher = EngineLauncher(exe, settings["engine_host"], bool(settings["engine_use_gpu"]))
                launcher.start()
            except Exception:
                log.exception("Không chạy được engine")
        else:
            log.warning("Không tìm thấy run.exe của VOICEVOX Engine.")
    app = QApplication(sys.argv)
    install_excepthook(lambda t, m: QMessageBox.critical(None, t, m))
    bad = verify_versions(APP_VERSION)
    if bad:
        lines = "\n".join(f"  • {n}.py — {v or 'BẢN CŨ (không có MODULE_VERSION)'}   [{p}]" for n, v, p in bad)
        log.error("Lệch phiên bản module:\n%s", lines)
        QMessageBox.critical(None, "Thư mục lẫn file bản cũ",
                             f"App là v{APP_VERSION} nhưng các file sau KHÔNG khớp:\n\n{lines}\n\n"
                             "Hãy giải nén voice_app_v2.zip vào MỘT THƯ MỤC MỚI và chạy từ đó (đừng trộn file cũ/mới).")
        if launcher is not None:
            launcher.stop()
        sys.exit(2)
    win = VoiceTTSApp(settings, launcher)
    win.show()
    code = app.exec()
    sys.exit(code)


if __name__ == "__main__":
    main()