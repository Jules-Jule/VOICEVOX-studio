# -*- coding: utf-8 -*-
"""
voice_dialogs.py — Các hộp thoại phụ: Xuất YMM4 và Cài đặt.
"""
import os

from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QGroupBox,
                               QHBoxLayout, QHeaderView, QLabel, QLineEdit, QPushButton, QSpinBox, QTableWidget,
                               QTableWidgetItem, QVBoxLayout)

from voice_ymm4 import Ymm4Options, default_character_name, unique_voices


class Ymm4Dialog(QDialog):
    def __init__(self, parent, lines, settings, saved_map):
        super().__init__(parent)
        self.setWindowTitle("Xuất kịch bản cho YukkuriMovieMaker4 (YMM4)")
        self.resize(680, 560)
        self.lines, self.settings = lines, settings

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
        self.le_narr.setPlaceholderText("VD: 霊夢 (để trống = dùng tên nhân vật mặc định)")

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
        gv.addWidget(QLabel("Tên ở cột phải PHẢI khớp chính xác tên Character đã tạo trong YMM4."))
        self.tbl = QTableWidget()
        self.tbl.setColumnCount(3)
        self.tbl.setHorizontalHeaderLabels(["VA (VOICEVOX)", "Style", "Tên nhân vật YMM4"])
        self.tbl.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        voices = unique_voices(lines)
        self.tbl.setRowCount(len(voices))
        for r, (va, st) in enumerate(voices):
            it_va, it_st = QTableWidgetItem(va), QTableWidgetItem(st)
            fl = it_va.flags()
            editable = getattr(fl.__class__, "ItemIsEditable", None)
            if editable is not None:
                it_va.setFlags(fl & ~editable)
                it_st.setFlags(it_st.flags() & ~editable)
            key = f"{va}|{st}"
            mapped = saved_map.get(key) or saved_map.get(va) or default_character_name(va, st)
            self.tbl.setItem(r, 0, it_va); self.tbl.setItem(r, 1, it_st)
            self.tbl.setItem(r, 2, QTableWidgetItem(mapped))
        gv.addWidget(self.tbl)
        v.addWidget(grp, 1)

        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept); bb.rejected.connect(self.reject)
        v.addWidget(bb)

    def options(self):
        nmap = {}
        for r in range(self.tbl.rowCount()):
            va = self.tbl.item(r, 0).text().strip()
            st = self.tbl.item(r, 1).text().strip()
            ym = self.tbl.item(r, 2).text().strip() or default_character_name(va, st)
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