# -*- coding: utf-8 -*-
"""
voice_dialogs.py — Hộp thoại: Xuất kịch bản YMM4 + Cài đặt.
"""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout,
                               QLabel, QLineEdit, QPushButton, QSpinBox, QTableWidget, QTableWidgetItem, QVBoxLayout)

from voice_script_modes import MODE_LABELS
from voice_ymm4 import Ymm4Options, build_name_map, default_character_name, map_key


class Ymm4Dialog(QDialog):
    """Chọn định dạng + ánh xạ (VA, style) → tên nhân vật YMM4 (phải khớp 100% với Character Edit)."""

    def __init__(self, parent, lines, settings, saved_map, write_checklist=True):
        super().__init__(parent)
        self.setWindowTitle("Xuất kịch bản cho YMM4")
        self.setMinimumWidth(640)
        self._lines = lines
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.cb_fmt = QComboBox(); self.cb_fmt.addItems(["CSV (khuyến nghị)", "TXT  (名前「セリフ」)", "TSV"])
        self.cb_fmt.setCurrentIndex({"csv": 0, "txt": 1, "tsv": 2}.get(settings["ymm4_format"], 0))
        self.cb_enc = QComboBox(); self.cb_enc.addItems(["UTF-8 có BOM (giống Excel 'CSV UTF-8')", "UTF-8 không BOM"])
        self.cb_enc.setCurrentIndex(0 if settings["ymm4_encoding"] == "utf-8-sig" else 1)
        self.chk_split = QCheckBox("Tách mỗi câu (。！？) thành 1 dòng — phụ đề ngắn, dễ đọc"); self.chk_split.setChecked(True)
        self.sp_max = QSpinBox(); self.sp_max.setRange(0, 200); self.sp_max.setValue(int(settings["ymm4_max_chars"]))
        self.sp_max.setSpecialValueText("không giới hạn"); self.sp_max.setSuffix(" ký tự/dòng")
        self.chk_comment = QCheckBox("Chèn chú thích  # 口コミx…  trước mỗi nhóm (YMM4 bỏ qua dòng #)")
        self.chk_comment.setChecked(bool(settings["ymm4_section_comments"]))
        self.chk_list = QCheckBox("Ghi kèm file danh sách nhân vật cần tạo trong YMM4"); self.chk_list.setChecked(write_checklist)
        self.le_narr = QLineEdit(); self.le_narr.setPlaceholderText("để trống = dùng tên VA của Narrator")
        form.addRow("Định dạng:", self.cb_fmt); form.addRow("Mã hoá:", self.cb_enc)
        form.addRow("", self.chk_split); form.addRow("Giới hạn:", self.sp_max)
        form.addRow("", self.chk_comment); form.addRow("Tên nhân vật Narrator:", self.le_narr)
        lay.addLayout(form)
        lay.addWidget(QLabel("<b>Tên nhân vật trong YMM4</b> (cột phải sửa được; phải trùng tên trong Character Edit):"))
        probe = Ymm4Options(name_map=saved_map)
        self._names = build_name_map(lines, probe)
        self.tbl = QTableWidget(len(self._names), 2)
        self.tbl.setHorizontalHeaderLabels(["VOICEVOX (VA | style)", "Tên nhân vật YMM4"])
        self.tbl.horizontalHeader().setStretchLastSection(True)
        for r, (k, name) in enumerate(self._names.items()):
            it = QTableWidgetItem(k.replace("|", "  |  ")); it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.tbl.setItem(r, 0, it); self.tbl.setItem(r, 1, QTableWidgetItem(name))
        lay.addWidget(self.tbl)
        lay.addWidget(QLabel("Lưu ý: định dạng YMM4 chỉ có tên nhân vật + lời thoại — cao độ/âm lượng riêng từng dòng "
                             "không được mang sang."))
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept); bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def options(self):
        fmt = ["csv", "txt", "tsv"][max(0, self.cb_fmt.currentIndex())]
        name_map = {}
        for r, k in enumerate(self._names):
            it = self.tbl.item(r, 1)
            name_map[k] = (it.text().strip() if it else "") or default_character_name(*k.split("|", 1))
        return Ymm4Options(fmt=fmt, encoding="utf-8-sig" if self.cb_enc.currentIndex() == 0 else "utf-8",
                           split_sentences=self.chk_split.isChecked(), max_chars=self.sp_max.value(),
                           section_comments=self.chk_comment.isChecked(), narrator_name=self.le_narr.text().strip(),
                           name_map=name_map)

    def want_checklist(self):
        return self.chk_list.isChecked()


class SettingsDialog(QDialog):
    def __init__(self, parent, settings):
        super().__init__(parent)
        self.setWindowTitle("Cài đặt")
        self.setMinimumWidth(560)
        self.s = settings
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.chk_auto = QCheckBox("Tự chạy VOICEVOX Engine khi mở app"); self.chk_auto.setChecked(settings["auto_start_engine"])
        self.chk_stop = QCheckBox("Tắt engine khi thoát (chỉ tắt engine do app bật)"); self.chk_stop.setChecked(settings["stop_engine_on_exit"])
        self.chk_gpu = QCheckBox("Dùng GPU (--use_gpu) với bản windows-nvidia"); self.chk_gpu.setChecked(settings["engine_use_gpu"])
        self.le_path = QLineEdit(settings["engine_path"]); self.le_path.setPlaceholderText(r"để trống = %app%\VOICEVOX_ENGINE\windows-nvidia\run.exe")
        btn = QPushButton("Chọn run.exe…"); btn.clicked.connect(self._browse)
        row = QHBoxLayout(); row.addWidget(self.le_path); row.addWidget(btn)
        self.cb_mode = QComboBox()
        for k, label in MODE_LABELS.items():
            self.cb_mode.addItem(label, k)
        self.cb_mode.setCurrentIndex(max(0, self.cb_mode.findText(MODE_LABELS.get(settings["mode"], ""))))
        self.cb_unknown = QComboBox()
        for k, label in (("blank", "Để trống + tô vàng (khuyến nghị)"), ("male", "Dùng giọng NAM"), ("female", "Dùng giọng NỮ")):
            self.cb_unknown.addItem(label, k)
        self.cb_unknown.setCurrentIndex(max(0, self.cb_unknown.findData(settings["ichikumi_unknown_gender"])))
        form.addRow("", self.chk_auto); form.addRow("", self.chk_stop); form.addRow("", self.chk_gpu)
        form.addRow("Đường dẫn run.exe:", row); form.addRow("Chế độ gán VA mặc định:", self.cb_mode)
        form.addRow("Ichikumi — giới tính 男女/夫婦/thiếu:", self.cb_unknown)
        lay.addLayout(form)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept); bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def _browse(self):
        p, _ = QFileDialog.getOpenFileName(self, "Chọn run.exe của VOICEVOX Engine", "", "run.exe (run.exe);;Tất cả (*)")
        if p:
            self.le_path.setText(p)

    def apply(self):
        self.s["auto_start_engine"] = self.chk_auto.isChecked()
        self.s["stop_engine_on_exit"] = self.chk_stop.isChecked()
        self.s["engine_use_gpu"] = self.chk_gpu.isChecked()
        self.s["engine_path"] = self.le_path.text().strip()
        self.s["mode"] = self.cb_mode.currentData() or "auto"
        self.s["ichikumi_unknown_gender"] = self.cb_unknown.currentData() or "blank"
        self.s.save()

MODULE_VERSION = "2.0.2"
