# -*- coding: utf-8 -*-
"""
voice_dialogs.py — Các hộp thoại phụ: Xuất YMM4, Xuất gói Kakiniwa và Cài đặt.
"""
import os

from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog,
                               QFormLayout, QGroupBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QPushButton,
                               QSpinBox, QTableWidget, QTableWidgetItem, QVBoxLayout)

from voice_kakiniwa import KakiniwaOptions
from voice_knowledge import norm
from voice_ymm4 import (YMM4_CHAR_MAP, Ymm4Options, load_ymm4_characters_json, map_key, resolve_ymm4_base_name,
                        resolve_ymm4_name, unique_voices)


def _populate_char_table(tbl, voices, saved_map, char_map, with_style_suffix=True):
    tbl.setRowCount(len(voices))
    for r, (va, st) in enumerate(voices):
        it_va, it_st = QTableWidgetItem(va), QTableWidgetItem(st)
        fl = it_va.flags()
        editable = getattr(fl.__class__, "ItemIsEditable", None)
        if editable is not None:
            it_va.setFlags(fl & ~editable)
            it_st.setFlags(it_st.flags() & ~editable)
        if with_style_suffix:
            mapped = resolve_ymm4_name(va, st, saved_map, char_map)
        else:
            key = map_key(va, st)
            mapped = (saved_map or {}).get(key) or (saved_map or {}).get(va) or resolve_ymm4_base_name(va, char_map)
        tbl.setItem(r, 0, it_va); tbl.setItem(r, 1, it_st)
        tbl.setItem(r, 2, QTableWidgetItem(mapped))


class Ymm4Dialog(QDialog):
    def __init__(self, parent, lines, settings, saved_map, char_map=None):
        super().__init__(parent)
        self.setWindowTitle("Xuất kịch bản cho YukkuriMovieMaker4 (YMM4)")
        self.resize(700, 580)
        self.lines, self.settings = lines, settings
        self.saved_map = saved_map or {}
        self.char_map = char_map if char_map is not None else YMM4_CHAR_MAP
        self.voices = unique_voices(lines)

        v = QVBoxLayout(self)
        form = QFormLayout()
        self.cb_fmt = QComboBox()
        self.cb_fmt.addItem("CSV chuẩn YMM4 — khuyên dùng (tách câu, không tiêu đề)", "csv")
        self.cb_fmt.addItem("TXT dạng 名前「lời thoại」", "txt")
        self.cb_fmt.addItem("TSV (phân cách Tab)", "tsv")
        i = self.cb_fmt.findData(settings["ymm4_format"])
        if i >= 0:
            self.cb_fmt.setCurrentIndex(i)

        self.cb_enc = QComboBox()
        self.cb_enc.addItem("UTF-8 có BOM (khớp Excel / mặc định YMM4)", "utf-8-sig")
        self.cb_enc.addItem("UTF-8 không BOM (dùng nếu YMM4 báo sai tên nhân vật dòng đầu)", "utf-8")
        i = self.cb_enc.findData(settings["ymm4_encoding"])
        if i >= 0:
            self.cb_enc.setCurrentIndex(i)

        self.chk_split = QCheckBox("Tách/bẻ dòng ngắn cho phụ đề YMM4")
        self.chk_split.setChecked(bool(settings["ymm4_split_sentences"]))

        self.cb_wrap = QComboBox()
        self.cb_wrap.addItem("Mỗi câu 1 dòng (bẻ thêm nếu câu > độ dài tối đa)", "sentence")
        self.cb_wrap.addItem("Gộp & bẻ thông minh 4 mức (tối ưu ≤ 40 ký tự + Kinsoku)", "pack40")
        i = self.cb_wrap.findData(settings["ymm4_wrap_mode"])
        if i >= 0:
            self.cb_wrap.setCurrentIndex(i)

        self.sp_chars = QSpinBox()
        self.sp_chars.setRange(0, 300); self.sp_chars.setValue(int(settings["ymm4_max_chars"]))
        self.sp_chars.setToolTip("0 = chỉ tách theo dấu kết câu (。！？); 40 = chuẩn phụ đề ngắn tiếng Nhật.")
        btn_40 = QPushButton("Đặt 40 ký tự")
        btn_40.clicked.connect(lambda: self.sp_chars.setValue(40))
        row_chars = QHBoxLayout()
        row_chars.addWidget(self.sp_chars, 1); row_chars.addWidget(btn_40)

        self.chk_comments = QCheckBox("Thêm dòng chú thích # 口コミ… (YMM4 bỏ qua, dùng để đọc lại)")
        self.chk_comments.setChecked(bool(settings["ymm4_section_comments"]))
        self.chk_checklist = QCheckBox("Xuất kèm file *_nhanvat.txt liệt kê nhân vật cần tạo trong YMM4")
        self.chk_checklist.setChecked(True)
        self.le_narr = QLineEdit(str(settings["ymm4_narrator_name"] or ""))
        self.le_narr.setPlaceholderText("VD: 四国めたん - Shikoku Metan (để trống = dùng tên ở bảng dưới)")

        form.addRow("Định dạng:", self.cb_fmt)
        form.addRow("Mã hoá chữ:", self.cb_enc)
        form.addRow("", self.chk_split)
        form.addRow("Kiểu tách/bẻ dòng:", self.cb_wrap)
        form.addRow("Độ dài tối đa mỗi dòng:", row_chars)
        form.addRow("Tên YMM4 cho Narrator:", self.le_narr)
        form.addRow("", self.chk_comments)
        form.addRow("", self.chk_checklist)
        v.addLayout(form)

        grp = QGroupBox("Ánh xạ (VA, Style) → Tên nhân vật trong YMM4 (File → Character Edit)")
        gv = QVBoxLayout(grp)
        top_g = QHBoxLayout()
        top_g.addWidget(QLabel("Tên ở cột phải PHẢI khớp chính xác tên Character đã tạo trong YMM4."), 1)
        btn_sync = QPushButton("Nạp lại từ ymm4-characters.json…")
        btn_sync.clicked.connect(self._sync_from_json)
        top_g.addWidget(btn_sync)
        gv.addLayout(top_g)

        self.tbl = QTableWidget()
        self.tbl.setColumnCount(3)
        self.tbl.setHorizontalHeaderLabels(["VA (VOICEVOX)", "Style", "Tên nhân vật YMM4"])
        self.tbl.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        _populate_char_table(self.tbl, self.voices, self.saved_map, self.char_map, with_style_suffix=True)
        gv.addWidget(self.tbl)
        v.addWidget(grp, 1)

        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept); bb.rejected.connect(self.reject)
        v.addWidget(bb)

    def _sync_from_json(self):
        p, _ = QFileDialog.getOpenFileName(self, "Chọn ymm4-characters.json", "", "JSON (*.json)")
        if not p:
            return
        self.char_map = load_ymm4_characters_json(p)
        _populate_char_table(self.tbl, self.voices, {}, self.char_map, with_style_suffix=True)

    def options(self):
        nmap = {}
        for r in range(self.tbl.rowCount()):
            va = self.tbl.item(r, 0).text().strip()
            st = self.tbl.item(r, 1).text().strip()
            ym = self.tbl.item(r, 2).text().strip() or resolve_ymm4_name(va, st, {}, self.char_map)
            nmap[f"{va}|{st}"] = ym
        return Ymm4Options(
            fmt=self.cb_fmt.currentData(),
            encoding=self.cb_enc.currentData(),
            split_sentences=self.chk_split.isChecked(),
            max_chars=self.sp_chars.value(),
            section_comments=self.chk_comments.isChecked(),
            name_map=nmap,
            narrator_name=self.le_narr.text().strip(),
            wrap_mode=self.cb_wrap.currentData() or "sentence",
        )

    def want_checklist(self):
        return self.chk_checklist.isChecked()


