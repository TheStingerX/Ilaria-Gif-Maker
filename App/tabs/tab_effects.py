"""Tab 3: Effects, Color Filters, Chroma Key, Meme Text, Subtitles, Overlays & Censor."""
from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLineEdit,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from options_model import (
    CENSOR_MODE_CHOICES,
    COLOR_FILTER_CHOICES,
    FONT_CHOICES,
    GifOptions,
    POSITION_CHOICES,
)
from theme import (
    ColorSwatchButton,
    configure_combo,
    make_button,
    make_label,
    make_scroll_tab,
    make_subcard,
    make_switch_row,
)


class EffectsTextTab(QWidget):
    changed = Signal()

    def __init__(self, compact: bool = False, parent=None):
        super().__init__(parent)
        self._loading = False

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(6)

        # Quick jump strip
        jump_bar = QHBoxLayout()
        jump_bar.setContentsMargins(10, 8, 10, 0)
        jump_bar.setSpacing(6)
        jump_bar.addWidget(make_label("Jump:", "muted"))

        scroll, _content, layout = make_scroll_tab(compact)
        self.scroll = scroll

        # 1. Color & Visual Effects
        fx_card, fx_lay = make_subcard("Color Adjustments, Visual Filters & Transitions")
        cgrid = QGridLayout()
        cgrid.setHorizontalSpacing(10)
        cgrid.setVerticalSpacing(6)

        self.brightness = self._dbl_spin(-1.0, 1.0, 0.05)
        self.contrast = self._dbl_spin(0.0, 3.0, 0.05)
        self.saturation = self._dbl_spin(0.0, 3.0, 0.05)
        self.gamma = self._dbl_spin(0.1, 4.0, 0.05)
        self.hue_deg = QSpinBox()
        self.hue_deg.setRange(-180, 180)
        self.hue_deg.setSuffix("°")
        self.hue_deg.valueChanged.connect(self._emit_changed)

        for idx, (lbl, w) in enumerate((
            ("Brightness", self.brightness),
            ("Contrast", self.contrast),
            ("Saturation", self.saturation),
            ("Gamma", self.gamma),
            ("Hue Shift", self.hue_deg),
        )):
            cgrid.addWidget(make_label(lbl, "muted"), 0, idx)
            cgrid.addWidget(w, 1, idx)
        fx_lay.addLayout(cgrid)

        f_row = QHBoxLayout()
        f_row.setSpacing(8)
        f_row.addWidget(make_label("Filter preset:", "muted"))
        self.color_filter = configure_combo(QComboBox())
        for lbl, val in COLOR_FILTER_CHOICES:
            self.color_filter.addItem(lbl, val)
        self.color_filter.currentIndexChanged.connect(self._emit_changed)
        f_row.addWidget(self.color_filter, 1)
        f_row.addWidget(make_button("Reset Colors", self._reset_colors))
        fx_lay.addLayout(f_row)

        egrid = QGridLayout()
        egrid.setHorizontalSpacing(10)
        egrid.setVerticalSpacing(6)
        self.sharpen = self._dbl_spin(0.0, 3.0, 0.1)
        self.blur = self._dbl_spin(0.0, 20.0, 0.5)
        self.pixelate = QSpinBox()
        self.pixelate.setRange(0, 48)
        self.pixelate.setSpecialValueText("Off")
        self.pixelate.setSuffix(" px")
        self.pixelate.valueChanged.connect(self._emit_changed)
        self.denoise = self._dbl_spin(0.0, 10.0, 0.5)
        self.grain = QSpinBox()
        self.grain.setRange(0, 40)
        self.grain.setSpecialValueText("Off")
        self.grain.valueChanged.connect(self._emit_changed)
        self.vignette = self._dbl_spin(0.0, 1.0, 0.1)

        for idx, (lbl, w) in enumerate((
            ("Sharpen", self.sharpen),
            ("Blur", self.blur),
            ("Pixelate", self.pixelate),
            ("Denoise", self.denoise),
            ("Film Grain", self.grain),
            ("Vignette", self.vignette),
        )):
            egrid.addWidget(make_label(lbl, "muted"), 0, idx)
            egrid.addWidget(w, 1, idx)
        fx_lay.addLayout(egrid)

        fade_row = QHBoxLayout()
        fade_row.setSpacing(8)
        fade_row.addWidget(make_label("Fade In (s):", "muted"))
        self.fade_in_sec = self._dbl_spin(0.0, 10.0, 0.1, " s")
        fade_row.addWidget(self.fade_in_sec)
        fade_row.addWidget(make_label("Fade Out (s):", "muted"))
        self.fade_out_sec = self._dbl_spin(0.0, 10.0, 0.1, " s")
        fade_row.addWidget(self.fade_out_sec)
        fade_row.addWidget(make_label("Color:", "muted"))
        self.fade_color = ColorSwatchButton("#000000")
        self.fade_color.color_changed.connect(self._emit_changed)
        fade_row.addWidget(self.fade_color)
        fade_row.addStretch()
        fx_lay.addLayout(fade_row)

        ref_row = QHBoxLayout()
        ref_row.setSpacing(8)
        row_ref, self.fading_reflection = make_switch_row(
            "Fading mirror reflection below GIF (Ezgif signature)",
            "Appends a vertical flipped gradient reflection.",
        )
        self.fading_reflection.toggled.connect(self._emit_changed)
        ref_row.addWidget(row_ref, 1)
        ref_row.addWidget(make_label("Height:", "muted"))
        self.reflection_height_pct = QSpinBox()
        self.reflection_height_pct.setRange(10, 60)
        self.reflection_height_pct.setSuffix("%")
        self.reflection_height_pct.valueChanged.connect(self._emit_changed)
        ref_row.addWidget(self.reflection_height_pct)
        fx_lay.addLayout(ref_row)
        layout.addWidget(fx_card)

        # 2. Transparency & Chroma Key
        tr_card, tr_lay = make_subcard("Transparency, Chroma Key & Matte Background")
        row_ck, self.colorkey_enabled = make_switch_row(
            "Replace solid color with transparency (Chroma Key / Green Screen)",
            "Removes a background color cleanly using FFmpeg colorkey.",
        )
        self.colorkey_enabled.toggled.connect(self._emit_changed)
        tr_lay.addWidget(row_ck)

        ck_row = QHBoxLayout()
        ck_row.setSpacing(8)
        ck_row.addWidget(make_label("Key color:", "muted"))
        self.colorkey_color = ColorSwatchButton("#00ff00")
        self.colorkey_color.color_changed.connect(self._emit_changed)
        ck_row.addWidget(self.colorkey_color)
        ck_row.addWidget(make_label("Similarity:", "muted"))
        self.colorkey_similarity = self._dbl_spin(0.01, 0.80, 0.02)
        ck_row.addWidget(self.colorkey_similarity)
        ck_row.addWidget(make_label("Blend:", "muted"))
        self.colorkey_blend = self._dbl_spin(0.0, 0.50, 0.02)
        ck_row.addWidget(self.colorkey_blend)
        ck_row.addStretch()
        tr_lay.addLayout(ck_row)

        mat_row = QHBoxLayout()
        mat_row.setSpacing(8)
        row_mat, self.bg_matte_enabled = make_switch_row(
            "Replace transparent background with solid color",
            "Useful when converting transparent GIFs/WebPs onto a clean backdrop.",
        )
        self.bg_matte_enabled.toggled.connect(self._emit_changed)
        mat_row.addWidget(row_mat, 1)
        self.bg_matte_color = ColorSwatchButton("#11131d")
        self.bg_matte_color.color_changed.connect(self._emit_changed)
        mat_row.addWidget(self.bg_matte_color)
        tr_lay.addLayout(mat_row)
        layout.addWidget(tr_card)

        # 3. Text, Meme Captions & Subtitles
        txt_card, txt_lay = make_subcard("Meme Captions, Custom Text & Subtitles")
        mgrid = QGridLayout()
        mgrid.setHorizontalSpacing(10)
        mgrid.setVerticalSpacing(6)
        mgrid.setColumnStretch(1, 1)
        mgrid.addWidget(make_label("Top caption:", "muted"), 0, 0)
        self.meme_top_text = QLineEdit()
        self.meme_top_text.setPlaceholderText("TOP MEME TEXT…")
        self.meme_top_text.textChanged.connect(self._emit_changed)
        mgrid.addWidget(self.meme_top_text, 0, 1)

        mgrid.addWidget(make_label("Bottom caption:", "muted"), 1, 0)
        self.meme_bottom_text = QLineEdit()
        self.meme_bottom_text.setPlaceholderText("BOTTOM MEME TEXT…")
        self.meme_bottom_text.textChanged.connect(self._emit_changed)
        mgrid.addWidget(self.meme_bottom_text, 1, 1)

        row_caps, self.meme_all_caps = make_switch_row("Force ALL CAPS on top/bottom meme captions")
        self.meme_all_caps.toggled.connect(self._emit_changed)
        mgrid.addWidget(row_caps, 2, 0, 1, 2)

        mgrid.addWidget(make_label("Free / Timed text:", "muted"), 3, 0)
        self.custom_text = QLineEdit()
        self.custom_text.setPlaceholderText("Custom watermark or timed caption…")
        self.custom_text.textChanged.connect(self._emit_changed)
        mgrid.addWidget(self.custom_text, 3, 1)
        txt_lay.addLayout(mgrid)

        tstyle = QGridLayout()
        tstyle.setHorizontalSpacing(10)
        tstyle.setVerticalSpacing(6)
        tstyle.addWidget(make_label("Font", "muted"), 0, 0)
        self.text_font = configure_combo(QComboBox())
        for lbl, val in FONT_CHOICES:
            self.text_font.addItem(lbl, val)
        self.text_font.currentIndexChanged.connect(self._emit_changed)
        tstyle.addWidget(self.text_font, 1, 0)

        tstyle.addWidget(make_label("Size (px)", "muted"), 0, 1)
        self.text_size = QSpinBox()
        self.text_size.setRange(10, 180)
        self.text_size.setSuffix(" px")
        self.text_size.valueChanged.connect(self._emit_changed)
        tstyle.addWidget(self.text_size, 1, 1)

        tstyle.addWidget(make_label("Fill & Stroke", "muted"), 0, 2)
        col_pair = QHBoxLayout()
        col_pair.setSpacing(6)
        self.text_color = ColorSwatchButton("#ffffff")
        self.text_color.color_changed.connect(self._emit_changed)
        self.text_stroke_width = QSpinBox()
        self.text_stroke_width.setRange(0, 16)
        self.text_stroke_width.setSuffix(" px")
        self.text_stroke_width.valueChanged.connect(self._emit_changed)
        self.text_stroke_color = ColorSwatchButton("#000000")
        self.text_stroke_color.color_changed.connect(self._emit_changed)
        col_pair.addWidget(self.text_color)
        col_pair.addWidget(self.text_stroke_width)
        col_pair.addWidget(self.text_stroke_color)
        tstyle.addLayout(col_pair, 1, 2)
        txt_lay.addLayout(tstyle)

        cfont_row = QHBoxLayout()
        cfont_row.setSpacing(8)
        cfont_row.addWidget(make_label("Custom font (.ttf/.otf):", "muted"))
        self.text_custom_font_path = QLineEdit()
        self.text_custom_font_path.setPlaceholderText("Optional when Font = Custom Font File…")
        self.text_custom_font_path.textChanged.connect(self._emit_changed)
        cfont_row.addWidget(self.text_custom_font_path, 1)
        cfont_row.addWidget(make_button("Browse…", self._pick_font))
        txt_lay.addLayout(cfont_row)

        pos_row = QHBoxLayout()
        pos_row.setSpacing(8)
        pos_row.addWidget(make_label("Free text pos:", "muted"))
        self.custom_text_pos = configure_combo(QComboBox())
        for lbl, val in POSITION_CHOICES:
            self.custom_text_pos.addItem(lbl, val)
        self.custom_text_pos.currentIndexChanged.connect(self._emit_changed)
        pos_row.addWidget(self.custom_text_pos)
        self.custom_text_x_pct = self._pct_spin()
        self.custom_text_y_pct = self._pct_spin()
        pos_row.addWidget(make_label("X:", "muted"))
        pos_row.addWidget(self.custom_text_x_pct)
        pos_row.addWidget(make_label("Y:", "muted"))
        pos_row.addWidget(self.custom_text_y_pct)
        pos_row.addWidget(make_label("Time (s):", "muted"))
        self.text_start_sec = self._dbl_spin(0.0, 3600.0, 0.25, " s")
        self.text_end_sec = self._dbl_spin(0.0, 3600.0, 0.25, " s")
        pos_row.addWidget(self.text_start_sec)
        pos_row.addWidget(self.text_end_sec)
        txt_lay.addLayout(pos_row)

        tbox_row = QHBoxLayout()
        tbox_row.setSpacing(8)
        row_tbox, self.text_box_enabled = make_switch_row("Text background box")
        self.text_box_enabled.toggled.connect(self._emit_changed)
        tbox_row.addWidget(row_tbox)
        self.text_box_color = ColorSwatchButton("#000000")
        self.text_box_color.color_changed.connect(self._emit_changed)
        tbox_row.addWidget(self.text_box_color)
        tbox_row.addWidget(make_label("Opacity:", "muted"))
        self.text_box_opacity = self._pct_spin()
        tbox_row.addWidget(self.text_box_opacity)
        tbox_row.addStretch()
        txt_lay.addLayout(tbox_row)

        sub_row = QHBoxLayout()
        sub_row.setSpacing(8)
        sub_row.addWidget(make_label("Burn-in subtitles (.srt/.ass/.vtt):", "muted"))
        self.subtitle_file = QLineEdit()
        self.subtitle_file.setPlaceholderText("Optional subtitle file…")
        self.subtitle_file.textChanged.connect(self._emit_changed)
        sub_row.addWidget(self.subtitle_file, 1)
        sub_row.addWidget(make_button("Browse…", self._pick_sub))
        sub_row.addWidget(make_button("Clear", lambda: self.subtitle_file.clear()))
        txt_lay.addLayout(sub_row)
        layout.addWidget(txt_card)

        # 4. Image / GIF Overlay
        ov_card, ov_lay = make_subcard("Image / Logo / Animated GIF Overlay")
        row_ov, self.overlay_enabled = make_switch_row(
            "Overlay a watermark, sticker, or another animated GIF",
            "Supports PNG with transparency and looping GIF stickers.",
        )
        self.overlay_enabled.toggled.connect(self._emit_changed)
        ov_lay.addWidget(row_ov)

        ov_p_row = QHBoxLayout()
        ov_p_row.setSpacing(8)
        self.overlay_path = QLineEdit()
        self.overlay_path.setPlaceholderText("Select overlay PNG, JPG, WebP, or GIF…")
        self.overlay_path.textChanged.connect(self._emit_changed)
        ov_p_row.addWidget(self.overlay_path, 1)
        ov_p_row.addWidget(make_button("Browse…", self._pick_overlay))
        ov_p_row.addWidget(make_button("Clear", lambda: self.overlay_path.clear()))
        ov_lay.addLayout(ov_p_row)

        ov_grid = QGridLayout()
        ov_grid.setHorizontalSpacing(10)
        ov_grid.setVerticalSpacing(6)
        ov_grid.addWidget(make_label("Position", "muted"), 0, 0)
        self.overlay_pos = configure_combo(QComboBox())
        for lbl, val in POSITION_CHOICES:
            self.overlay_pos.addItem(lbl, val)
        self.overlay_pos.currentIndexChanged.connect(self._emit_changed)
        ov_grid.addWidget(self.overlay_pos, 1, 0)

        self.overlay_x_pct = self._pct_spin()
        self.overlay_y_pct = self._pct_spin()
        self.overlay_scale_pct = QSpinBox()
        self.overlay_scale_pct.setRange(2, 200)
        self.overlay_scale_pct.setSuffix("%")
        self.overlay_scale_pct.valueChanged.connect(self._emit_changed)
        self.overlay_opacity = self._pct_spin()
        self.overlay_start_sec = self._dbl_spin(0.0, 3600.0, 0.25, " s")
        self.overlay_end_sec = self._dbl_spin(0.0, 3600.0, 0.25, " s")

        for col_i, (lbl, w) in enumerate((
            ("X %", self.overlay_x_pct),
            ("Y %", self.overlay_y_pct),
            ("Scale %", self.overlay_scale_pct),
            ("Opacity %", self.overlay_opacity),
            ("Start (s)", self.overlay_start_sec),
            ("End (s)", self.overlay_end_sec),
        ), start=1):
            ov_grid.addWidget(make_label(lbl, "muted"), 0, col_i)
            ov_grid.addWidget(w, 1, col_i)
        ov_lay.addLayout(ov_grid)
        layout.addWidget(ov_card)

        # 5. Censor / Privacy Region
        cen_card, cen_lay = make_subcard("Censor / Privacy Region (Pixelate, Blur, or Redact)")
        row_cen, self.censor_enabled = make_switch_row(
            "Censor a rectangular region",
            "Blur, pixelate, or cover faces, usernames, or sensitive areas.",
        )
        self.censor_enabled.toggled.connect(self._emit_changed)
        cen_lay.addWidget(row_cen)

        cen_grid = QGridLayout()
        cen_grid.setHorizontalSpacing(8)
        cen_grid.setVerticalSpacing(6)

        cen_grid.addWidget(make_label("Style", "muted"), 0, 0)
        self.censor_mode = configure_combo(QComboBox())
        for lbl, val in CENSOR_MODE_CHOICES:
            self.censor_mode.addItem(lbl, val)
        self.censor_mode.currentIndexChanged.connect(self._emit_changed)
        cen_grid.addWidget(self.censor_mode, 1, 0)

        cen_grid.addWidget(make_label("Box color", "muted"), 0, 1)
        self.censor_color = ColorSwatchButton("#000000")
        self.censor_color.color_changed.connect(self._emit_changed)
        cen_grid.addWidget(self.censor_color, 1, 1)

        cen_grid.addWidget(make_label("Strength", "muted"), 0, 2)
        self.censor_strength = QSpinBox()
        self.censor_strength.setRange(4, 48)
        self.censor_strength.valueChanged.connect(self._emit_changed)
        cen_grid.addWidget(self.censor_strength, 1, 2)

        self.censor_x_pct = self._pct_spin()
        self.censor_y_pct = self._pct_spin()
        self.censor_w_pct = self._pct_spin()
        self.censor_h_pct = self._pct_spin()
        self.censor_start_sec = self._dbl_spin(0.0, 3600.0, 0.25, " s")
        self.censor_end_sec = self._dbl_spin(0.0, 3600.0, 0.25, " s")

        for col_i, (lbl, w) in enumerate((
            ("X %", self.censor_x_pct),
            ("Y %", self.censor_y_pct),
            ("Width %", self.censor_w_pct),
            ("Height %", self.censor_h_pct),
            ("Start (s)", self.censor_start_sec),
            ("End (s)", self.censor_end_sec),
        )):
            cen_grid.addWidget(make_label(lbl, "muted"), 2, col_i)
            cen_grid.addWidget(w, 3, col_i)
        cen_lay.addLayout(cen_grid)
        layout.addWidget(cen_card)
        layout.addStretch()

        for lbl, card in (
            ("Colors & Filters", fx_card),
            ("Transparency", tr_card),
            ("Text & Memes", txt_card),
            ("Overlay", ov_card),
            ("Censor", cen_card),
        ):
            jump_bar.addWidget(make_button(lbl, lambda _=False, w=card: self.scroll.ensureWidgetVisible(w), "chip"))
        jump_bar.addStretch()
        outer.addLayout(jump_bar)
        outer.addWidget(scroll, 1)

    def _dbl_spin(self, mn: float, mx: float, step: float, suffix: str = "") -> QDoubleSpinBox:
        sp = QDoubleSpinBox()
        sp.setRange(mn, mx)
        sp.setSingleStep(step)
        sp.setDecimals(2)
        if suffix:
            sp.setSuffix(suffix)
        sp.valueChanged.connect(self._emit_changed)
        return sp

    def _pct_spin(self) -> QSpinBox:
        sp = QSpinBox()
        sp.setRange(0, 100)
        sp.setSuffix("%")
        sp.valueChanged.connect(self._emit_changed)
        return sp

    def _emit_changed(self, *_args) -> None:
        if not self._loading:
            self.changed.emit()

    def _reset_colors(self) -> None:
        self._loading = True
        try:
            self.brightness.setValue(0.0)
            self.contrast.setValue(1.0)
            self.saturation.setValue(1.0)
            self.gamma.setValue(1.0)
            self.hue_deg.setValue(0)
            self.color_filter.setCurrentIndex(0)
        finally:
            self._loading = False
        self._emit_changed()

    def _pick_font(self) -> None:
        p, _ = QFileDialog.getOpenFileName(self, "Select Font File", "", "Font Files (*.ttf *.otf *.ttc);;All Files (*)")
        if p:
            self.text_custom_font_path.setText(p)
            self.text_font.setCurrentIndex(max(0, self.text_font.findData("custom")))

    def _pick_sub(self) -> None:
        p, _ = QFileDialog.getOpenFileName(self, "Select Subtitle File", "", "Subtitles (*.srt *.ass *.ssa *.vtt);;All Files (*)")
        if p:
            self.subtitle_file.setText(p)

    def _pick_overlay(self) -> None:
        p, _ = QFileDialog.getOpenFileName(self, "Select Overlay Image or GIF", "", "Images & GIFs (*.png *.gif *.webp *.jpg *.jpeg);;All Files (*)")
        if p:
            self.overlay_path.setText(p)
            self.overlay_enabled.setChecked(True)

    def load_options(self, opts: GifOptions) -> None:
        self._loading = True
        try:
            self.brightness.setValue(float(opts.brightness))
            self.contrast.setValue(float(opts.contrast))
            self.saturation.setValue(float(opts.saturation))
            self.gamma.setValue(float(opts.gamma))
            self.hue_deg.setValue(int(opts.hue_deg))
            self.color_filter.setCurrentIndex(max(0, self.color_filter.findData(opts.color_filter)))
            self.sharpen.setValue(float(opts.sharpen))
            self.blur.setValue(float(opts.blur))
            self.pixelate.setValue(int(opts.pixelate))
            self.denoise.setValue(float(opts.denoise))
            self.grain.setValue(int(opts.grain))
            self.vignette.setValue(float(opts.vignette))
            self.fade_in_sec.setValue(float(opts.fade_in_sec))
            self.fade_out_sec.setValue(float(opts.fade_out_sec))
            self.fade_color.set_color(opts.fade_color)
            self.fading_reflection.setChecked(opts.fading_reflection)
            self.reflection_height_pct.setValue(int(opts.reflection_height_pct))

            self.colorkey_enabled.setChecked(opts.colorkey_enabled)
            self.colorkey_color.set_color(opts.colorkey_color)
            self.colorkey_similarity.setValue(float(opts.colorkey_similarity))
            self.colorkey_blend.setValue(float(opts.colorkey_blend))
            self.bg_matte_enabled.setChecked(opts.bg_matte_enabled)
            self.bg_matte_color.set_color(opts.bg_matte_color)

            self.meme_top_text.setText(opts.meme_top_text)
            self.meme_bottom_text.setText(opts.meme_bottom_text)
            self.meme_all_caps.setChecked(opts.meme_all_caps)
            self.custom_text.setText(opts.custom_text)
            self.custom_text_pos.setCurrentIndex(max(0, self.custom_text_pos.findData(opts.custom_text_pos)))
            self.custom_text_x_pct.setValue(int(opts.custom_text_x_pct))
            self.custom_text_y_pct.setValue(int(opts.custom_text_y_pct))
            self.text_start_sec.setValue(float(opts.text_start_sec))
            self.text_end_sec.setValue(float(opts.text_end_sec))
            self.text_font.setCurrentIndex(max(0, self.text_font.findData(opts.text_font)))
            self.text_custom_font_path.setText(opts.text_custom_font_path)
            self.text_size.setValue(int(opts.text_size))
            self.text_color.set_color(opts.text_color)
            self.text_stroke_width.setValue(int(opts.text_stroke_width))
            self.text_stroke_color.set_color(opts.text_stroke_color)
            self.text_box_enabled.setChecked(opts.text_box_enabled)
            self.text_box_color.set_color(opts.text_box_color)
            self.text_box_opacity.setValue(int(opts.text_box_opacity))
            self.subtitle_file.setText(opts.subtitle_file)

            self.overlay_enabled.setChecked(opts.overlay_enabled)
            self.overlay_path.setText(opts.overlay_path)
            self.overlay_pos.setCurrentIndex(max(0, self.overlay_pos.findData(opts.overlay_pos)))
            self.overlay_x_pct.setValue(int(opts.overlay_x_pct))
            self.overlay_y_pct.setValue(int(opts.overlay_y_pct))
            self.overlay_scale_pct.setValue(int(opts.overlay_scale_pct))
            self.overlay_opacity.setValue(int(opts.overlay_opacity))
            self.overlay_start_sec.setValue(float(opts.overlay_start_sec))
            self.overlay_end_sec.setValue(float(opts.overlay_end_sec))

            self.censor_enabled.setChecked(opts.censor_enabled)
            self.censor_mode.setCurrentIndex(max(0, self.censor_mode.findData(opts.censor_mode)))
            self.censor_color.set_color(opts.censor_color)
            self.censor_strength.setValue(int(opts.censor_strength))
            self.censor_x_pct.setValue(int(opts.censor_x_pct))
            self.censor_y_pct.setValue(int(opts.censor_y_pct))
            self.censor_w_pct.setValue(int(opts.censor_w_pct))
            self.censor_h_pct.setValue(int(opts.censor_h_pct))
            self.censor_start_sec.setValue(float(opts.censor_start_sec))
            self.censor_end_sec.setValue(float(opts.censor_end_sec))
        finally:
            self._loading = False

    def save_options(self, opts: GifOptions) -> None:
        opts.brightness = self.brightness.value()
        opts.contrast = self.contrast.value()
        opts.saturation = self.saturation.value()
        opts.gamma = self.gamma.value()
        opts.hue_deg = self.hue_deg.value()
        opts.color_filter = self.color_filter.currentData() or "none"
        opts.sharpen = self.sharpen.value()
        opts.blur = self.blur.value()
        opts.pixelate = self.pixelate.value()
        opts.denoise = self.denoise.value()
        opts.grain = self.grain.value()
        opts.vignette = self.vignette.value()
        opts.fade_in_sec = self.fade_in_sec.value()
        opts.fade_out_sec = self.fade_out_sec.value()
        opts.fade_color = self.fade_color.color()
        opts.fading_reflection = self.fading_reflection.isChecked()
        opts.reflection_height_pct = self.reflection_height_pct.value()

        opts.colorkey_enabled = self.colorkey_enabled.isChecked()
        opts.colorkey_color = self.colorkey_color.color()
        opts.colorkey_similarity = self.colorkey_similarity.value()
        opts.colorkey_blend = self.colorkey_blend.value()
        opts.bg_matte_enabled = self.bg_matte_enabled.isChecked()
        opts.bg_matte_color = self.bg_matte_color.color()

        opts.meme_top_text = self.meme_top_text.text()
        opts.meme_bottom_text = self.meme_bottom_text.text()
        opts.meme_all_caps = self.meme_all_caps.isChecked()
        opts.custom_text = self.custom_text.text()
        opts.custom_text_pos = self.custom_text_pos.currentData() or "bottom_center"
        opts.custom_text_x_pct = self.custom_text_x_pct.value()
        opts.custom_text_y_pct = self.custom_text_y_pct.value()
        opts.text_start_sec = self.text_start_sec.value()
        opts.text_end_sec = self.text_end_sec.value()
        opts.text_font = self.text_font.currentData() or "Impact"
        opts.text_custom_font_path = self.text_custom_font_path.text().strip()
        opts.text_size = self.text_size.value()
        opts.text_color = self.text_color.color()
        opts.text_stroke_width = self.text_stroke_width.value()
        opts.text_stroke_color = self.text_stroke_color.color()
        opts.text_box_enabled = self.text_box_enabled.isChecked()
        opts.text_box_color = self.text_box_color.color()
        opts.text_box_opacity = self.text_box_opacity.value()
        opts.subtitle_file = self.subtitle_file.text().strip()

        opts.overlay_enabled = self.overlay_enabled.isChecked()
        opts.overlay_path = self.overlay_path.text().strip()
        opts.overlay_pos = self.overlay_pos.currentData() or "bottom_right"
        opts.overlay_x_pct = self.overlay_x_pct.value()
        opts.overlay_y_pct = self.overlay_y_pct.value()
        opts.overlay_scale_pct = self.overlay_scale_pct.value()
        opts.overlay_opacity = self.overlay_opacity.value()
        opts.overlay_start_sec = self.overlay_start_sec.value()
        opts.overlay_end_sec = self.overlay_end_sec.value()

        opts.censor_enabled = self.censor_enabled.isChecked()
        opts.censor_mode = self.censor_mode.currentData() or "pixelate"
        opts.censor_color = self.censor_color.color()
        opts.censor_strength = self.censor_strength.value()
        opts.censor_x_pct = self.censor_x_pct.value()
        opts.censor_y_pct = self.censor_y_pct.value()
        opts.censor_w_pct = self.censor_w_pct.value()
        opts.censor_h_pct = self.censor_h_pct.value()
        opts.censor_start_sec = self.censor_start_sec.value()
        opts.censor_end_sec = self.censor_end_sec.value()
