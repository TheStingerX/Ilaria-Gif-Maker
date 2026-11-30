"""Tab 1: Quick Convert — Presets, Output Format, Timeline Trim, FPS/Speed/Loop, and Target File Size."""
from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLineEdit,
    QSpinBox,
    QWidget,
)

from models import format_duration
from options_model import (
    BUILTIN_PRESETS,
    GifOptions,
    MOTION_INTERP_CHOICES,
    OUTPUT_FORMAT_CHOICES,
    PLAYBACK_MODE_CHOICES,
)
from theme import (
    ClickJumpSlider,
    DualRangeSlider,
    configure_combo,
    make_badge,
    make_button,
    make_label,
    make_scroll_tab,
    make_subcard,
    make_switch_row,
    set_badge,
)


class QuickConvertTab(QWidget):
    changed = Signal()
    apply_quick_preset_requested = Signal(str)
    scrub_requested = Signal(float)

    def __init__(self, compact: bool = False, parent=None):
        super().__init__(parent)
        self._loading = False
        self._media_duration = 10.0

        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll, _content, layout = make_scroll_tab(compact)
        outer.addWidget(scroll)

        # --- Quick Preset Bar ---
        pre_card, pre_lay = make_subcard("One-Click Preset Profiles")
        pre_row = QHBoxLayout()
        pre_row.setSpacing(8)
        pre_row.addWidget(make_label("Preset:", "brand"))
        self.quick_preset_combo = configure_combo(QComboBox())
        for name in BUILTIN_PRESETS:
            self.quick_preset_combo.addItem(name, name)
        pre_row.addWidget(self.quick_preset_combo, 1)
        pre_row.addWidget(make_button("Apply", self._apply_quick_preset, "primary"))
        pre_lay.addLayout(pre_row)
        layout.addWidget(pre_card)

        # --- Output Destination & Format ---
        out_card, out_lay = make_subcard("Output Destination & Format")
        dir_row = QHBoxLayout()
        dir_row.setSpacing(8)
        self.output_dir = QLineEdit()
        self.output_dir.setToolTip("Destination folder for converted GIFs and animations")
        self.output_dir.textChanged.connect(self._emit_changed)
        dir_row.addWidget(self.output_dir, 1)
        dir_row.addWidget(make_button("Browse…", self._browse_dir))
        dir_row.addWidget(make_button("Open", self._open_dir))
        out_lay.addLayout(dir_row)

        fmt_grid = QGridLayout()
        fmt_grid.setHorizontalSpacing(12)
        fmt_grid.setVerticalSpacing(6)
        fmt_grid.setColumnStretch(0, 1)
        fmt_grid.setColumnStretch(1, 1)

        fmt_grid.addWidget(make_label("Output format", "muted"), 0, 0)
        self.output_format = configure_combo(QComboBox())
        for lbl, val in OUTPUT_FORMAT_CHOICES:
            self.output_format.addItem(lbl, val)
        self.output_format.currentIndexChanged.connect(self._emit_changed)
        fmt_grid.addWidget(self.output_format, 1, 0)

        row_next, self.save_next_to_source = make_switch_row(
            "Save next to source file",
            "Output in the same folder as each input video instead of Output Folder.",
        )
        self.save_next_to_source.toggled.connect(self._emit_changed)
        fmt_grid.addWidget(row_next, 0, 1, 2, 1)
        out_lay.addLayout(fmt_grid)

        row_open, self.open_folder_after = make_switch_row("Open output folder when batch finishes")
        row_clip, self.copy_output_to_clipboard = make_switch_row(
            "Auto-copy finished GIF to clipboard",
            "Paste the converted GIF directly into Discord, Telegram, or Slack with Ctrl+V.",
        )
        self.open_folder_after.toggled.connect(self._emit_changed)
        self.copy_output_to_clipboard.toggled.connect(self._emit_changed)
        out_lay.addWidget(row_open)
        out_lay.addWidget(row_clip)
        layout.addWidget(out_card)

        # --- Time Trim & Timeline ---
        trim_card, trim_lay = make_subcard("Timeline Trim & Frame Range")
        row_trim, self.trim_enabled = make_switch_row(
            "Enable time trimming (Cut start / end)",
            "Convert only the selected segment of the video or GIF.",
        )
        self.trim_enabled.toggled.connect(self._on_trim_toggled)
        trim_lay.addWidget(row_trim)

        self.range_slider = DualRangeSlider()
        self.range_slider.range_changed.connect(self._on_slider_range_changed)
        self.range_slider.scrubbed.connect(self._on_slider_scrubbed)
        trim_lay.addWidget(self.range_slider)

        trim_grid = QGridLayout()
        trim_grid.setHorizontalSpacing(10)
        trim_grid.setVerticalSpacing(6)

        trim_grid.addWidget(make_label("Start (sec)", "muted"), 0, 0)
        self.start_sec = QDoubleSpinBox()
        self.start_sec.setRange(0.0, 86400.0)
        self.start_sec.setDecimals(2)
        self.start_sec.setSingleStep(0.25)
        self.start_sec.setSuffix(" s")
        self.start_sec.valueChanged.connect(self._on_trim_spin_changed)
        trim_grid.addWidget(self.start_sec, 1, 0)

        trim_grid.addWidget(make_label("End (sec, 0 = full)", "muted"), 0, 1)
        self.end_sec = QDoubleSpinBox()
        self.end_sec.setRange(0.0, 86400.0)
        self.end_sec.setDecimals(2)
        self.end_sec.setSingleStep(0.25)
        self.end_sec.setSuffix(" s")
        self.end_sec.valueChanged.connect(self._on_trim_spin_changed)
        trim_grid.addWidget(self.end_sec, 1, 1)

        trim_grid.addWidget(make_label("Max duration cap", "muted"), 0, 2)
        self.max_duration_sec = QDoubleSpinBox()
        self.max_duration_sec.setRange(0.0, 3600.0)
        self.max_duration_sec.setDecimals(1)
        self.max_duration_sec.setSpecialValueText("No cap")
        self.max_duration_sec.setSuffix(" s")
        self.max_duration_sec.valueChanged.connect(self._emit_changed)
        trim_grid.addWidget(self.max_duration_sec, 1, 2)

        self.trim_dur_badge = make_badge("Full Clip", "badge")
        trim_grid.addWidget(self.trim_dur_badge, 1, 3, alignment=Qt.AlignmentFlag.AlignRight)
        trim_lay.addLayout(trim_grid)

        trim_chips = QHBoxLayout()
        trim_chips.setSpacing(6)
        for lbl, preset in (
            ("Full", "full"),
            ("First 3s", "first3"),
            ("First 5s", "first5"),
            ("First 10s", "first10"),
            ("Middle 5s", "mid5"),
        ):
            trim_chips.addWidget(make_button(lbl, lambda _=False, p=preset: self._apply_trim_chip(p), "chip"))
        trim_chips.addStretch()
        trim_lay.addLayout(trim_chips)

        skip_row = QHBoxLayout()
        skip_row.setSpacing(10)
        skip_row.addWidget(make_label("Skip first frames:", "muted"))
        self.skip_start_frames = QSpinBox()
        self.skip_start_frames.setRange(0, 5000)
        self.skip_start_frames.valueChanged.connect(self._emit_changed)
        skip_row.addWidget(self.skip_start_frames)
        skip_row.addWidget(make_label("Skip last frames:", "muted"))
        self.skip_end_frames = QSpinBox()
        self.skip_end_frames.setRange(0, 5000)
        self.skip_end_frames.valueChanged.connect(self._emit_changed)
        skip_row.addWidget(self.skip_end_frames)
        skip_row.addStretch()
        trim_lay.addLayout(skip_row)
        layout.addWidget(trim_card)

        # --- FPS, Speed, Playback & Loop ---
        play_card, play_lay = make_subcard("Frame Rate (FPS), Speed, Playback & Loop")
        pgrid = QGridLayout()
        pgrid.setHorizontalSpacing(12)
        pgrid.setVerticalSpacing(8)
        pgrid.setColumnStretch(0, 1)
        pgrid.setColumnStretch(1, 1)

        pgrid.addWidget(make_label("FPS mode", "muted"), 0, 0)
        self.fps_mode = configure_combo(QComboBox())
        self.fps_mode.addItem("Custom FPS", "custom")
        self.fps_mode.addItem("Keep Source FPS", "source")
        self.fps_mode.currentIndexChanged.connect(self._on_fps_mode_changed)
        pgrid.addWidget(self.fps_mode, 1, 0)

        pgrid.addWidget(make_label("Target frame rate (FPS)", "muted"), 0, 1)
        self.fps = QDoubleSpinBox()
        self.fps.setRange(1.0, 60.0)
        self.fps.setDecimals(1)
        self.fps.setSingleStep(1.0)
        self.fps.setSuffix(" fps")
        self.fps.valueChanged.connect(self._on_fps_value_changed)
        pgrid.addWidget(self.fps, 1, 1)
        play_lay.addLayout(pgrid)

        fps_chips = QHBoxLayout()
        fps_chips.setSpacing(6)
        fps_chips.addWidget(make_label("Quick FPS:", "muted"))
        self._fps_chips: dict[int, object] = {}
        for val in (10, 12, 15, 20, 24, 30, 50):
            btn = make_button(str(val), lambda _=False, v=val: self._set_fps(v), "chip")
            self._fps_chips[val] = btn
            fps_chips.addWidget(btn)
        fps_chips.addStretch()
        play_lay.addLayout(fps_chips)

        spd_row = QHBoxLayout()
        spd_row.setSpacing(8)
        spd_row.addWidget(make_label("Speed:", "muted"))
        self.speed_slider = ClickJumpSlider()
        self.speed_slider.setRange(25, 500)
        self.speed_slider.valueChanged.connect(self._on_speed_slider)
        spd_row.addWidget(self.speed_slider, 1)
        self.speed_percent = QSpinBox()
        self.speed_percent.setRange(25, 500)
        self.speed_percent.setSuffix("%")
        self.speed_percent.valueChanged.connect(self._on_speed_spin)
        spd_row.addWidget(self.speed_percent)
        self._speed_chips: dict[int, object] = {}
        for lbl, sval in (("0.5×", 50), ("1×", 100), ("1.5×", 150), ("2×", 200), ("4×", 400)):
            sbtn = make_button(lbl, lambda _=False, s=sval: self.speed_percent.setValue(s), "chip")
            self._speed_chips[sval] = sbtn
            spd_row.addWidget(sbtn)
        play_lay.addLayout(spd_row)

        mgrid = QGridLayout()
        mgrid.setHorizontalSpacing(12)
        mgrid.setVerticalSpacing(8)
        mgrid.setColumnStretch(0, 1)
        mgrid.setColumnStretch(1, 1)

        mgrid.addWidget(make_label("Playback direction / loop style", "muted"), 0, 0)
        self.playback_mode = configure_combo(QComboBox())
        for lbl, val in PLAYBACK_MODE_CHOICES:
            self.playback_mode.addItem(lbl, val)
        self.playback_mode.currentIndexChanged.connect(self._emit_changed)
        mgrid.addWidget(self.playback_mode, 1, 0)

        mgrid.addWidget(make_label("Motion interpolation", "muted"), 0, 1)
        self.motion_interp = configure_combo(QComboBox())
        for lbl, val in MOTION_INTERP_CHOICES:
            self.motion_interp.addItem(lbl, val)
        self.motion_interp.currentIndexChanged.connect(self._emit_changed)
        mgrid.addWidget(self.motion_interp, 1, 1)

        mgrid.addWidget(make_label("Loop count (0 = infinite)", "muted"), 2, 0)
        self.loop_count = QSpinBox()
        self.loop_count.setRange(0, 1000)
        self.loop_count.setSpecialValueText("0 (Infinite)")
        self.loop_count.valueChanged.connect(self._emit_changed)
        mgrid.addWidget(self.loop_count, 3, 0)

        mgrid.addWidget(make_label("Pause on last frame (ms)", "muted"), 2, 1)
        self.end_pause_ms = QSpinBox()
        self.end_pause_ms.setRange(0, 10000)
        self.end_pause_ms.setSingleStep(100)
        self.end_pause_ms.setSuffix(" ms")
        self.end_pause_ms.valueChanged.connect(self._emit_changed)
        mgrid.addWidget(self.end_pause_ms, 3, 1)

        mgrid.addWidget(make_label("Seamless loop crossfade (s)", "muted"), 4, 0)
        self.seamless_crossfade_sec = QDoubleSpinBox()
        self.seamless_crossfade_sec.setRange(0.15, 3.0)
        self.seamless_crossfade_sec.setSingleStep(0.1)
        self.seamless_crossfade_sec.setSuffix(" s")
        self.seamless_crossfade_sec.valueChanged.connect(self._emit_changed)
        mgrid.addWidget(self.seamless_crossfade_sec, 5, 0)

        mgrid.addWidget(make_label("Drop every Nth frame (Ezgif)", "muted"), 4, 1)
        self.drop_nth_frame = configure_combo(QComboBox())
        for lbl, val in (
            ("Off (Keep all frames)", 0),
            ("Drop every 2nd frame (50%)", 2),
            ("Drop every 3rd frame", 3),
            ("Drop every 4th frame", 4),
            ("Drop every 5th frame", 5),
        ):
            self.drop_nth_frame.addItem(lbl, val)
        self.drop_nth_frame.currentIndexChanged.connect(self._emit_changed)
        mgrid.addWidget(self.drop_nth_frame, 5, 1)
        play_lay.addLayout(mgrid)

        row_keep_t, self.drop_nth_preserve_timing = make_switch_row(
            "Preserve timing when dropping frames",
            "Extend remaining frame delays so playback speed stays identical (recommended).",
        )
        self.drop_nth_preserve_timing.toggled.connect(self._emit_changed)
        play_lay.addWidget(row_keep_t)
        layout.addWidget(play_card)

        # --- Target File Size Auto-Optimizer ---
        size_card, size_lay = make_subcard("Target File Size Auto-Optimizer")
        row_tgt, self.target_size_enabled = make_switch_row(
            "Auto-fit GIF under target size limit",
            "Automatically optimizes colors, lossy compression, FPS, and width until output fits.",
        )
        self.target_size_enabled.toggled.connect(self._on_target_toggled)
        size_lay.addWidget(row_tgt)

        tgt_row = QHBoxLayout()
        tgt_row.setSpacing(8)
        tgt_row.addWidget(make_label("Max size:", "muted"))
        self.target_size_mb = QDoubleSpinBox()
        self.target_size_mb.setRange(0.2, 100.0)
        self.target_size_mb.setDecimals(1)
        self.target_size_mb.setSingleStep(0.5)
        self.target_size_mb.setSuffix(" MB")
        self.target_size_mb.valueChanged.connect(self._emit_changed)
        tgt_row.addWidget(self.target_size_mb)
        for lbl, mb in (("2 MB", 2.0), ("8 MB Discord", 7.8), ("10 MB Nitro", 9.8), ("15 MB X", 14.5)):
            tgt_row.addWidget(make_button(lbl, lambda _=False, v=mb: self._set_target_mb(v), "chip"))
        tgt_row.addStretch()
        size_lay.addLayout(tgt_row)
        layout.addWidget(size_card)
        layout.addStretch()

    def _emit_changed(self, *_args) -> None:
        if not self._loading:
            self.changed.emit()

    def _apply_quick_preset(self) -> None:
        name = self.quick_preset_combo.currentData()
        if name:
            self.apply_quick_preset_requested.emit(name)

    def _browse_dir(self) -> None:
        chosen = QFileDialog.getExistingDirectory(self, "Select Output Folder", self.output_dir.text().strip())
        if chosen:
            self.output_dir.setText(chosen)

    def _open_dir(self) -> None:
        path = Path(self.output_dir.text().strip() or ".")
        path.mkdir(parents=True, exist_ok=True)
        if os.name == "nt":
            os.startfile(str(path))
        else:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def set_media_duration(self, duration_sec: float) -> None:
        dur = max(0.2, float(duration_sec or 0.0))
        self._media_duration = dur
        self._sync_trim_badge_and_slider()

    def _sync_trim_badge_and_slider(self) -> None:
        dur = max(0.2, self._media_duration)
        s = max(0.0, self.start_sec.value())
        e = self.end_sec.value()
        eff_e = dur if e <= 0.0 else min(dur, e)
        if self.trim_enabled.isChecked() and eff_e > s:
            set_badge(self.trim_dur_badge, f"{eff_e - s:.2f}s selected", "badgeOk")
        else:
            set_badge(self.trim_dur_badge, f"Full ({format_duration(dur)})", "badge")
        self.range_slider.blockSignals(True)
        try:
            self.range_slider.set_range_frac(min(0.99, s / dur), min(1.0, eff_e / dur), emit=False)
        finally:
            self.range_slider.blockSignals(False)

    def _on_trim_toggled(self, checked: bool) -> None:
        self.range_slider.setEnabled(checked)
        self.start_sec.setEnabled(checked)
        self.end_sec.setEnabled(checked)
        self._sync_trim_badge_and_slider()
        self._emit_changed()

    def _on_slider_range_changed(self, s_frac: float, e_frac: float) -> None:
        dur = max(0.2, self._media_duration)
        self._loading = True
        try:
            self.trim_enabled.setChecked(True)
            self.start_sec.setValue(round(s_frac * dur, 2))
            self.end_sec.setValue(round(e_frac * dur, 2))
        finally:
            self._loading = False
        self._sync_trim_badge_and_slider()
        self._emit_changed()

    def _on_slider_scrubbed(self, frac: float) -> None:
        self.scrub_requested.emit(max(0.0, frac * self._media_duration))

    def _on_trim_spin_changed(self) -> None:
        self._sync_trim_badge_and_slider()
        self._emit_changed()

    def _apply_trim_chip(self, preset: str) -> None:
        dur = max(0.5, self._media_duration)
        if preset == "full":
            self.trim_enabled.setChecked(False)
            self.start_sec.setValue(0.0)
            self.end_sec.setValue(0.0)
            return
        self.trim_enabled.setChecked(True)
        if preset == "first3":
            self.start_sec.setValue(0.0)
            self.end_sec.setValue(min(dur, 3.0))
        elif preset == "first5":
            self.start_sec.setValue(0.0)
            self.end_sec.setValue(min(dur, 5.0))
        elif preset == "first10":
            self.start_sec.setValue(0.0)
            self.end_sec.setValue(min(dur, 10.0))
        elif preset == "mid5":
            span = min(dur, 5.0)
            s = max(0.0, (dur - span) / 2.0)
            self.start_sec.setValue(round(s, 2))
            self.end_sec.setValue(round(s + span, 2))

    def _sync_fps_chips(self) -> None:
        is_custom = (self.fps_mode.currentData() or "custom") == "custom"
        cur = round(self.fps.value(), 2)
        for val, btn in self._fps_chips.items():
            active = is_custom and abs(cur - float(val)) < 0.05
            btn.setProperty("active", "true" if active else "false")
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def _sync_speed_chips(self) -> None:
        cur = self.speed_percent.value()
        for val, btn in self._speed_chips.items():
            btn.setProperty("active", "true" if cur == val else "false")
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def _on_fps_mode_changed(self) -> None:
        self.fps.setEnabled((self.fps_mode.currentData() or "custom") == "custom")
        self._sync_fps_chips()
        self._emit_changed()

    def _on_fps_value_changed(self) -> None:
        self._sync_fps_chips()
        self._emit_changed()

    def _set_fps(self, val: int) -> None:
        self.fps_mode.setCurrentIndex(max(0, self.fps_mode.findData("custom")))
        self.fps.setValue(float(val))
        self._sync_fps_chips()

    def _on_speed_slider(self, val: int) -> None:
        if self.speed_percent.value() != val:
            self.speed_percent.setValue(val)

    def _on_speed_spin(self, val: int) -> None:
        if self.speed_slider.value() != val:
            self.speed_slider.blockSignals(True)
            self.speed_slider.setValue(val)
            self.speed_slider.blockSignals(False)
        self._sync_speed_chips()
        self._emit_changed()

    def _on_target_toggled(self, checked: bool) -> None:
        self.target_size_mb.setEnabled(checked)
        self._emit_changed()

    def _set_target_mb(self, val: float) -> None:
        self.target_size_enabled.setChecked(True)
        self.target_size_mb.setValue(val)

    def load_options(self, opts: GifOptions) -> None:
        self._loading = True
        try:
            self.output_dir.setText(opts.output_dir)
            self.save_next_to_source.setChecked(opts.save_next_to_source)
            self.output_format.setCurrentIndex(max(0, self.output_format.findData(opts.output_format)))
            self.open_folder_after.setChecked(opts.open_folder_after)
            self.copy_output_to_clipboard.setChecked(opts.copy_output_to_clipboard)

            self.trim_enabled.setChecked(opts.trim_enabled)
            self.start_sec.setValue(float(opts.start_sec))
            self.end_sec.setValue(float(opts.end_sec))
            self.max_duration_sec.setValue(float(opts.max_duration_sec))
            self.skip_start_frames.setValue(int(opts.skip_start_frames))
            self.skip_end_frames.setValue(int(opts.skip_end_frames))
            self.range_slider.setEnabled(opts.trim_enabled)
            self.start_sec.setEnabled(opts.trim_enabled)
            self.end_sec.setEnabled(opts.trim_enabled)
            self._sync_trim_badge_and_slider()

            self.fps_mode.setCurrentIndex(max(0, self.fps_mode.findData(opts.fps_mode)))
            self.fps.setValue(float(opts.fps))
            self.fps.setEnabled(opts.fps_mode == "custom")
            self.speed_percent.setValue(int(opts.speed_percent))
            self.speed_slider.setValue(int(opts.speed_percent))
            self._sync_fps_chips()
            self._sync_speed_chips()
            self.playback_mode.setCurrentIndex(max(0, self.playback_mode.findData(opts.playback_mode)))
            self.motion_interp.setCurrentIndex(max(0, self.motion_interp.findData(opts.motion_interp)))
            self.loop_count.setValue(int(opts.loop_count))
            self.end_pause_ms.setValue(int(opts.end_pause_ms))
            self.seamless_crossfade_sec.setValue(float(opts.seamless_crossfade_sec))
            self.drop_nth_frame.setCurrentIndex(max(0, self.drop_nth_frame.findData(int(opts.drop_nth_frame))))
            self.drop_nth_preserve_timing.setChecked(opts.drop_nth_preserve_timing)

            self.target_size_enabled.setChecked(opts.target_size_enabled)
            self.target_size_mb.setValue(float(opts.target_size_mb))
            self.target_size_mb.setEnabled(opts.target_size_enabled)
        finally:
            self._loading = False

    def save_options(self, opts: GifOptions) -> None:
        opts.output_dir = self.output_dir.text().strip()
        opts.save_next_to_source = self.save_next_to_source.isChecked()
        opts.output_format = self.output_format.currentData() or "gif"
        opts.open_folder_after = self.open_folder_after.isChecked()
        opts.copy_output_to_clipboard = self.copy_output_to_clipboard.isChecked()

        opts.trim_enabled = self.trim_enabled.isChecked()
        opts.start_sec = self.start_sec.value()
        opts.end_sec = self.end_sec.value()
        opts.max_duration_sec = self.max_duration_sec.value()
        opts.skip_start_frames = self.skip_start_frames.value()
        opts.skip_end_frames = self.skip_end_frames.value()

        opts.fps_mode = self.fps_mode.currentData() or "custom"
        opts.fps = self.fps.value()
        opts.speed_percent = self.speed_percent.value()
        opts.playback_mode = self.playback_mode.currentData() or "normal"
        opts.motion_interp = self.motion_interp.currentData() or "none"
        opts.loop_count = self.loop_count.value()
        opts.end_pause_ms = self.end_pause_ms.value()
        opts.seamless_crossfade_sec = self.seamless_crossfade_sec.value()
        opts.drop_nth_frame = int(self.drop_nth_frame.currentData() or 0)
        opts.drop_nth_preserve_timing = self.drop_nth_preserve_timing.isChecked()

        opts.target_size_enabled = self.target_size_enabled.isChecked()
        opts.target_size_mb = self.target_size_mb.value()