class KakiniwaDialog(QDialog):
    """Hộp thoại cấu hình xuất YMM4受け渡しパック (timeline.json v1) cho plugin KakiniwaYmm4Import."""

    def __init__(self, parent, lines, settings, saved_map, char_map=None, default_title="Kịch bản", default_gap=0.3):
        super().__init__(parent)
        self.setWindowTitle("Xuất gói Kakiniwa (YMM4受け渡しパック — timeline.json v1)")
        self.resize(740, 660)
        self.lines, self.settings = lines, settings
        self.saved_map = saved_map or {}
        self.char_map = char_map if char_map is not None else YMM4_CHAR_MAP
        self.voices = unique_voices(lines)

        v = QVBoxLayout(self)
        form = QFormLayout()

        self.le_title = QLineEdit(default_title)
        self.le_ep = QLineEdit("Tập 1")

        self.cb_layer = QComboBox()
        self.cb_layer.addItem("Mỗi nhân vật 1 layer riêng (perCharacter)", "perCharacter")
        self.cb_layer.addItem("Gộp tất cả lời thoại chung 1 layer (single)", "single")
        i = self.cb_layer.findData(settings["kakiniwa_layer_mode"])
        if i >= 0:
            self.cb_layer.setCurrentIndex(i)

        self.cb_split = QComboBox()
        self.cb_split.addItem("Gộp & bẻ 4 mức thành từng dòng thoại ≤ N ký tự (pack40 — khuyên dùng)", "pack40")
        self.cb_split.addItem("Giữ 1 giọng nói/dòng, bẻ xuống dòng \\n trong phụ đề (two_line + reading)", "two_line")
        self.cb_split.addItem("Mỗi câu 1 dòng thoại (sentence)", "sentence")
        self.cb_split.addItem("Giữ nguyên từng dòng bảng hiện tại (none)", "none")
        i = self.cb_split.findData(settings["kakiniwa_split_mode"])
        if i >= 0:
            self.cb_split.setCurrentIndex(i)

        self.sp_chars = QSpinBox()
        self.sp_chars.setRange(0, 300); self.sp_chars.setValue(int(settings["kakiniwa_max_chars"]))
        self.sp_gap = QDoubleSpinBox()
        self.sp_gap.setRange(0.0, 10.0); self.sp_gap.setSingleStep(0.05); self.sp_gap.setDecimals(2)
        self.sp_gap.setValue(float(default_gap))

        self.chk_stage = QCheckBox("Chèn ghi chú phân cảnh (type: stage) tại mỗi dòng tiêu đề 口コミ")
        self.chk_stage.setChecked(bool(settings["kakiniwa_stage_headers"]))
        self.chk_copy = QCheckBox("Copy ảnh/BGM/SE vào thư mục assets/ trong gói pack (di chuyển sang máy khác vẫn chạy)")
        self.chk_copy.setChecked(bool(settings["kakiniwa_copy_assets"]))

        self.le_bg = QLineEdit(str(settings["kakiniwa_bg_path"] or ""))
        self.le_bgm = QLineEdit(str(settings["kakiniwa_bgm_path"] or ""))
        self.le_se = QLineEdit(str(settings["kakiniwa_header_se"] or ""))
        self.le_narr = QLineEdit(str(settings["ymm4_narrator_name"] or ""))
        self.le_narr.setPlaceholderText("Để trống = dùng tên nhân vật ở bảng dưới")

        form.addRow("Tên dự án (title):", self.le_title)
        form.addRow("Tên tập (episode):", self.le_ep)
        form.addRow("Cách xếp layer thoại:", self.cb_layer)
        form.addRow("Ngắt dòng phụ đề:", self.cb_split)
        form.addRow("Độ dài tối đa (ký tự):", self.sp_chars)
        form.addRow("Khoảng lặng mặc định (serifGap s):", self.sp_gap)
        form.addRow("Tên YMM4 cho Narrator:", self.le_narr)
        form.addRow("Ảnh nền (bg — tuỳ chọn):", self._file_row(self.le_bg, "Ảnh (*.png *.jpg *.jpeg *.webp *.bmp *.gif *.svg)"))
        form.addRow("Nhạc nền (bgm — tuỳ chọn):", self._file_row(self.le_bgm, "Âm thanh (*.wav *.mp3 *.ogg *.flac *.m4a *.aac *.opus)"))
        form.addRow("SE khi chuyển mục 口コミ (tuỳ chọn):", self._file_row(self.le_se, "Âm thanh (*.wav *.mp3 *.ogg *.flac *.m4a *.aac *.opus)"))
        form.addRow("", self.chk_stage)
        form.addRow("", self.chk_copy)
        v.addLayout(form)

        grp = QGroupBox("Ánh xạ (VA, Style) → ymm4Name (khớp 100% Character Edit trong YMM4)")
        gv = QVBoxLayout(grp)
        top_g = QHBoxLayout()
        top_g.addWidget(QLabel("Mặc định lấy từ ymm4-characters.json (khớp VOICEVOX / <VA>)."), 1)
        btn_sync = QPushButton("Nạp từ ymm4-characters.json…")
        btn_sync.clicked.connect(self._sync_from_json)
        top_g.addWidget(btn_sync)
        gv.addLayout(top_g)

        self.tbl = QTableWidget()
        self.tbl.setColumnCount(3)
        self.tbl.setHorizontalHeaderLabels(["VA (VOICEVOX)", "Style (preset)", "ymm4Name (Character Edit)"])
        self.tbl.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        _populate_char_table(self.tbl, self.voices, self.saved_map, self.char_map, with_style_suffix=False)
        gv.addWidget(self.tbl)
        v.addWidget(grp, 1)

        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept); bb.rejected.connect(self.reject)
        v.addWidget(bb)

    def _file_row(self, line_edit, flt):
        row = QHBoxLayout()
        btn_b = QPushButton("Chọn…")
        btn_c = QPushButton("Xoá")
        btn_b.clicked.connect(lambda: self._pick_asset(line_edit, flt))
        btn_c.clicked.connect(lambda: line_edit.setText(""))
        row.addWidget(line_edit, 1); row.addWidget(btn_b); row.addWidget(btn_c)
        return row

    def _pick_asset(self, line_edit, flt):
        p, _ = QFileDialog.getOpenFileName(self, "Chọn tài nguyên", os.path.dirname(line_edit.text()) or "", f"{flt};;Tất cả (*)")
        if p:
            line_edit.setText(p)

    def _sync_from_json(self):
        p, _ = QFileDialog.getOpenFileName(self, "Chọn ymm4-characters.json", "", "JSON (*.json)")
        if not p:
            return
        self.char_map = load_ymm4_characters_json(p)
        _populate_char_table(self.tbl, self.voices, {}, self.char_map, with_style_suffix=False)

    def options(self):
        nmap = {}
        for r in range(self.tbl.rowCount()):
            va = self.tbl.item(r, 0).text().strip()
            st = self.tbl.item(r, 1).text().strip()
            ym = self.tbl.item(r, 2).text().strip() or resolve_ymm4_base_name(va, self.char_map)
            nmap[map_key(va, st)] = ym
            if norm(ym) != norm(va):
                nmap[va] = ym
        return KakiniwaOptions(
            title=self.le_title.text().strip() or "Kịch bản",
            episode=self.le_ep.text().strip() or "Tập 1",
            voice_layer_mode=self.cb_layer.currentData() or "perCharacter",
            serif_gap=self.sp_gap.value(),
            split_mode=self.cb_split.currentData() or "pack40",
            max_chars=self.sp_chars.value(),
            include_stage_headers=self.chk_stage.isChecked(),
            bg_path=self.le_bg.text().strip(),
            bgm_path=self.le_bgm.text().strip(),
            header_se_path=self.le_se.text().strip(),
            copy_assets=self.chk_copy.isChecked(),
            narrator_name=self.le_narr.text().strip(),
            name_map=nmap,
            char_map=self.char_map,
        )


