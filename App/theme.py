"""Shared Ilaria dark-lavender theme helpers and custom widgets."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QEasingCurve, QEvent, QObject, QRectF, Qt, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractScrollArea,
    QAbstractSlider,
    QAbstractSpinBox,
    QApplication,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QScrollBar,
    QSizePolicy,
    QSlider,
    QStyle,
    QStyleOptionSlider,
    QVBoxLayout,
    QWidget,
)

APP_ROOT = Path(__file__).resolve().parent
ASSETS_DIR = APP_ROOT / "assets"


def load_stylesheet() -> str:
    qss_path = ASSETS_DIR / "style.qss"
    text = qss_path.read_text(encoding="utf-8")
    chevron = (ASSETS_DIR / "chevron.png").as_posix()
    return text.replace("__CHEVRON__", chevron)


def make_label(text: str, object_name: str = "", word_wrap: bool = False) -> QLabel:
    lbl = QLabel(text)
    if object_name:
        lbl.setObjectName(object_name)
    lbl.setTextFormat(Qt.TextFormat.PlainText)
    lbl.setWordWrap(word_wrap)
    return lbl


def make_badge(text: str, tone: str = "badge") -> QLabel:
    """tone: 'badge' | 'badgeOk' | 'badgeWarn' | 'badgeErr'"""
    lbl = make_label(text, tone)
    lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
    lbl.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
    return lbl


def set_badge(lbl: QLabel, text: str, tone: str = "badge") -> None:
    lbl.setText(text)
    lbl.setObjectName(tone)
    lbl.style().unpolish(lbl)
    lbl.style().polish(lbl)


def make_card(heading: str = "", compact: bool = False, object_name: str = "card") -> tuple[QFrame, QVBoxLayout]:
    frame = QFrame()
    frame.setObjectName(object_name)
    layout = QVBoxLayout(frame)
    v_margin = 10 if compact else 15
    layout.setContentsMargins(16, v_margin, 16, v_margin)
    layout.setSpacing(6 if compact else 10)
    if heading:
        layout.addWidget(make_label(heading, "section" if object_name == "card" else "subsection"))
    return frame, layout


def make_subcard(heading: str = "") -> tuple[QFrame, QVBoxLayout]:
    frame = QFrame()
    frame.setObjectName("subcard")
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(14, 11, 14, 11)
    layout.setSpacing(8)
    if heading:
        layout.addWidget(make_label(heading, "subsection"))
    return frame, layout


def make_divider() -> QFrame:
    line = QFrame()
    line.setObjectName("divider")
    line.setFrameShape(QFrame.Shape.HLine)
    return line


def make_button(text: str, callback=None, object_name: str = "", tooltip: str = "") -> QPushButton:
    btn = QPushButton(text)
    if object_name:
        btn.setObjectName(object_name)
    btn.setCursor(Qt.CursorShape.PointingHandCursor)
    if tooltip:
        btn.setToolTip(tooltip)
    if callback is not None:
        btn.clicked.connect(callback)
    return btn


def configure_combo(combo: QComboBox) -> QComboBox:
    combo.setCursor(Qt.CursorShape.PointingHandCursor)
    combo.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    view = combo.view()
    if view is not None:
        view.setObjectName("outputFormats")
    return combo


class NoWheelFilter(QObject):
    """Prevent mouse-wheel events on settings boxes from altering values; scroll enclosing area instead."""

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._forwarding = False

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if (
            event.type() == QEvent.Type.Wheel
            and isinstance(watched, (QComboBox, QAbstractSpinBox, QAbstractSlider))
            and not isinstance(watched, QScrollBar)
        ):
            event.ignore()
            if not self._forwarding and isinstance(watched, QWidget):
                anc = watched.parentWidget()
                while anc is not None:
                    if isinstance(anc, QAbstractScrollArea):
                        sb = anc.verticalScrollBar()
                        if sb is not None and sb.maximum() > 0:
                            self._forwarding = True
                            try:
                                QApplication.sendEvent(sb, event)
                            finally:
                                self._forwarding = False
                            break
                    anc = anc.parentWidget()
            return True
        return False


def install_no_wheel_guard(app: QApplication | None = None) -> None:
    """Install the application-wide settings scroll-wheel guard once."""
    target = app or QApplication.instance()
    if target is None or getattr(target, "_ilaria_no_wheel_filter", None) is not None:
        return
    flt = NoWheelFilter(target)
    target._ilaria_no_wheel_filter = flt
    target.installEventFilter(flt)


def set_combo_data_or_append(combo: QComboBox, value: str, fallback: str = "0") -> None:
    target = (value or fallback).strip()
    idx = combo.findData(target)
    if idx < 0:
        idx = combo.findData(target.upper())
    if idx < 0 and target:
        combo.addItem(target, target)
        idx = combo.findData(target)
    combo.setCurrentIndex(max(0, idx))


def make_scroll_tab(compact: bool = False) -> tuple[QScrollArea, QWidget, QVBoxLayout]:
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    content = QWidget()
    content.setObjectName("scrollContent")
    layout = QVBoxLayout(content)
    margin = 10 if compact else 14
    layout.setContentsMargins(margin, margin, margin, margin)
    layout.setSpacing(10 if compact else 12)
    scroll.setWidget(content)
    return scroll, content, layout


def _lerp_color(c0: QColor, c1: QColor, t: float) -> QColor:
    u = max(0.0, min(1.0, float(t)))
    return QColor(
        int(round(c0.red() + (c1.red() - c0.red()) * u)),
        int(round(c0.green() + (c1.green() - c0.green()) * u)),
        int(round(c0.blue() + (c1.blue() - c0.blue()) * u)),
        int(round(c0.alpha() + (c1.alpha() - c0.alpha()) * u)),
    )


class Switch(QCheckBox):
    """Fluidly animated lavender pill toggle switch matching the Ilaria AI design system."""

    def __init__(self, checked: bool = False, tooltip: str = "", parent=None):
        super().__init__(parent)
        self.setFixedSize(38, 24)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._progress: float = 1.0 if checked else 0.0
        self._hover: float = 0.0
        self._press: float = 0.0

        self._slide_anim = QVariantAnimation(self)
        self._slide_anim.setDuration(190)
        self._slide_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._slide_anim.valueChanged.connect(self._on_slide_val)

        self._hover_anim = QVariantAnimation(self)
        self._hover_anim.setDuration(130)
        self._hover_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._hover_anim.valueChanged.connect(self._on_hover_val)

        self._press_anim = QVariantAnimation(self)
        self._press_anim.setDuration(95)
        self._press_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._press_anim.valueChanged.connect(self._on_press_val)

        self.setChecked(checked)
        self.toggled.connect(self._on_toggled)
        if tooltip:
            self.setToolTip(tooltip)

    @property
    def anim_progress(self) -> float:
        return self._progress

    def hitButton(self, pos) -> bool:
        return self.rect().contains(pos)

    def _on_slide_val(self, val) -> None:
        self._progress = float(val)
        self.update()

    def _on_hover_val(self, val) -> None:
        self._hover = float(val)
        self.update()

    def _on_press_val(self, val) -> None:
        self._press = float(val)
        self.update()

    def _start_anim(self, anim: QVariantAnimation, start_val: float, end_val: float) -> None:
        anim.stop()
        anim.setStartValue(float(start_val))
        anim.setEndValue(float(end_val))
        anim.start()

    def _on_toggled(self, checked: bool) -> None:
        target = 1.0 if checked else 0.0
        if not self.isVisible():
            self._slide_anim.stop()
            self._progress = target
            self.update()
            return
        self._start_anim(self._slide_anim, self._progress, target)

    def setChecked(self, checked: bool) -> None:
        super().setChecked(checked)
        if self.signalsBlocked() or not self.isVisible():
            self._slide_anim.stop()
            self._progress = 1.0 if checked else 0.0
            self.update()

    def enterEvent(self, event) -> None:
        self._start_anim(self._hover_anim, self._hover, 1.0)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._start_anim(self._hover_anim, self._hover, 0.0)
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.isEnabled():
            self._start_anim(self._press_anim, self._press, 1.0)
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._start_anim(self._press_anim, self._press, 0.0)
        super().mouseReleaseEvent(event)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        enabled = self.isEnabled()
        t = self._progress
        h = self._hover

        if not enabled:
            track = _lerp_color(QColor("#252838"), QColor("#302d42"), t)
            knob = _lerp_color(QColor("#666b80"), QColor("#8f8a9e"), t)
        else:
            off_track = _lerp_color(QColor("#393e54"), QColor("#464c68"), h)
            on_track = _lerp_color(QColor("#b6a5ff"), QColor("#c9bbff"), h)
            track = _lerp_color(off_track, on_track, t)
            knob = _lerp_color(QColor("#aeb5cb"), QColor("#ffffff"), t)

        track_rect = QRectF(1.0, 3.5, 36.0, 17.0)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(track)
        painter.drawRoundedRect(track_rect, 8.5, 8.5)

        if enabled and (h > 0.01 or t > 0.01):
            rim_alpha = int(round(30 * t + 95 * h))
            painter.setPen(QPen(QColor(216, 202, 255, min(140, rim_alpha)), 1.0))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(track_rect, 8.5, 8.5)

        knob_h = 13.0
        knob_w = 13.0 + 3.0 * self._press
        min_x = 3.5
        max_x = 38.0 - 3.5 - knob_w
        knob_x = min_x + (max_x - min_x) * t

        # Subtle soft drop shadow under the knob
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(10, 12, 22, 65 if enabled else 30))
        painter.drawRoundedRect(QRectF(knob_x, 6.3, knob_w, knob_h), knob_h / 2.0, knob_h / 2.0)

        painter.setBrush(knob)
        painter.drawRoundedRect(QRectF(knob_x, 5.5, knob_w, knob_h), knob_h / 2.0, knob_h / 2.0)

        if self.hasFocus():
            painter.setPen(QPen(QColor("#d1c4ff"), 1.0))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(QRectF(0.5, 2.5, 37.0, 19.0), 9.5, 9.5)


def make_switch_row(
    title: str,
    subtitle: str = "",
    checked: bool = False,
    tooltip: str = "",
) -> tuple[QWidget, Switch]:
    row = QWidget()
    row.setObjectName("transparent")
    layout = QHBoxLayout(row)
    layout.setContentsMargins(0, 2, 0, 2)
    layout.setSpacing(10)

    texts = QVBoxLayout()
    texts.setContentsMargins(0, 0, 0, 0)
    texts.setSpacing(1)
    title_lbl = make_label(title, "strong")
    texts.addWidget(title_lbl)
    if subtitle:
        sub_lbl = make_label(subtitle, "muted", word_wrap=True)
        texts.addWidget(sub_lbl)
    layout.addLayout(texts, 1)

    sw = Switch(checked=checked, tooltip=tooltip)
    if tooltip:
        row.setToolTip(tooltip)
    layout.addWidget(sw, alignment=Qt.AlignmentFlag.AlignVCenter)
    return row, sw


class ClickJumpSlider(QSlider):
    """Horizontal slider that jumps directly to the clicked position and supports smooth dragging."""

    def __init__(self, parent=None):
        super().__init__(Qt.Orientation.Horizontal, parent)
        self.setRange(0, 100)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._dragging = False

    def _value_at_pos(self, x: float) -> int:
        opt = QStyleOptionSlider()
        self.initStyleOption(opt)
        groove = self.style().subControlRect(
            QStyle.ComplexControl.CC_Slider,
            opt,
            QStyle.SubControl.SC_SliderGroove,
            self,
        )
        handle = self.style().subControlRect(
            QStyle.ComplexControl.CC_Slider,
            opt,
            QStyle.SubControl.SC_SliderHandle,
            self,
        )
        span = max(1, groove.width() - handle.width())
        pos_in_span = int(round(x)) - (groove.x() + handle.width() // 2)
        return QStyle.sliderValueFromPosition(self.minimum(), self.maximum(), pos_in_span, span)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            self.setValue(self._value_at_pos(event.position().x()))
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._dragging and (event.buttons() & Qt.MouseButton.LeftButton):
            self.setValue(self._value_at_pos(event.position().x()))
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._dragging:
            self._dragging = False
            self.setValue(self._value_at_pos(event.position().x()))
            event.accept()
            return
        super().mouseReleaseEvent(event)


class ColorSwatchButton(QPushButton):
    """Compact clickable color swatch displaying #RRGGBB and opening QColorDialog."""

    color_changed = Signal(str)

    def __init__(self, initial: str = "#000000", tooltip: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName("colorSwatch")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        if tooltip:
            self.setToolTip(tooltip)
        self._color = "#000000"
        self.set_color(initial, emit=False)
        self.clicked.connect(self._pick_color)

    @staticmethod
    def _normalize_hex(val: str) -> str:
        c = QColor((val or "").strip())
        if not c.isValid():
            return "#000000"
        return c.name(QColor.NameFormat.HexRgb).lower()

    def color(self) -> str:
        return self._color

    def set_color(self, hex_str: str, emit: bool = False) -> None:
        norm = self._normalize_hex(hex_str)
        changed = norm != self._color
        self._color = norm
        self.setText(norm.upper())
        qcol = QColor(norm)
        lum = 0.299 * qcol.red() + 0.587 * qcol.green() + 0.114 * qcol.blue()
        fg = "#161229" if lum > 150 else "#eef0fa"
        self.setStyleSheet(
            f"QPushButton#colorSwatch {{ background: {norm}; color: {fg}; "
            f"border: 1px solid #474d6b; border-radius: 8px; padding: 3px 8px; font-weight: 600; }}"
            f"QPushButton#colorSwatch:hover {{ border-color: #b6a5ff; }}"
        )
        if emit and changed:
            self.color_changed.emit(self._color)

    def _pick_color(self) -> None:
        chosen = QColorDialog.getColor(QColor(self._color), self, "Select Color")
        if chosen.isValid():
            self.set_color(chosen.name(QColor.NameFormat.HexRgb), emit=True)


class DualRangeSlider(QWidget):
    """Lavender dual-handle timeline trim slider in normalized range 0.0 .. 1.0."""

    range_changed = Signal(float, float)
    scrubbed = Signal(float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(28)
        self.setMinimumWidth(140)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._start = 0.0
        self._end = 1.0
        self._active_handle: str | None = None
        self._hover_handle: str | None = None
        self._min_span = 0.005
        self.setMouseTracking(True)

    def range_frac(self) -> tuple[float, float]:
        return (self._start, self._end)

    def set_range_frac(self, start: float, end: float, emit: bool = False) -> None:
        s = max(0.0, min(1.0 - self._min_span, float(start)))
        e = max(s + self._min_span, min(1.0, float(end)))
        changed = abs(s - self._start) > 1e-6 or abs(e - self._end) > 1e-6
        self._start = s
        self._end = e
        self.update()
        if emit and changed:
            self.range_changed.emit(self._start, self._end)

    def _track_rect(self) -> QRectF:
        pad = 10.0
        y = self.height() / 2.0 - 2.5
        return QRectF(pad, y, max(10.0, self.width() - 2 * pad), 5.0)

    def _x_for_frac(self, frac: float) -> float:
        tr = self._track_rect()
        return tr.left() + frac * tr.width()

    def _frac_for_x(self, x: float) -> float:
        tr = self._track_rect()
        return max(0.0, min(1.0, (x - tr.left()) / max(1.0, tr.width())))

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        tr = self._track_rect()
        enabled = self.isEnabled()

        # Inactive groove
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#26293b" if not enabled else "#383b53"))
        painter.drawRoundedRect(tr, 2.5, 2.5)

        # Active lavender span
        x1 = self._x_for_frac(self._start)
        x2 = self._x_for_frac(self._end)
        span_rect = QRectF(x1, tr.top(), max(2.0, x2 - x1), tr.height())
        painter.setBrush(QColor("#4a4566" if not enabled else "#b6a5ff"))
        painter.drawRoundedRect(span_rect, 2.5, 2.5)

        # Handles
        cy = tr.center().y()
        for name, cx in (("start", x1), ("end", x2)):
            active = self._active_handle == name or self._hover_handle == name
            r = 8.0 if active else 7.0
            fill = QColor("#8f8a9e" if not enabled else ("#ffffff" if active else "#eef0fa"))
            border = QColor("#4a4566" if not enabled else "#b6a5ff")
            painter.setBrush(fill)
            painter.setPen(QPen(border, 2.0))
            painter.drawEllipse(QRectF(cx - r, cy - r, 2 * r, 2 * r))

    def mousePressEvent(self, event) -> None:
        if not self.isEnabled() or event.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return
        x = event.position().x()
        x1 = self._x_for_frac(self._start)
        x2 = self._x_for_frac(self._end)
        if abs(x - x1) <= abs(x - x2):
            self._active_handle = "start"
        else:
            self._active_handle = "end"
        self._move_active(x)
        event.accept()

    def mouseMoveEvent(self, event) -> None:
        x = event.position().x()
        if self._active_handle and (event.buttons() & Qt.MouseButton.LeftButton):
            self._move_active(x)
            event.accept()
            return
        x1 = self._x_for_frac(self._start)
        x2 = self._x_for_frac(self._end)
        hover = None
        if abs(x - x1) <= 12:
            hover = "start"
        elif abs(x - x2) <= 12:
            hover = "end"
        if hover != self._hover_handle:
            self._hover_handle = hover
            self.update()
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._active_handle:
            self._active_handle = None
            self.update()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def _move_active(self, x: float) -> None:
        f = self._frac_for_x(x)
        if self._active_handle == "start":
            new_s = min(f, self._end - self._min_span)
            self.set_range_frac(new_s, self._end, emit=True)
            self.scrubbed.emit(self._start)
        elif self._active_handle == "end":
            new_e = max(f, self._start + self._min_span)
            self.set_range_frac(self._start, new_e, emit=True)
            self.scrubbed.emit(self._end)
