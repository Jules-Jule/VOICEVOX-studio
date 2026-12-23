# -*- coding: utf-8 -*-
"""
voice_combo_widget.py — MENU CHỌN VA TÔ MÀU THEO GIỚI TÍNH & ĐỘ TUỔI (PySide6)
"""
import colorsys
from PySide6.QtCore import Qt, QSize, QRect
from PySide6.QtGui import QBrush, QColor, QGradient, QLinearGradient, QPen
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QGridLayout, QHBoxLayout,
                               QLabel, QStyle, QStyledItemDelegate, QVBoxLayout, QWidget)
from voice_knowledge import AGE_VI, AGES, GENDER_VI

_USER = int(Qt.ItemDataRole.UserRole)
ROLE_GENDER = _USER + 1
ROLE_AGE = _USER + 2
ROLE_AGES = _USER + 3

AGE_SHORT = {"child": "Trẻ con", "teen": "Trẻ", "adult": "Trưởng thành", "old": "Già"}

_HUE = {"male": 0.60, "female": 0.97}
_SAT = {"male": 0.80, "female": 0.82}
_LIGHT = {"child": 0.88, "teen": 0.74, "adult": 0.56, "old": 0.36}


def va_rgb(gender, age):
    if gender not in _HUE or age not in _LIGHT:
        l = _LIGHT.get(age, 0.62)
        v = int(l * 255)
        return v, v, v
    r, g, b = colorsys.hls_to_rgb(_HUE[gender], _LIGHT[age], _SAT[gender])
    return int(r * 255), int(g * 255), int(b * 255)


def text_rgb(bg):
    r, g, b = bg
    return (20, 20, 20) if (0.299 * r + 0.587 * g + 0.114 * b) > 150 else (255, 255, 255)


def qcolors(gender, age):
    bg = va_rgb(gender, age)
    return QColor(*bg), QColor(*text_rgb(bg))


def avg_text_color_for_ages(gender, ages):
    if not ages:
        return QColor(20, 20, 20)
    total_brightness = 0
    for age in ages:
        bg = va_rgb(gender, age)
        total_brightness += 0.299 * bg[0] + 0.587 * bg[1] + 0.114 * bg[2]
    avg_brightness = total_brightness / len(ages)
    return QColor(20, 20, 20) if avg_brightness > 150 else QColor(255, 255, 255)


class VAItemDelegate(QStyledItemDelegate):
    def paint(self, painter, option, index):
        g = index.data(ROLE_GENDER)
        a = index.data(ROLE_AGE)
        ages = index.data(ROLE_AGES)

        if g is None and a is None:
            return super().paint(painter, option, index)

        hot = bool(option.state & (QStyle.StateFlag.State_Selected | QStyle.StateFlag.State_MouseOver))
        painter.save()

        if ages and len(ages) > 1:
            rect = option.rect
            gradient = QLinearGradient(rect.left(), rect.top(), rect.right(), rect.top())
            for i, age_i in enumerate(ages):
                bg_i, _ = qcolors(g, age_i)
                if hot:
                    bg_i = bg_i.lighter(118)
                gradient.setColorAt(i / (len(ages) - 1), bg_i)
            painter.fillRect(rect, gradient)
        else:
            bg, _ = qcolors(g, a)
            painter.fillRect(option.rect, bg.lighter(118) if hot else bg)

        if hot:
            if ages and len(ages) > 1:
                fg = avg_text_color_for_ages(g, ages)
            else:
                _, fg = qcolors(g, a)
            painter.setPen(QPen(fg, 2))
            painter.drawRect(option.rect.adjusted(1, 1, -2, -2))

        if ages and len(ages) > 1:
            fg = avg_text_color_for_ages(g, ages)
            age_txt = AGE_SHORT.get(ages[0], "")
        else:
            _, fg = qcolors(g, a)
            age_txt = AGE_SHORT.get(a, "")

        painter.setPen(fg)
        r = option.rect
        w_age = painter.fontMetrics().horizontalAdvance(age_txt) + 14
        text = painter.fontMetrics().elidedText(
            str(index.data(Qt.ItemDataRole.DisplayRole) or ""),
            Qt.TextElideMode.ElideRight, max(20, r.width() - w_age - 14)
        )
        painter.drawText(r.adjusted(8, 0, -w_age, 0),
                         Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, text)
        painter.drawText(r.adjusted(0, 0, -8, 0),
                         Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, age_txt)
        painter.restore()

    def sizeHint(self, option, index):
        s = super().sizeHint(option, index)
        return QSize(s.width() + 70, max(s.height(), 26))


def paint_combo_face(combo):
    g = combo.currentData(ROLE_GENDER)
    a = combo.currentData(ROLE_AGE)
    ages = combo.currentData(ROLE_AGES)

    if g is None and a is None:
        combo.setStyleSheet("")
        return

    if ages and len(ages) > 1:
        colors = []
        for age_i in ages:
            bg, _ = qcolors(g, age_i)
            colors.append(bg.name())
        gradient_css = f"qlineargradient(x1:0, y1:0, x2:1, y2:0, {', '.join(f'stop:{i/(len(colors)-1)} {c}' for i, c in enumerate(colors))})"
        fg = avg_text_color_for_ages(g, ages)
        combo.setStyleSheet(f"QComboBox {{ background: {gradient_css}; color: {fg.name()}; "
                            f"border: 1px solid {QColor(*va_rgb(g, ages[0])).darker(140).name()}; padding: 2px 6px; }}")
    else:
        bg, fg = qcolors(g, a)
        combo.setStyleSheet(f"QComboBox {{ background-color: {bg.name()}; color: {fg.name()}; "
                            f"border: 1px solid {bg.darker(140).name()}; padding: 2px 6px; }}")