class SettingsDialog(QDialog):
    def __init__(self, parent, settings):
        super().__init__(parent)
        self.setWindowTitle("Cài đặt")
        self.resize(560, 320)
        self.settings = settings
        v = QVBoxLayout(self)
        form = QFormLayout()

        self.le_host = QLineEdit(settings["engine_host"])
        self.le_exe = QLineEdit(settings["engine_path"])
        btn_br = QPushButton("Chọn…")
        btn_br.clicked.connect(self._browse)
        row_exe = QHBoxLayout()
        row_exe.addWidget(self.le_exe, 1); row_exe.addWidget(btn_br)

        self.chk_auto = QCheckBox("Tự khởi động VOICEVOX Engine khi mở app")
        self.chk_auto.setChecked(bool(settings["auto_start_engine"]))
        self.chk_gpu = QCheckBox("Chạy engine với GPU (--use_gpu, tự chuyển CPU nếu lỗi)")
        self.chk_gpu.setChecked(bool(settings["engine_use_gpu"]))
        self.chk_stop = QCheckBox("Tự tắt engine khi thoát app (chỉ tắt engine do app mở)")
        self.chk_stop.setChecked(bool(settings["stop_engine_on_exit"]))
        self.sp_timeout = QSpinBox()
        self.sp_timeout.setRange(15, 600); self.sp_timeout.setValue(int(settings["engine_timeout_s"]))

        self.cb_unk = QComboBox()
        self.cb_unk.addItem("Để trống + tô vàng (khuyên dùng — tránh gán nhầm)", "blank")
        self.cb_unk.addItem("Tạm gán giọng Nam", "male")
        self.cb_unk.addItem("Tạm gán giọng Nữ", "female")
        i = self.cb_unk.findData(settings["ichikumi_unknown_gender"])
        if i >= 0:
            self.cb_unk.setCurrentIndex(i)

        form.addRow("Địa chỉ engine:", self.le_host)
        form.addRow("Đường dẫn run.exe (để trống = tự tìm):", row_exe)
        form.addRow("", self.chk_auto); form.addRow("", self.chk_gpu); form.addRow("", self.chk_stop)
        form.addRow("Thời gian chờ khởi động (giây):", self.sp_timeout)
        form.addRow("Ichikumi khi thiếu giới tính (vd 男女):", self.cb_unk)
        v.addLayout(form)

        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept); bb.rejected.connect(self.reject)
        v.addWidget(bb)

    def _browse(self):
        p, _ = QFileDialog.getOpenFileName(self, "Chọn run.exe của VOICEVOX Engine",
                                           os.path.dirname(self.le_exe.text()) or "", "Executable (*.exe);;Tất cả (*)")
        if p:
            self.le_exe.setText(p)

    def apply(self):
        s = self.settings
        s["engine_host"] = self.le_host.text().strip() or "http://127.0.0.1:50021"
        s["engine_path"] = self.le_exe.text().strip()
        s["auto_start_engine"] = self.chk_auto.isChecked()
        s["engine_use_gpu"] = self.chk_gpu.isChecked()
        s["stop_engine_on_exit"] = self.chk_stop.isChecked()
        s["engine_timeout_s"] = self.sp_timeout.value()
        s["ichikumi_unknown_gender"] = self.cb_unk.currentData()
        s.save()


MODULE_VERSION = "2.0.2"