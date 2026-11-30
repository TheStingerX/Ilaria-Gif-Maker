"""Advanced Page 2: GIF Palette, Dithering, Lossy Optimization & Modern Codecs."""
from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QComboBox, QGridLayout, QHBoxLayout, QSpinBox, QWidget

from options_model import (
    DITHER_CHOICES,
    GifOptions,
    PALETTE_MODE_CHOICES,
    VIDEO_CODEC_CHOICES,
    WEBP_PRESET_CHOICES,
)
from theme import configure_combo, make_button, make_label, make_scroll_tab, make_subcard, make_switch_row


class PaletteOptimizeTab(QWidget):
    changed = Signal()

    def __init__(self, compact: bool = False, parent=None):
        super().__init__(parent)
        self._loading = False

        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll, _content, layout = make_scroll_tab(compact)
        outer.addWidget(scroll)

        # --- GIF Palette & Dithering ---
        pal_card, pal_lay = make_subcard("GIF Color Palette & Dithering Engine")
        pgrid = QGridLayout()
        pgrid.setHorizontalSpacing(12)
        pgrid.setVerticalSpacing(8)
        pgrid.setColumnStretch(0, 1)
        pgrid.setColumnStretch(1, 1)

        pgrid.addWidget(make_label("Palette strategy", "muted"), 0, 0)
        self.palette_mode = configure_combo(QComboBox())
        for lbl, val in PALETTE_MODE_CHOICES:
            self.palette_mode.addItem(lbl, val)
        self.palette_mode.currentIndexChanged.connect(self._emit_changed)
        pgrid.addWidget(self.palette_mode, 1, 0)

        pgrid.addWidget(make_label("Max colors (2–256)", "muted"), 0, 1)
        self.max_colors = QSpinBox()
        self.max_colors.setRange(2, 256)
        self.max_colors.valueChanged.connect(self._emit_changed)
        pgrid.addWidget(self.max_colors, 1, 1)

        pgrid.addWidget(make_label("Dithering algorithm", "muted"), 2, 0)
        self.dither = configure_combo(QComboBox())
        for lbl, val in DITHER_CHOICES:
            self.dither.addItem(lbl, val)
        self.dither.currentIndexChanged.connect(self._emit_changed)
        pgrid.addWidget(self.dither, 3, 0)

        pgrid.addWidget(make_label("Bayer scale (0–5, when Bayer active)", "muted"), 2, 1)
        self.bayer_scale = QSpinBox()
        self.bayer_scale.setRange(0, 5)
        self.bayer_scale.valueChanged.connect(self._emit_changed)
        pgrid.addWidget(self.bayer_scale, 3, 1)

        pgrid.addWidget(make_label("Frame diff compression", "muted"), 4, 0)
        self.diff_mode = configure_combo(QComboBox())
        self.diff_mode.addItem("Rectangle Diff (Smaller GIF)", "rectangle")
        self.diff_mode.addItem("Full Frame Replace", "none")
        self.diff_mode.currentIndexChanged.connect(self._emit_changed)
        pgrid.addWidget(self.diff_mode, 5, 0)

        pgrid.addWidget(make_label("Alpha cutoff threshold (0–255)", "muted"), 4, 1)
        self.alpha_threshold = QSpinBox()
        self.alpha_threshold.setRange(0, 255)
        self.alpha_threshold.valueChanged.connect(self._emit_changed)
        pgrid.addWidget(self.alpha_threshold, 5, 1)
        pal_lay.addLayout(pgrid)

        c_chips = QHBoxLayout()
        c_chips.setSpacing(6)
        c_chips.addWidget(make_label("Colors:", "muted"))
        for cval in (16, 32, 64, 128, 192, 256):
            c_chips.addWidget(make_button(str(cval), lambda _=False, c=cval: self.max_colors.setValue(c), "chip"))
        c_chips.addStretch()
        pal_lay.addLayout(c_chips)

        row_res_t, self.reserve_transparent = make_switch_row(
            "Reserve palette slot for transparency",
            "Opaque videos automatically use fast rgb24 (256 full colors) unless transparency effects are active.",
        )
        self.reserve_transparent.toggled.connect(self._emit_changed)
        pal_lay.addWidget(row_res_t)
        layout.addWidget(pal_card)

        # --- GIF Lossy & Frame Deduplication ---
        opt_card, opt_lay = make_subcard("GIF Lossy Optimization & Frame Cleanup")
        ogrid = QGridLayout()
        ogrid.setHorizontalSpacing(12)
        ogrid.setVerticalSpacing(8)
        ogrid.setColumnStretch(0, 1)
        ogrid.setColumnStretch(1, 1)

        ogrid.addWidget(make_label("Lossy compression (0=lossless, 30–200=smaller)", "muted"), 0, 0)
        self.lossy_level = QSpinBox()
        self.lossy_level.setRange(0, 200)
        self.lossy_level.setSpecialValueText("0 (Lossless)")
        self.lossy_level.valueChanged.connect(self._emit_changed)
        ogrid.addWidget(self.lossy_level, 1, 0)

        ogrid.addWidget(make_label("Gifsicle optimization level (if installed)", "muted"), 0, 1)
        self.gifsicle_opt_level = QSpinBox()
        self.gifsicle_opt_level.setRange(0, 3)
        self.gifsicle_opt_level.setSpecialValueText("Off (Fastest)")
        self.gifsicle_opt_level.setPrefix("-O")
        self.gifsicle_opt_level.valueChanged.connect(self._emit_changed)
        ogrid.addWidget(self.gifsicle_opt_level, 1, 1)
        opt_lay.addLayout(ogrid)

        for title, sub, attr in (
            ("Deduplicate near-static frames (mpdecimate)", "Drops visually identical consecutive frames to shrink screencasts.", "dedup_frames"),
            ("Strip container metadata (-map_metadata -1)", "Removes source encoder comments & tags from output files.", "strip_metadata"),
        ):
            row, sw = make_switch_row(title, sub)
            sw.toggled.connect(self._emit_changed)
            setattr(self, attr, sw)
            opt_lay.addWidget(row)
        layout.addWidget(opt_card)

        # --- WebP, APNG, AVIF, MP4/WebM ---
        mod_card, mod_lay = make_subcard("Animated WebP, APNG, AVIF & Video Export Settings")
        mgrid = QGridLayout()
        mgrid.setHorizontalSpacing(10)
        mgrid.setVerticalSpacing(6)

        mgrid.addWidget(make_label("WebP Quality", "muted"), 0, 0)
        self.webp_quality = QSpinBox()
        self.webp_quality.setRange(1, 100)
        self.webp_quality.valueChanged.connect(self._emit_changed)
        mgrid.addWidget(self.webp_quality, 1, 0)

        mgrid.addWidget(make_label("WebP Compression (0–6)", "muted"), 0, 1)
        self.webp_compression = QSpinBox()
        self.webp_compression.setRange(0, 6)
        self.webp_compression.valueChanged.connect(self._emit_changed)
        mgrid.addWidget(self.webp_compression, 1, 1)

        mgrid.addWidget(make_label("WebP Preset", "muted"), 0, 2)
        self.webp_preset = configure_combo(QComboBox())
        for lbl, val in WEBP_PRESET_CHOICES:
            self.webp_preset.addItem(lbl, val)
        self.webp_preset.currentIndexChanged.connect(self._emit_changed)
        mgrid.addWidget(self.webp_preset, 1, 2)

        mgrid.addWidget(make_label("APNG Filter Predictor", "muted"), 2, 0)
        self.apng_pred = configure_combo(QComboBox())
        for val in ("mixed", "paeth", "avg", "sub", "up", "none"):
            self.apng_pred.addItem(val.title(), val)
        self.apng_pred.currentIndexChanged.connect(self._emit_changed)
        mgrid.addWidget(self.apng_pred, 3, 0)

        mgrid.addWidget(make_label("AVIF CRF (0–63)", "muted"), 2, 1)
        self.avif_crf = QSpinBox()
        self.avif_crf.setRange(0, 63)
        self.avif_crf.valueChanged.connect(self._emit_changed)
        mgrid.addWidget(self.avif_crf, 3, 1)

        mgrid.addWidget(make_label("AVIF Speed (0–8)", "muted"), 2, 2)
        self.avif_speed = QSpinBox()
        self.avif_speed.setRange(0, 8)
        self.avif_speed.valueChanged.connect(self._emit_changed)
        mgrid.addWidget(self.avif_speed, 3, 2)

        mgrid.addWidget(make_label("MP4 Codec", "muted"), 4, 0)
        self.video_codec = configure_combo(QComboBox())
        for lbl, val in VIDEO_CODEC_CHOICES:
            self.video_codec.addItem(lbl, val)
        self.video_codec.currentIndexChanged.connect(self._emit_changed)
        mgrid.addWidget(self.video_codec, 5, 0)

        mgrid.addWidget(make_label("MP4 / WebM CRF", "muted"), 4, 1)
        self.video_crf = QSpinBox()
        self.video_crf.setRange(0, 51)
        self.video_crf.valueChanged.connect(self._emit_changed)
        mgrid.addWidget(self.video_crf, 5, 1)
        mod_lay.addLayout(mgrid)

        row_wl, self.webp_lossless = make_switch_row("Lossless WebP encoding")
        row_vm, self.video_mute = make_switch_row("Mute audio when exporting MP4 / WebM")
        self.webp_lossless.toggled.connect(self._emit_changed)
        self.video_mute.toggled.connect(self._emit_changed)
        mod_lay.addWidget(row_wl)
        mod_lay.addWidget(row_vm)
        layout.addWidget(mod_card)
        layout.addStretch()

    def _emit_changed(self, *_args) -> None:
        if not self._loading:
            self.changed.emit()

    def load_options(self, opts: GifOptions) -> None:
        self._loading = True
        try:
            self.palette_mode.setCurrentIndex(max(0, self.palette_mode.findData(opts.palette_mode)))
            self.max_colors.setValue(int(opts.max_colors))
            self.dither.setCurrentIndex(max(0, self.dither.findData(opts.dither)))
            self.bayer_scale.setValue(int(opts.bayer_scale))
            self.diff_mode.setCurrentIndex(max(0, self.diff_mode.findData(opts.diff_mode)))
            self.alpha_threshold.setValue(int(opts.alpha_threshold))
            self.reserve_transparent.setChecked(opts.reserve_transparent)

            self.lossy_level.setValue(int(opts.lossy_level))
            self.gifsicle_opt_level.setValue(int(opts.gifsicle_opt_level))
            self.dedup_frames.setChecked(opts.dedup_frames)
            self.strip_metadata.setChecked(opts.strip_metadata)

            self.webp_lossless.setChecked(opts.webp_lossless)
            self.webp_quality.setValue(int(opts.webp_quality))
            self.webp_compression.setValue(int(opts.webp_compression))
            self.webp_preset.setCurrentIndex(max(0, self.webp_preset.findData(opts.webp_preset)))
            self.apng_pred.setCurrentIndex(max(0, self.apng_pred.findData(opts.apng_pred)))
            self.avif_crf.setValue(int(opts.avif_crf))
            self.avif_speed.setValue(int(opts.avif_speed))
            self.video_codec.setCurrentIndex(max(0, self.video_codec.findData(opts.video_codec)))
            self.video_crf.setValue(int(opts.video_crf))
            self.video_mute.setChecked(opts.video_mute)
        finally:
            self._loading = False

    def save_options(self, opts: GifOptions) -> None:
        opts.palette_mode = self.palette_mode.currentData() or "two_pass_full"
        opts.max_colors = self.max_colors.value()
        opts.dither = self.dither.currentData() or "sierra2_4a"
        opts.bayer_scale = self.bayer_scale.value()
        opts.diff_mode = self.diff_mode.currentData() or "rectangle"
        opts.alpha_threshold = self.alpha_threshold.value()
        opts.reserve_transparent = self.reserve_transparent.isChecked()

        opts.lossy_level = self.lossy_level.value()
        opts.gifsicle_opt_level = self.gifsicle_opt_level.value()
        opts.dedup_frames = self.dedup_frames.isChecked()
        opts.strip_metadata = self.strip_metadata.isChecked()

        opts.webp_lossless = self.webp_lossless.isChecked()
        opts.webp_quality = self.webp_quality.value()
        opts.webp_compression = self.webp_compression.value()
        opts.webp_preset = self.webp_preset.currentData() or "default"
        opts.apng_pred = self.apng_pred.currentData() or "mixed"
        opts.avif_crf = self.avif_crf.value()
        opts.avif_speed = self.avif_speed.value()
        opts.video_codec = self.video_codec.currentData() or "libx264"
        opts.video_crf = self.video_crf.value()
        opts.video_mute = self.video_mute.isChecked()
