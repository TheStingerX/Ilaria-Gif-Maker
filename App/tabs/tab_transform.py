"""Tab 2: Interactive Crop Canvas, Resize, Scaling, Rotate, Flip, Border & Rounded Corners."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QGridLayout,
    QHBoxLayout,
    QSizePolicy,
    QSpinBox,
    QWidget,
)

from options_model import GifOptions, RESIZE_MODE_CHOICES, SCALE_ALGO_CHOICES
from theme import (
    ColorSwatchButton,
    configure_combo,
    make_button,
    make_label,
    make_scroll_tab,
    make_subcard,
    make_switch_row,
)


class CropCanvasWidget(QWidget):
    """Interactive lavender crop overlay on a live video/GIF frame."""

    crop_changed = Signal(int, int, int, int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(210)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMouseTracking(True)
        self._pixmap: QPixmap | None = None
        self._src_w = 0
        self._src_h = 0
        self._crop_x = 0
        self._crop_y = 0
        self._crop_w = 0
        self._crop_h = 0
        self._crop_enabled = False
        self._aspect: float = 0.0  # 0.0 = free
        self._drag_mode: str | None = None
        self._drag_start_pos = QPointF()
        self._drag_start_rect = (0, 0, 0, 0)

    def set_frame(self, raw: bytes, src_w: int = 0, src_h: int = 0) -> None:
        pix = QPixmap()
        if raw and pix.loadFromData(raw):
            self._pixmap = pix
            self._src_w = src_w if src_w > 0 else pix.width()
            self._src_h = src_h if src_h > 0 else pix.height()
            if self._crop_w <= 0 or self._crop_h <= 0:
                self._crop_x, self._crop_y = 0, 0
                self._crop_w, self._crop_h = self._src_w, self._src_h
        else:
            self._pixmap = None
        self.update()

    def clear_frame(self) -> None:
        self._pixmap = None
        self._src_w = 0
        self._src_h = 0
        self.update()

    def set_aspect_ratio(self, ratio: float) -> None:
        self._aspect = max(0.0, float(ratio))
        if self._aspect > 0 and self._src_w > 0 and self._src_h > 0:
            cw = self._crop_w if self._crop_w > 0 else self._src_w
            ch = int(round(cw / self._aspect))
            if ch > self._src_h:
                ch = self._src_h
                cw = int(round(ch * self._aspect))
            cx = max(0, min(self._src_w - cw, (self._src_w - cw) // 2))
            cy = max(0, min(self._src_h - ch, (self._src_h - ch) // 2))
            self.set_crop_rect(cx, cy, cw, ch, emit=True)

    def set_crop_enabled(self, enabled: bool) -> None:
        self._crop_enabled = bool(enabled)
        self.update()

    def set_crop_rect(self, x: int, y: int, w: int, h: int, emit: bool = False) -> None:
        sw = self._src_w or max(1, w)
        sh = self._src_h or max(1, h)
        cw = max(8, min(sw, int(w) if w > 0 else sw))
        ch = max(8, min(sh, int(h) if h > 0 else sh))
        cx = max(0, min(sw - cw, int(x)))
        cy = max(0, min(sh - ch, int(y)))
        changed = (cx, cy, cw, ch) != (self._crop_x, self._crop_y, self._crop_w, self._crop_h)
        self._crop_x, self._crop_y, self._crop_w, self._crop_h = cx, cy, cw, ch
        self.update()
        if emit and changed:
            self.crop_changed.emit(cx, cy, cw, ch)

    def _image_draw_rect(self) -> QRectF:
        area = QRectF(4, 4, max(20, self.width() - 8), max(20, self.height() - 8))
        if self._pixmap is None or self._pixmap.isNull() or self._src_w <= 0 or self._src_h <= 0:
            return area
        scale = min(area.width() / self._src_w, area.height() / self._src_h)
        dw = self._src_w * scale
        dh = self._src_h * scale
        return QRectF(area.left() + (area.width() - dw) / 2.0, area.top() + (area.height() - dh) / 2.0, dw, dh)

    def _crop_widget_rect(self) -> QRectF:
        ir = self._image_draw_rect()
        if self._src_w <= 0 or self._src_h <= 0:
            return ir
        sx = ir.width() / self._src_w
        sy = ir.height() / self._src_h
        return QRectF(
            ir.left() + self._crop_x * sx,
            ir.top() + self._crop_y * sy,
            self._crop_w * sx,
            self._crop_h * sy,
        )

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        outer = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        painter.fillRect(outer, QColor("#11131d"))
        painter.setPen(QPen(QColor("#2d3044"), 1.0))
        painter.drawRoundedRect(outer, 10.0, 10.0)

        if self._pixmap is None or self._pixmap.isNull():
            painter.setPen(QColor("#858aa0"))
            painter.drawText(outer, Qt.AlignmentFlag.AlignCenter, "Select or drop a video/GIF to visually crop frames")
            return

        ir = self._image_draw_rect()
        painter.drawPixmap(ir, self._pixmap, QRectF(0, 0, self._pixmap.width(), self._pixmap.height()))

        cr = self._crop_widget_rect()
        # Darken outer region when crop is enabled
        if self._crop_enabled:
            outer_path = QPainterPath()
            outer_path.addRect(ir)
            inner_path = QPainterPath()
            inner_path.addRect(cr)
            mask_path = outer_path.subtracted(inner_path)
            painter.fillPath(mask_path, QColor(14, 16, 26, 155))

            # Rule of thirds guides
            painter.setPen(QPen(QColor(216, 202, 255, 90), 1.0, Qt.PenStyle.DashLine))
            for frac in (1 / 3, 2 / 3):
                painter.drawLine(QPointF(cr.left() + cr.width() * frac, cr.top()), QPointF(cr.left() + cr.width() * frac, cr.bottom()))
                painter.drawLine(QPointF(cr.left(), cr.top() + cr.height() * frac), QPointF(cr.right(), cr.top() + cr.height() * frac))

        border_col = QColor("#b6a5ff" if self._crop_enabled else "#606482")
        painter.setPen(QPen(border_col, 2.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(cr)

        # 8 drag handles
        if self._crop_enabled:
            painter.setBrush(QColor("#eef0fa"))
            painter.setPen(QPen(QColor("#b6a5ff"), 1.5))
            for hx, hy in self._handles(cr).values():
                painter.drawEllipse(QPointF(hx, hy), 5.0, 5.0)

    @staticmethod
    def _handles(cr: QRectF) -> dict[str, tuple[float, float]]:
        return {
            "tl": (cr.left(), cr.top()),
            "tr": (cr.right(), cr.top()),
            "bl": (cr.left(), cr.bottom()),
            "br": (cr.right(), cr.bottom()),
            "tm": (cr.center().x(), cr.top()),
            "bm": (cr.center().x(), cr.bottom()),
            "ml": (cr.left(), cr.center().y()),
            "mr": (cr.right(), cr.center().y()),
        }

    def mousePressEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton or self._pixmap is None or self._src_w <= 0:
            super().mousePressEvent(event)
            return
        pos = event.position()
        cr = self._crop_widget_rect()
        for name, (hx, hy) in self._handles(cr).items():
            if abs(pos.x() - hx) <= 10 and abs(pos.y() - hy) <= 10:
                self._drag_mode = name
                break
        if self._drag_mode is None and cr.contains(pos):
            self._drag_mode = "move"
        if self._drag_mode is not None:
            self._drag_start_pos = pos
            self._drag_start_rect = (self._crop_x, self._crop_y, self._crop_w, self._crop_h)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._drag_mode and (event.buttons() & Qt.MouseButton.LeftButton) and self._src_w > 0:
            ir = self._image_draw_rect()
            sx = self._src_w / max(1.0, ir.width())
            sy = self._src_h / max(1.0, ir.height())
            dx = int(round((event.position().x() - self._drag_start_pos.x()) * sx))
            dy = int(round((event.position().y() - self._drag_start_pos.y()) * sy))
            ox, oy, ow, oh = self._drag_start_rect
            nx, ny, nw, nh = ox, oy, ow, oh

            if self._drag_mode == "move":
                nx = max(0, min(self._src_w - ow, ox + dx))
                ny = max(0, min(self._src_h - oh, oy + dy))
            else:
                if "l" in self._drag_mode:
                    nx = max(0, min(ox + ow - 16, ox + dx))
                    nw = ow + (ox - nx)
                if "r" in self._drag_mode:
                    nw = max(16, min(self._src_w - ox, ow + dx))
                if "t" in self._drag_mode:
                    ny = max(0, min(oy + oh - 16, oy + dy))
                    nh = oh + (oy - ny)
                if "b" in self._drag_mode:
                    nh = max(16, min(self._src_h - oy, oh + dy))
                if self._aspect > 0:
                    nh = max(16, int(round(nw / self._aspect)))
                    if ny + nh > self._src_h:
                        nh = self._src_h - ny
                        nw = max(16, int(round(nh * self._aspect)))

            self.set_crop_rect(nx, ny, nw, nh, emit=True)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._drag_mode:
            self._drag_mode = None
            event.accept()
            return
        super().mouseReleaseEvent(event)


class TransformTab(QWidget):
    changed = Signal()
    auto_crop_requested = Signal()

    def __init__(self, compact: bool = False, parent=None):
        super().__init__(parent)
        self._loading = False
        self._src_w = 0
        self._src_h = 0

        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll, _content, layout = make_scroll_tab(compact)
        outer.addWidget(scroll)

        # --- Interactive Crop ---
        crop_card, crop_lay = make_subcard("Interactive Crop")
        row_crop, self.crop_enabled = make_switch_row(
            "Enable cropping",
            "Drag the lavender box or handles below to crop every frame identically.",
        )
        self.crop_enabled.toggled.connect(self._on_crop_toggled)
        crop_lay.addWidget(row_crop)

        self.canvas = CropCanvasWidget()
        self.canvas.crop_changed.connect(self._on_canvas_crop)
        crop_lay.addWidget(self.canvas)

        ar_row = QHBoxLayout()
        ar_row.setSpacing(6)
        ar_row.addWidget(make_label("Aspect:", "muted"))
        for lbl, ratio in (("Free", 0.0), ("1:1", 1.0), ("16:9", 16 / 9), ("9:16", 9 / 16), ("4:3", 4 / 3), ("4:5", 4 / 5)):
            ar_row.addWidget(make_button(lbl, lambda _=False, r=ratio: self._set_aspect(r), "chip"))
        ar_row.addStretch()
        self.auto_crop_btn = make_button("Auto-Crop Black Bars", self.auto_crop_requested.emit)
        self.reset_crop_btn = make_button("Reset", self._reset_crop)
        ar_row.addWidget(self.auto_crop_btn)
        ar_row.addWidget(self.reset_crop_btn)
        crop_lay.addLayout(ar_row)

        cgrid = QGridLayout()
        cgrid.setHorizontalSpacing(8)
        for col_idx, (lbl, attr) in enumerate((("X", "crop_x"), ("Y", "crop_y"), ("Width", "crop_w"), ("Height", "crop_h"))):
            cgrid.addWidget(make_label(lbl, "muted"), 0, col_idx)
            sp = QSpinBox()
            sp.setRange(0, 16384)
            sp.setSuffix(" px")
            sp.valueChanged.connect(self._on_crop_spin)
            setattr(self, attr, sp)
            cgrid.addWidget(sp, 1, col_idx)
        crop_lay.addLayout(cgrid)
        layout.addWidget(crop_card)

        # --- Resize & Scaling ---
        res_card, res_lay = make_subcard("Resize & Scaling Algorithm")
        rgrid = QGridLayout()
        rgrid.setHorizontalSpacing(12)
        rgrid.setVerticalSpacing(8)
        rgrid.setColumnStretch(0, 1)
        rgrid.setColumnStretch(1, 1)

        rgrid.addWidget(make_label("Resize mode", "muted"), 0, 0)
        self.resize_mode = configure_combo(QComboBox())
        for lbl, val in RESIZE_MODE_CHOICES:
            self.resize_mode.addItem(lbl, val)
        self.resize_mode.currentIndexChanged.connect(self._on_resize_mode_changed)
        rgrid.addWidget(self.resize_mode, 1, 0)

        rgrid.addWidget(make_label("Scaling algorithm", "muted"), 0, 1)
        self.scale_algorithm = configure_combo(QComboBox())
        for lbl, val in SCALE_ALGO_CHOICES:
            self.scale_algorithm.addItem(lbl, val)
        self.scale_algorithm.currentIndexChanged.connect(self._emit_changed)
        rgrid.addWidget(self.scale_algorithm, 1, 1)

        rgrid.addWidget(make_label("Width (px)", "muted"), 2, 0)
        self.resize_width = QSpinBox()
        self.resize_width.setRange(8, 4096)
        self.resize_width.setSuffix(" px")
        self.resize_width.valueChanged.connect(self._emit_changed)
        rgrid.addWidget(self.resize_width, 3, 0)

        rgrid.addWidget(make_label("Height (px)", "muted"), 2, 1)
        self.resize_height = QSpinBox()
        self.resize_height.setRange(8, 4096)
        self.resize_height.setSuffix(" px")
        self.resize_height.valueChanged.connect(self._emit_changed)
        rgrid.addWidget(self.resize_height, 3, 1)

        rgrid.addWidget(make_label("Percentage (%)", "muted"), 4, 0)
        self.resize_percent = QSpinBox()
        self.resize_percent.setRange(5, 400)
        self.resize_percent.setSuffix("%")
        self.resize_percent.valueChanged.connect(self._emit_changed)
        rgrid.addWidget(self.resize_percent, 5, 0)

        pad_row = QHBoxLayout()
        pad_row.setSpacing(8)
        pad_row.addWidget(make_label("Pad color:", "muted"))
        self.pad_color = ColorSwatchButton("#000000")
        self.pad_color.color_changed.connect(self._emit_changed)
        pad_row.addWidget(self.pad_color)
        pad_row.addWidget(make_label("Transparent", "muted"))
        from theme import Switch
        self.pad_transparent = Switch(checked=False)
        self.pad_transparent.toggled.connect(self._emit_changed)
        pad_row.addWidget(self.pad_transparent)
        pad_row.addStretch()
        rgrid.addLayout(pad_row, 5, 1)
        res_lay.addLayout(rgrid)

        w_chips = QHBoxLayout()
        w_chips.setSpacing(6)
        w_chips.addWidget(make_label("Quick Width:", "muted"))
        for wval in (320, 480, 512, 640, 720, 800, 1080):
            w_chips.addWidget(make_button(f"{wval}px", lambda _=False, v=wval: self._set_quick_width(v), "chip"))
        w_chips.addStretch()
        res_lay.addLayout(w_chips)
        layout.addWidget(res_card)

        # --- Rotate, Flip, Border & Corners ---
        tr_card, tr_lay = make_subcard("Rotate, Flip, Border, Rounded Corners & Stabilization")
        rot_row = QHBoxLayout()
        rot_row.setSpacing(6)
        rot_row.addWidget(make_label("Rotate:", "muted"))
        self._rot_preset_val = 0
        self._rot_chips: dict[int, object] = {}
        for deg, lbl in ((0, "0°"), (90, "90° CW"), (180, "180°"), (270, "270° CCW")):
            btn = make_button(lbl, lambda _=False, d=deg: self._set_rot_preset(d), "chip")
            self._rot_chips[deg] = btn
            rot_row.addWidget(btn)
        rot_row.addSpacing(8)
        rot_row.addWidget(make_label("Free angle:", "muted"))
        self.rotate_custom_deg = QDoubleSpinBox()
        self.rotate_custom_deg.setRange(-180.0, 180.0)
        self.rotate_custom_deg.setDecimals(1)
        self.rotate_custom_deg.setSuffix("°")
        self.rotate_custom_deg.valueChanged.connect(self._emit_changed)
        rot_row.addWidget(self.rotate_custom_deg)
        rot_row.addStretch()
        tr_lay.addLayout(rot_row)

        tr_grid = QGridLayout()
        tr_grid.setHorizontalSpacing(12)
        tr_grid.setVerticalSpacing(6)
        tr_grid.setColumnStretch(0, 1)
        tr_grid.setColumnStretch(1, 1)

        row_fh, self.flip_h = make_switch_row("Flip horizontal (Mirror)")
        row_fv, self.flip_v = make_switch_row("Flip vertical (Upside down)")
        self.flip_h.toggled.connect(self._emit_changed)
        self.flip_v.toggled.connect(self._emit_changed)
        tr_grid.addWidget(row_fh, 0, 0)
        tr_grid.addWidget(row_fv, 0, 1)

        brd_row = QHBoxLayout()
        brd_row.setSpacing(8)
        brd_row.addWidget(make_label("Border (px):", "muted"))
        self.border_px = QSpinBox()
        self.border_px.setRange(0, 120)
        self.border_px.setSuffix(" px")
        self.border_px.valueChanged.connect(self._emit_changed)
        brd_row.addWidget(self.border_px)
        self.border_color = ColorSwatchButton("#b6a5ff")
        self.border_color.color_changed.connect(self._emit_changed)
        brd_row.addWidget(self.border_color)
        brd_row.addStretch()
        tr_grid.addLayout(brd_row, 1, 0)

        rnd_row = QHBoxLayout()
        rnd_row.setSpacing(8)
        rnd_row.addWidget(make_label("Round corners:", "muted"))
        self.round_corners_px = QSpinBox()
        self.round_corners_px.setRange(0, 500)
        self.round_corners_px.setSuffix(" px")
        self.round_corners_px.valueChanged.connect(self._emit_changed)
        rnd_row.addWidget(self.round_corners_px)
        rnd_row.addStretch()
        tr_grid.addLayout(rnd_row, 1, 1)
        tr_lay.addLayout(tr_grid)

        row_circ, self.round_corners_circle = make_switch_row(
            "Circle / Avatar transparency mask",
            "Masks output into a smooth anti-aliased circle or oval.",
        )
        row_stab, self.stabilize = make_switch_row(
            "Stabilize shaky handheld video (Deshake)",
            "Smooths camera shake before GIF encoding.",
        )
        self.round_corners_circle.toggled.connect(self._emit_changed)
        self.stabilize.toggled.connect(self._emit_changed)
        tr_lay.addWidget(row_circ)
        tr_lay.addWidget(row_stab)
        layout.addWidget(tr_card)
        layout.addStretch()

    def _emit_changed(self, *_args) -> None:
        if not self._loading:
            self.changed.emit()

    def set_source_frame(self, raw: bytes, src_w: int = 0, src_h: int = 0) -> None:
        self._src_w = src_w
        self._src_h = src_h
        self.canvas.set_frame(raw, src_w, src_h)
        if not self.crop_enabled.isChecked() and src_w > 0 and src_h > 0:
            self._loading = True
            try:
                self.crop_x.setValue(0)
                self.crop_y.setValue(0)
                self.crop_w.setValue(src_w)
                self.crop_h.setValue(src_h)
                self.canvas.set_crop_rect(0, 0, src_w, src_h, emit=False)
            finally:
                self._loading = False

    def clear_source_frame(self) -> None:
        self._src_w = 0
        self._src_h = 0
        self.canvas.clear_frame()

    def apply_detected_crop(self, x: int, y: int, w: int, h: int) -> None:
        self.crop_enabled.setChecked(True)
        self.canvas.set_crop_rect(x, y, w, h, emit=True)

    def _on_crop_toggled(self, checked: bool) -> None:
        self.canvas.set_crop_enabled(checked)
        for sp in (self.crop_x, self.crop_y, self.crop_w, self.crop_h):
            sp.setEnabled(checked)
        self._emit_changed()

    def _on_canvas_crop(self, x: int, y: int, w: int, h: int) -> None:
        self._loading = True
        try:
            self.crop_enabled.setChecked(True)
            self.canvas.set_crop_enabled(True)
            self.crop_x.setValue(x)
            self.crop_y.setValue(y)
            self.crop_w.setValue(w)
            self.crop_h.setValue(h)
        finally:
            self._loading = False
        self._emit_changed()

    def _on_crop_spin(self) -> None:
        if self._loading:
            return
        self.canvas.set_crop_rect(
            self.crop_x.value(),
            self.crop_y.value(),
            self.crop_w.value(),
            self.crop_h.value(),
            emit=False,
        )
        self._emit_changed()

    def _set_aspect(self, ratio: float) -> None:
        self.crop_enabled.setChecked(True)
        self.canvas.set_crop_enabled(True)
        self.canvas.set_aspect_ratio(ratio)

    def _reset_crop(self) -> None:
        self.crop_enabled.setChecked(False)
        self.canvas.set_crop_enabled(False)
        sw = self._src_w or 0
        sh = self._src_h or 0
        self._loading = True
        try:
            self.crop_x.setValue(0)
            self.crop_y.setValue(0)
            self.crop_w.setValue(sw)
            self.crop_h.setValue(sh)
            if sw > 0 and sh > 0:
                self.canvas.set_crop_rect(0, 0, sw, sh, emit=False)
        finally:
            self._loading = False
        self._emit_changed()

    def _on_resize_mode_changed(self) -> None:
        mode = self.resize_mode.currentData() or "fit_width"
        self.resize_width.setEnabled(mode in ("fit_width", "fit_box", "cover", "pad", "stretch"))
        self.resize_height.setEnabled(mode in ("fit_height", "fit_box", "cover", "pad", "stretch"))
        self.resize_percent.setEnabled(mode == "percent")
        self.pad_color.setEnabled(mode == "pad" and not self.pad_transparent.isChecked())
        self.pad_transparent.setEnabled(mode == "pad")
        self._emit_changed()

    def _set_quick_width(self, w: int) -> None:
        if self.resize_mode.currentData() in ("original", "fit_height", "percent"):
            self.resize_mode.setCurrentIndex(max(0, self.resize_mode.findData("fit_width")))
        self.resize_width.setValue(w)

    def _set_rot_preset(self, deg: int) -> None:
        self._rot_preset_val = deg
        for d, btn in self._rot_chips.items():
            btn.setProperty("active", "true" if d == deg else "false")
            btn.style().unpolish(btn)
            btn.style().polish(btn)
        self._emit_changed()

    def load_options(self, opts: GifOptions) -> None:
        self._loading = True
        try:
            self.crop_enabled.setChecked(opts.crop_enabled)
            self.canvas.set_crop_enabled(opts.crop_enabled)
            self.crop_x.setValue(int(opts.crop_x))
            self.crop_y.setValue(int(opts.crop_y))
            self.crop_w.setValue(int(opts.crop_w))
            self.crop_h.setValue(int(opts.crop_h))
            if opts.crop_w > 0 and opts.crop_h > 0:
                self.canvas.set_crop_rect(opts.crop_x, opts.crop_y, opts.crop_w, opts.crop_h, emit=False)
            for sp in (self.crop_x, self.crop_y, self.crop_w, self.crop_h):
                sp.setEnabled(opts.crop_enabled)

            self.resize_mode.setCurrentIndex(max(0, self.resize_mode.findData(opts.resize_mode)))
            self.scale_algorithm.setCurrentIndex(max(0, self.scale_algorithm.findData(opts.scale_algorithm)))
            self.resize_width.setValue(int(opts.resize_width))
            self.resize_height.setValue(int(opts.resize_height))
            self.resize_percent.setValue(int(opts.resize_percent))
            self.pad_color.set_color(opts.pad_color)
            self.pad_transparent.setChecked(opts.pad_transparent)
            self._on_resize_mode_changed()

            self._set_rot_preset(int(opts.rotate_preset) % 360)
            self.rotate_custom_deg.setValue(float(opts.rotate_custom_deg))
            self.flip_h.setChecked(opts.flip_h)
            self.flip_v.setChecked(opts.flip_v)
            self.border_px.setValue(int(opts.border_px))
            self.border_color.set_color(opts.border_color)
            self.round_corners_px.setValue(int(opts.round_corners_px))
            self.round_corners_circle.setChecked(opts.round_corners_circle)
            self.stabilize.setChecked(opts.stabilize)
        finally:
            self._loading = False

    def save_options(self, opts: GifOptions) -> None:
        opts.crop_enabled = self.crop_enabled.isChecked()
        opts.crop_x = self.crop_x.value()
        opts.crop_y = self.crop_y.value()
        opts.crop_w = self.crop_w.value()
        opts.crop_h = self.crop_h.value()

        opts.resize_mode = self.resize_mode.currentData() or "fit_width"
        opts.scale_algorithm = self.scale_algorithm.currentData() or "lanczos"
        opts.resize_width = self.resize_width.value()
        opts.resize_height = self.resize_height.value()
        opts.resize_percent = self.resize_percent.value()
        opts.pad_color = self.pad_color.color()
        opts.pad_transparent = self.pad_transparent.isChecked()

        opts.rotate_preset = self._rot_preset_val
        opts.rotate_custom_deg = self.rotate_custom_deg.value()
        opts.flip_h = self.flip_h.isChecked()
        opts.flip_v = self.flip_v.isChecked()
        opts.border_px = self.border_px.value()
        opts.border_color = self.border_color.color()
        opts.round_corners_px = self.round_corners_px.value()
        opts.round_corners_circle = self.round_corners_circle.isChecked()
        opts.stabilize = self.stabilize.isChecked()