def _install_face_painter(combo):
    if not combo.property("_va_face"):
        combo.currentIndexChanged.connect(lambda _i, c=combo: paint_combo_face(c))
        combo.setProperty("_va_face", True)


def fill_va_combo(combo, speakers, resolver, select_name=None):
    combo.blockSignals(True)
    combo.clear()
    sel = 0
    for i, sp in enumerate(speakers):
        gender, age, ages = resolver.gender_age(sp)
        combo.addItem(resolver.va_display(sp), sp)
        combo.setItemData(i, gender, ROLE_GENDER)
        combo.setItemData(i, age, ROLE_AGE)
        combo.setItemData(i, ages, ROLE_AGES)
        combo.setItemData(i, f"{GENDER_VI.get(gender, '')} • {AGE_VI.get(age, '')}",
                          Qt.ItemDataRole.ToolTipRole)
        if select_name and sp["name"] == select_name:
            sel = i
    combo.setItemDelegate(VAItemDelegate(combo))
    if combo.count():
        combo.setCurrentIndex(sel)
    combo.blockSignals(False)
    _install_face_painter(combo)
    paint_combo_face(combo)
    return combo.count() > 0


def fill_style_combo(combo, speaker, resolver, select_style_id=None):
    combo.blockSignals(True)
    combo.clear()
    sel = 0
    for i, (label, sid) in enumerate(resolver.style_choices(speaker)):
        st = next(s for s in speaker["styles"] if s["id"] == sid)
        gender, age, ages = resolver.gender_age(speaker, st)
        combo.addItem(label, sid)
        combo.setItemData(i, gender, ROLE_GENDER)
        combo.setItemData(i, age, ROLE_AGE)
        combo.setItemData(i, ages, ROLE_AGES)
        if select_style_id is not None and sid == select_style_id:
            sel = i
    combo.setItemDelegate(VAItemDelegate(combo))
    if combo.count():
        combo.setCurrentIndex(sel)
    combo.blockSignals(False)
    _install_face_painter(combo)
    paint_combo_face(combo)


def tint_item(item, gender, age, ages=None):
    bg, fg = qcolors(gender, age)

    if ages and len(ages) > 1:
        gradient = QLinearGradient(0, 0, 1, 0)
        gradient.setCoordinateMode(QGradient.CoordinateMode.ObjectBoundingMode)
        for i, a in enumerate(ages):
            bg_i, _ = qcolors(gender, a)
            gradient.setColorAt(i / (len(ages) - 1), bg_i)
        item.setBackground(QBrush(gradient))
        item.setForeground(avg_text_color_for_ages(gender, ages))
    else:
        item.setBackground(bg)
        item.setForeground(fg)

    item.setData(ROLE_GENDER, gender)
    item.setData(ROLE_AGE, age)
    if ages:
        item.setData(ROLE_AGES, ages)


class VAPickerDialog(QDialog):
    """Hộp chọn VA + Style có màu — thay cho chuỗi 2 lần QInputDialog.getItem."""

    def __init__(self, parent, resolver, speakers, title="Chọn giọng đọc", ask_va=True,
                 fixed_speaker=None, current_va=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(420)
        self.resolver = resolver
        self.fixed = fixed_speaker
        lay = QVBoxLayout(self)
        self.cb_va = None
        if ask_va:
            self.cb_va = QComboBox()
            fill_va_combo(self.cb_va, speakers, resolver)
            if current_va:
                i = self.cb_va.findText(current_va)
                if i >= 0:
                    self.cb_va.setCurrentIndex(i)
            self.cb_va.currentIndexChanged.connect(self._reload_style)
            lay.addWidget(QLabel("Giọng đọc (VA):"))
            lay.addWidget(self.cb_va)
        self.cb_style = QComboBox()
        lay.addWidget(QLabel("Phong cách (Style):"))
        lay.addWidget(self.cb_style)
        lay.addWidget(ColorLegend())
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self._reload_style()

    def _speaker(self):
        return self.fixed or (self.cb_va.currentData() if self.cb_va is not None else None)

    def _reload_style(self, *_):
        sp = self._speaker()
        if sp:
            fill_style_combo(self.cb_style, sp, self.resolver)

    def result_pair(self):
        sp = self._speaker()
        return (self.resolver.va_display(sp) if sp else ""), self.cb_style.currentText(), self.cb_style.currentData()

    @staticmethod
    def pick(parent, resolver, speakers, title="Chọn giọng đọc", ask_va=True, fixed_speaker=None,
             current_va=None):
        dlg = VAPickerDialog(parent, resolver, speakers, title, ask_va, fixed_speaker, current_va)
        return dlg.result_pair() if dlg.exec() == QDialog.DialogCode.Accepted else None


class ColorLegend(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(3)
        for c, age in enumerate(AGES):
            h = QLabel(AGE_SHORT[age])
            h.setAlignment(Qt.AlignmentFlag.AlignCenter)
            grid.addWidget(h, 0, c + 1)
        for r, gender in enumerate(("male", "female")):
            grid.addWidget(QLabel(GENDER_VI[gender]), r + 1, 0)
            for c, age in enumerate(AGES):
                bg, fg = qcolors(gender, age)
                cell = QLabel("●")
                cell.setAlignment(Qt.AlignmentFlag.AlignCenter)
                cell.setStyleSheet(f"background:{bg.name()}; color:{fg.name()}; border-radius:3px; padding:2px;")
                grid.addWidget(cell, r + 1, c + 1)