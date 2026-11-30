"""Dedicated Compress GIF tab with lossless, HD visually lossless, and size-target presets."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDoubleSpinBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from models import ConversionResult, format_bytes
from theme import (
    ClickJumpSlider,
    configure_combo,
    make_badge,
    make_button,
    make_label,
    make_scroll_tab,
    make_subcard,
    make_switch_row,
    set_badge,
)


DEFAULT_COMPRESS_PRESET = "Visually Lossless HD (720p · 30 fps · Crisp)"

COMPRESS_PRESETS: list[dict[str, Any]] = [
    {
        "name": "Lossless (Zero Quality Loss · Original Res & FPS)",
        "short_title": "Lossless (Zero Loss)",
        "engine_mode": "direct",
        "lossy_level": 0,
        "colors": 256,
        "opt_level": 2,
        "dither": "bayer",
        "drop_nth": 0,
        "dedup": False,
        "strip_metadata": True,
        "max_width": 0,
        "max_fps": 0.0,
        "target_size_mb": 0.0,
        "summary_res": "Original Res · Source FPS",
        "summary_comp": "Lossless (0) · 256 col · -O2",
        "best_for": "Archive / zero pixel loss",
    },
    {
        "name": "Visually Lossless HD (720p · 30 fps · Crisp)",
        "short_title": "Visually Lossless HD",
        "engine_mode": "auto",
        "lossy_level": 12,
        "colors": 256,
        "opt_level": 2,
        "dither": "bayer",
        "drop_nth": 0,
        "dedup": False,
        "strip_metadata": True,
        "max_width": 720,
        "max_fps": 30.0,
        "target_size_mb": 0.0,
        "summary_res": "≤ 720p · ≤ 30 fps",
        "summary_comp": "Lossy 12 · 256 col · Bayer",
        "best_for": "Crisp HD & smooth FPS",
    },
    {
        "name": "Balanced High Quality (640p · 24 fps)",
        "short_title": "Balanced High Quality",
        "engine_mode": "auto",
        "lossy_level": 30,
        "colors": 256,
        "opt_level": 2,
        "dither": "bayer",
        "drop_nth": 0,
        "dedup": False,
        "strip_metadata": True,
        "max_width": 640,
        "max_fps": 24.0,
        "target_size_mb": 0.0,
        "summary_res": "≤ 640p · ≤ 24 fps",
        "summary_comp": "Lossy 30 · 256 col · -O2",
        "best_for": "Everyday sharing",
    },
    {
        "name": "Discord Free (< 8 MB Auto-Fit)",
        "short_title": "Discord Free (< 8 MB)",
        "engine_mode": "auto",
        "lossy_level": 45,
        "colors": 256,
        "opt_level": 2,
        "dither": "bayer",
        "drop_nth": 0,
        "dedup": False,
        "strip_metadata": True,
        "max_width": 640,
        "max_fps": 20.0,
        "target_size_mb": 7.8,
        "summary_res": "≤ 640p · ≤ 20 fps",
        "summary_comp": "Lossy 45+ · ≤ 7.8 MB",
        "best_for": "Standard Discord uploads",
    },
    {
        "name": "Discord Nitro (< 10 MB · Smooth 24 fps)",
        "short_title": "Discord Nitro (< 10 MB)",
        "engine_mode": "auto",
        "lossy_level": 25,
        "colors": 256,
        "opt_level": 2,
        "dither": "bayer",
        "drop_nth": 0,
        "dedup": False,
        "strip_metadata": True,
        "max_width": 720,
        "max_fps": 24.0,
        "target_size_mb": 9.7,
        "summary_res": "≤ 720p · ≤ 24 fps",
        "summary_comp": "Lossy 25+ · ≤ 9.7 MB",
        "best_for": "Crisp Discord / Slack",
    },
    {
        "name": "Compact Web / Chat (< 2 MB)",
        "short_title": "Compact Web (< 2 MB)",
        "engine_mode": "reencode",
        "lossy_level": 70,
        "colors": 128,
        "opt_level": 2,
        "dither": "bayer",
        "drop_nth": 0,
        "dedup": False,
        "strip_metadata": True,
        "max_width": 480,
        "max_fps": 15.0,
        "target_size_mb": 1.9,
        "summary_res": "≤ 480p · ≤ 15 fps",
        "summary_comp": "Lossy 70+ · 128 col · ≤ 1.9 MB",
        "best_for": "Fast web embeds & chat",
    },
    {
        "name": "Extreme Shrink (Smallest File)",
        "short_title": "Extreme Shrink",
        "engine_mode": "reencode",
        "lossy_level": 120,
        "colors": 96,
        "opt_level": 3,
        "dither": "bayer",
        "drop_nth": 2,
        "dedup": True,
        "strip_metadata": True,
        "max_width": 360,
        "max_fps": 12.0,
        "target_size_mb": 0.0,
        "summary_res": "≤ 360p · ≤ 12 fps (Drop 1/2)",
        "summary_comp": "Lossy 120 · 96 col · Dedup",
        "best_for": "Smallest possible file",
    },
]

_PRESET_MAP: dict[str, dict[str, Any]] = {p["name"]: p for p in COMPRESS_PRESETS}


class CompressGifTab(QWidget):
    """Tab dedicated to compressing existing GIFs (or media into compressed GIFs)."""

    compress_selected_requested = Signal(dict)
    compress_all_requested = Signal(dict)
    apply_to_quick_requested = Signal(dict)
    preview_last_requested = Signal(str)

    def __init__(self, compact: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._active_preset: str = DEFAULT_COMPRESS_PRESET
        self._syncing_preset = False
        self._prev_drop_nth = 0
        self._last_output_path: str = ""
        self._last_output_dir: str = ""

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        scroll, _, body = make_scroll_tab(compact=compact)
        root.addWidget(scroll)

        # Header card
        hero_card, hero_lay = make_subcard()
        hero_top = QHBoxLayout()
        hero_top.setSpacing(10)
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        title_col.addWidget(make_label("Compress & Optimize GIFs", "section"))
        title_col.addWidget(
            make_label(
                "Choose a compression preset from the table or grid below, or tune Gifsicle lossy compression, "
                "colors, resolution cap, FPS cap, and target MB budget without ever upscaling.",
                "muted",
                word_wrap=True,
            )
        )
        hero_top.addLayout(title_col, 1)
        self.preset_badge = make_badge("Visually Lossless HD", "badge")
        hero_top.addWidget(self.preset_badge, 0, Qt.AlignmentFlag.AlignTop)
        hero_lay.addLayout(hero_top)
        body.addWidget(hero_card)

        # Preset comparison table card
        preset_card, preset_lay = make_subcard("Compression Presets Table")
        preset_lay.addWidget(
            make_label(
                "Click any row in the table to load its exact lossless, visually-lossless HD, or size-target profile:",
                "muted",
                word_wrap=True,
            )
        )

        self.preset_table = QTableWidget(len(COMPRESS_PRESETS), 4)
        self.preset_table.setHorizontalHeaderLabels(["Preset", "Resolution & FPS Cap", "Compression", "Best For"])
        self.preset_table.verticalHeader().setVisible(False)
        self.preset_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.preset_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.preset_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.preset_table.setAlternatingRowColors(True)
        self.preset_table.setShowGrid(False)
        self.preset_table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.preset_table.setCursor(Qt.CursorShape.PointingHandCursor)
        self.preset_table.setTextElideMode(Qt.TextElideMode.ElideNone)
        self.preset_table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.preset_table.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.preset_table.setStyleSheet(
            """
            QTableWidget {
                background-color: #191c29;
                alternate-background-color: #1e2233;
                border: 1px solid #2d3145;
                border-radius: 10px;
                color: #eef0fa;
                gridline-color: #26293b;
                selection-background-color: #3b345c;
                selection-color: #f4edff;
            }
            QTableWidget::item {
                padding: 6px 10px;
                border-bottom: 1px solid #26293b;
            }
            QHeaderView::section {
                background-color: #1f2334;
                color: #d8caff;
                font-weight: 700;
                padding: 7px 10px;
                border: none;
                border-bottom: 1px solid #2d3044;
            }
            """
        )

        header = self.preset_table.horizontalHeader()
        header.setFixedHeight(34)
        header.setStretchLastSection(True)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)

        for row_idx, preset in enumerate(COMPRESS_PRESETS):
            items = [
                QTableWidgetItem(preset["short_title"]),
                QTableWidgetItem(preset["summary_res"]),
                QTableWidgetItem(preset["summary_comp"]),
                QTableWidgetItem(preset["best_for"]),
            ]
            for col_idx, item in enumerate(items):
                item.setData(Qt.ItemDataRole.UserRole, preset["name"])
                if col_idx == 0:
                    font = item.font()
                    font.setBold(True)
                    item.setFont(font)
                    item.setForeground(QColor("#d8caff"))
                self.preset_table.setItem(row_idx, col_idx, item)
            self.preset_table.setRowHeight(row_idx, 33)

        table_height = 34 + 33 * len(COMPRESS_PRESETS) + 6
        self.preset_table.setFixedHeight(table_height)
        self.preset_table.cellClicked.connect(self._on_table_row_clicked)
        preset_lay.addWidget(self.preset_table)
        body.addWidget(preset_card)

        # Collapsible Advanced Options dropdown bar + container
        adv_hdr = QHBoxLayout()
        adv_hdr.setSpacing(8)
        self.advanced_toggle_btn = QPushButton("▸  Advanced Options")
        self.advanced_toggle_btn.setCheckable(True)
        self.advanced_toggle_btn.setChecked(False)
        self.advanced_toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.advanced_toggle_btn.setStyleSheet(
            """
            QPushButton {
                background-color: #1a1e2e;
                border: 1px solid #30344b;
                border-radius: 10px;
                padding: 9px 14px;
                text-align: left;
                font-weight: 700;
                color: #eef0fa;
            }
            QPushButton:hover {
                border-color: #a592ff;
                background-color: #23283d;
            }
            QPushButton:checked {
                border-color: #7c6ec9;
                background-color: #211f38;
                color: #f4edff;
            }
            """
        )
        self.advanced_summary_badge = make_badge("", "badge")
        adv_hdr.addWidget(self.advanced_toggle_btn, 1)
        adv_hdr.addWidget(self.advanced_summary_badge, 0)
        body.addLayout(adv_hdr)

        self.advanced_content = QWidget()
        self.advanced_content.setObjectName("transparent")
        adv_content_lay = QVBoxLayout(self.advanced_content)
        adv_content_lay.setContentsMargins(0, 0, 0, 0)
        adv_content_lay.setSpacing(10)
        self.advanced_content.setVisible(False)
        self.advanced_content.setMaximumHeight(0)

        self._adv_anim = QPropertyAnimation(self.advanced_content, b"maximumHeight", self)
        self._adv_anim.setDuration(180)
        self._adv_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._adv_anim.finished.connect(self._on_adv_anim_finished)
        self.advanced_toggle_btn.toggled.connect(self._on_advanced_toggled)

        # Compression engine + lossy / palette controls
        comp_card, comp_lay = make_subcard("Gifsicle Lossy, Palette & Frame Optimization")

        eng_row = QHBoxLayout()
        eng_row.setSpacing(10)
        eng_row.addWidget(make_label("Compression Engine", "strong"))
        self.engine_mode = configure_combo(QComboBox())
        self.engine_mode.addItem("Auto (Direct Gifsicle when unchanged, FFmpeg if resized/capped)", "auto")
        self.engine_mode.addItem("Direct Gifsicle Only (Fastest · Preserves Existing Frames)", "direct")
        self.engine_mode.addItem("Full Palette Re-encode (FFmpeg 2-Pass + Gifsicle)", "reencode")
        eng_row.addWidget(self.engine_mode, 1)
        comp_lay.addLayout(eng_row)

        # Lossy level slider + spin + chips
        lossy_head = QHBoxLayout()
        lossy_head.addWidget(make_label("Lossy Compression Level", "strong"))
        lossy_head.addWidget(
            make_label("0 = Lossless · 10-20 = Visually Lossless · 40-80 = Strong · 120+ = Aggressive", "muted"),
            1,
        )
        self.lossy_spin = QSpinBox()
        self.lossy_spin.setRange(0, 200)
        self.lossy_spin.setSpecialValueText("0 (Lossless)")
        self.lossy_spin.setMinimumWidth(120)
        lossy_head.addWidget(self.lossy_spin)
        comp_lay.addLayout(lossy_head)

        self.lossy_slider = ClickJumpSlider()
        self.lossy_slider.setRange(0, 200)
        comp_lay.addWidget(self.lossy_slider)

        lossy_chips_row = QHBoxLayout()
        lossy_chips_row.setSpacing(6)
        self._lossy_chips: dict[int, QPushButton] = {}
        for val, lbl in [
            (0, "0 Lossless"),
            (12, "12 Crisp"),
            (30, "30 Balanced"),
            (50, "50 Medium"),
            (80, "80 High"),
            (120, "120 Max"),
        ]:
            chip = QPushButton(lbl)
            chip.setObjectName("chip")
            chip.setProperty("active", "false")
            chip.setCursor(Qt.CursorShape.PointingHandCursor)
            chip.clicked.connect(lambda _=False, v=val: self.lossy_spin.setValue(v))
            self._lossy_chips[val] = chip
            lossy_chips_row.addWidget(chip)
        lossy_chips_row.addStretch(1)
        comp_lay.addLayout(lossy_chips_row)

        # Colors + Opt level + Dither row
        tune_grid = QGridLayout()
        tune_grid.setSpacing(10)

        tune_grid.addWidget(make_label("Max Colors", "strong"), 0, 0)
        self.colors_spin = QSpinBox()
        self.colors_spin.setRange(2, 256)
        self.colors_spin.setValue(256)
        tune_grid.addWidget(self.colors_spin, 0, 1)

        colors_chips = QHBoxLayout()
        colors_chips.setSpacing(6)
        self._color_chips: dict[int, QPushButton] = {}
        for col in (256, 192, 128, 96, 64, 32):
            chip = QPushButton(str(col))
            chip.setObjectName("chip")
            chip.setProperty("active", "false")
            chip.setCursor(Qt.CursorShape.PointingHandCursor)
            chip.clicked.connect(lambda _=False, c=col: self.colors_spin.setValue(c))
            self._color_chips[col] = chip
            colors_chips.addWidget(chip)
        colors_chips.addStretch(1)
        tune_grid.addLayout(colors_chips, 0, 2)

        tune_grid.addWidget(make_label("Gifsicle Optimize", "strong"), 1, 0)
        self.opt_level = QSpinBox()
        self.opt_level.setRange(0, 3)
        self.opt_level.setValue(2)
        self.opt_level.setPrefix("-O")
        self.opt_level.setSpecialValueText("Off (Fastest)")
        tune_grid.addWidget(self.opt_level, 1, 1)

        dither_row = QHBoxLayout()
        dither_row.setSpacing(8)
        dither_row.addWidget(make_label("Re-encode Dither", "strong"))
        self.dither_combo = configure_combo(QComboBox())
        self.dither_combo.addItem("Bayer (Crisp & Fast)", "bayer")
        self.dither_combo.addItem("Sierra2_4a (Smooth Gradients)", "sierra2_4a")
        self.dither_combo.addItem("Floyd-Steinberg (Fine Grain)", "floyd_steinberg")
        self.dither_combo.addItem("None (Lowest File Size / Flat Art)", "none")
        dither_row.addWidget(self.dither_combo, 1)
        tune_grid.addLayout(dither_row, 1, 2)

        tune_grid.addWidget(make_label("Drop Every N-th Frame", "strong"), 2, 0)
        self.drop_nth_spin = QSpinBox()
        self.drop_nth_spin.setRange(0, 10)
        self.drop_nth_spin.setSpecialValueText("Off (Keep All)")
        tune_grid.addWidget(self.drop_nth_spin, 2, 1)

        drop_chips = QHBoxLayout()
        drop_chips.setSpacing(6)
        self._drop_chips: dict[int, QPushButton] = {}
        for dval, dlbl in [(0, "Off"), (2, "Drop 1/2"), (3, "Drop 1/3"), (4, "Drop 1/4")]:
            chip = QPushButton(dlbl)
            chip.setObjectName("chip")
            chip.setProperty("active", "false")
            chip.setCursor(Qt.CursorShape.PointingHandCursor)
            chip.clicked.connect(lambda _=False, v=dval: self.drop_nth_spin.setValue(v))
            self._drop_chips[dval] = chip
            drop_chips.addWidget(chip)
        drop_chips.addStretch(1)
        tune_grid.addLayout(drop_chips, 2, 2)
        comp_lay.addLayout(tune_grid)

        dedup_row, self.dedup_sw = make_switch_row(
            "Deduplicate near-identical frames (mpdecimate)",
            "Drops stationary duplicate frames and adjusts timing cleanly.",
            checked=False,
        )
        comp_lay.addWidget(dedup_row)

        meta_row, self.strip_meta_sw = make_switch_row(
            "Strip GIF comments & application metadata",
            "Removes embedded comments/tags with zero visual change.",
            checked=True,
        )
        comp_lay.addWidget(meta_row)
        adv_content_lay.addWidget(comp_card)

        # Resolution cap, FPS cap, Target File Size Budget card
        limits_card, limits_lay = make_subcard("Resolution Cap, FPS Cap & Target File Size Budget")
        limits_lay.addWidget(
            make_label(
                "Smart caps never upscale smaller GIFs and never inflate lower source frame rates.",
                "muted",
                word_wrap=True,
            )
        )

        lim_grid = QGridLayout()
        lim_grid.setSpacing(10)

        lim_grid.addWidget(make_label("Max Width Cap", "strong"), 0, 0)
        self.max_width_spin = QSpinBox()
        self.max_width_spin.setRange(0, 3840)
        self.max_width_spin.setSingleStep(40)
        self.max_width_spin.setSpecialValueText("Original (No Resize)")
        self.max_width_spin.setSuffix(" px")
        self.max_width_spin.setToolTip("Downscales only if source width is larger. 0 preserves original resolution.")
        lim_grid.addWidget(self.max_width_spin, 0, 1)

        w_chips = QHBoxLayout()
        w_chips.setSpacing(6)
        self._width_chips: dict[int, QPushButton] = {}
        for wval, wlbl in [(0, "Original"), (1080, "1080p"), (720, "720p"), (640, "640p"), (480, "480p"), (360, "360p")]:
            chip = QPushButton(wlbl)
            chip.setObjectName("chip")
            chip.setProperty("active", "false")
            chip.setCursor(Qt.CursorShape.PointingHandCursor)
            chip.clicked.connect(lambda _=False, v=wval: self.max_width_spin.setValue(v))
            self._width_chips[wval] = chip
            w_chips.addWidget(chip)
        w_chips.addStretch(1)
        lim_grid.addLayout(w_chips, 0, 2)

        lim_grid.addWidget(make_label("Max FPS Cap", "strong"), 1, 0)
        self.max_fps_spin = QDoubleSpinBox()
        self.max_fps_spin.setRange(0.0, 60.0)
        self.max_fps_spin.setDecimals(1)
        self.max_fps_spin.setSingleStep(1.0)
        self.max_fps_spin.setSpecialValueText("Source FPS (Keep)")
        self.max_fps_spin.setSuffix(" fps")
        self.max_fps_spin.setToolTip("Caps frame rate only if source FPS is higher. 0 keeps source FPS.")
        lim_grid.addWidget(self.max_fps_spin, 1, 1)

        f_chips = QHBoxLayout()
        f_chips.setSpacing(6)
        self._fps_chips: dict[float, QPushButton] = {}
        for fval, flbl in [(0.0, "Source"), (30.0, "30"), (24.0, "24"), (20.0, "20"), (15.0, "15"), (12.0, "12")]:
            chip = QPushButton(flbl)
            chip.setObjectName("chip")
            chip.setProperty("active", "false")
            chip.setCursor(Qt.CursorShape.PointingHandCursor)
            chip.clicked.connect(lambda _=False, v=fval: self.max_fps_spin.setValue(v))
            self._fps_chips[fval] = chip
            f_chips.addWidget(chip)
        f_chips.addStretch(1)
        lim_grid.addLayout(f_chips, 1, 2)
        limits_lay.addLayout(lim_grid)

        target_sw_row, self.target_mb_sw = make_switch_row(
            "Enforce Target Max File Size (Auto-Fit MB)",
            "Automatically iterates lossy level, color count, and safe scale down until output fits under budget.",
            checked=False,
        )
        limits_lay.addWidget(target_sw_row)

        target_row = QHBoxLayout()
        target_row.setSpacing(8)
        target_row.addWidget(make_label("Target Size Budget", "strong"))
        self.target_mb_spin = QDoubleSpinBox()
        self.target_mb_spin.setRange(0.2, 100.0)
        self.target_mb_spin.setDecimals(1)
        self.target_mb_spin.setSingleStep(0.5)
        self.target_mb_spin.setValue(7.8)
        self.target_mb_spin.setSuffix(" MB")
        target_row.addWidget(self.target_mb_spin)

        self._mb_chips: dict[float, QPushButton] = {}
        for mb in (1.9, 5.0, 7.8, 9.7, 15.0):
            chip = QPushButton(f"{mb:g} MB")
            chip.setObjectName("chip")
            chip.setProperty("active", "false")
            chip.setCursor(Qt.CursorShape.PointingHandCursor)
            chip.clicked.connect(lambda _=False, v=mb: self._pick_target_mb(v))
            self._mb_chips[mb] = chip
            target_row.addWidget(chip)
        target_row.addStretch(1)
        limits_lay.addLayout(target_row)
        adv_content_lay.addWidget(limits_card)
        body.addWidget(self.advanced_content)

        # Action bar + result banner card
        act_card, act_lay = make_subcard("Compress Actions")
        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        self.compress_selected_btn = make_button(
            "Compress Selected",
            self._emit_compress_selected,
            object_name="primary",
            tooltip="Compress only the currently selected queue item (falls back to first item).",
        )
        self.compress_all_btn = make_button(
            "Compress All in Queue",
            self._emit_compress_all,
            tooltip="Compress every file in the queue using the settings above.",
        )
        self.sync_quick_btn = make_button(
            "Sync to Quick Convert",
            self._emit_sync_quick,
            tooltip="Copy these compression settings into Quick Convert / Crop & Transform / Optimization tabs.",
        )
        btn_row.addWidget(self.compress_selected_btn, 1)
        btn_row.addWidget(self.compress_all_btn, 1)
        btn_row.addWidget(self.sync_quick_btn, 1)
        act_lay.addLayout(btn_row)

        self.result_card = QFrame()
        self.result_card.setStyleSheet(
            "QFrame { background-color: #191c29; border: 1px solid #2d3145; border-radius: 10px; }"
        )
        res_lay = QHBoxLayout(self.result_card)
        res_lay.setContentsMargins(12, 10, 12, 10)
        res_lay.setSpacing(10)
        self.result_badge = make_badge("Ready", "badge")
        res_lay.addWidget(self.result_badge)
        self.result_detail = make_label("No GIF compressed yet in this session.", "muted", word_wrap=True)
        res_lay.addWidget(self.result_detail, 1)
        self.preview_btn = make_button("Preview Result", self._emit_preview_last)
        self.preview_btn.setEnabled(False)
        self.open_folder_btn = make_button("Open Folder", self._open_last_folder)
        self.open_folder_btn.setEnabled(False)
        res_lay.addWidget(self.preview_btn)
        res_lay.addWidget(self.open_folder_btn)
        act_lay.addWidget(self.result_card)
        body.addWidget(act_card)

        body.addStretch(1)

        # Signal wiring
        self.lossy_slider.valueChanged.connect(self.lossy_spin.setValue)
        self.lossy_spin.valueChanged.connect(self.lossy_slider.setValue)
        self.lossy_spin.valueChanged.connect(self._refresh_chip_states)
        self.colors_spin.valueChanged.connect(self._refresh_chip_states)
        self.drop_nth_spin.valueChanged.connect(self._on_drop_changed)
        self.max_width_spin.valueChanged.connect(self._refresh_chip_states)
        self.max_fps_spin.valueChanged.connect(self._refresh_chip_states)
        self.target_mb_sw.toggled.connect(self._refresh_target_enabled)
        self.target_mb_spin.valueChanged.connect(self._refresh_chip_states)

        for widget_sig in (
            self.engine_mode.currentIndexChanged,
            self.lossy_spin.valueChanged,
            self.colors_spin.valueChanged,
            self.opt_level.valueChanged,
            self.dither_combo.currentIndexChanged,
            self.drop_nth_spin.valueChanged,
            self.dedup_sw.toggled,
            self.strip_meta_sw.toggled,
            self.max_width_spin.valueChanged,
            self.max_fps_spin.valueChanged,
            self.target_mb_sw.toggled,
            self.target_mb_spin.valueChanged,
        ):
            widget_sig.connect(self._mark_custom_if_modified)

        self.select_preset(DEFAULT_COMPRESS_PRESET)

    def _on_table_row_clicked(self, row: int, _col: int) -> None:
        item = self.preset_table.item(row, 0)
        if item is not None:
            name = item.data(Qt.ItemDataRole.UserRole)
            if name:
                self.select_preset(str(name))

    def _on_drop_changed(self, value: int) -> None:
        if value == 1:
            target = 2 if self._prev_drop_nth < 1 else 0
            self.drop_nth_spin.blockSignals(True)
            self.drop_nth_spin.setValue(target)
            self.drop_nth_spin.blockSignals(False)
            self._prev_drop_nth = target
        else:
            self._prev_drop_nth = value
        self._refresh_chip_states()

    def _pick_target_mb(self, value: float) -> None:
        self.target_mb_sw.setChecked(True)
        self.target_mb_spin.setValue(value)

    def _refresh_target_enabled(self) -> None:
        enabled = self.target_mb_sw.isChecked()
        self.target_mb_spin.setEnabled(enabled)
        for chip in self._mb_chips.values():
            chip.setEnabled(enabled)
        self._refresh_chip_states()

    def _refresh_chip_states(self, *_args: Any) -> None:
        def _sync(mapping: dict[Any, QPushButton], active_key: Any, float_mode: bool = False) -> None:
            for key, btn in mapping.items():
                match = abs(float(key) - float(active_key)) < 0.05 if float_mode else (key == active_key)
                val_str = "true" if match else "false"
                if btn.property("active") != val_str:
                    btn.setProperty("active", val_str)
                    btn.style().unpolish(btn)
                    btn.style().polish(btn)

        _sync(self._lossy_chips, self.lossy_spin.value())
        _sync(self._color_chips, self.colors_spin.value())
        _sync(self._drop_chips, self.drop_nth_spin.value())
        _sync(self._width_chips, self.max_width_spin.value())
        _sync(self._fps_chips, self.max_fps_spin.value(), float_mode=True)
        _sync(
            self._mb_chips,
            self.target_mb_spin.value() if self.target_mb_sw.isChecked() else -1.0,
            float_mode=True,
        )
        self._update_advanced_summary()

    def _on_advanced_toggled(self, expanded: bool) -> None:
        self.advanced_toggle_btn.setText("▾  Advanced Options" if expanded else "▸  Advanced Options")
        self._adv_anim.stop()
        if not self.isVisible():
            if expanded:
                self.advanced_content.setMaximumHeight(16777215)
                self.advanced_content.setVisible(True)
            else:
                self.advanced_content.setVisible(False)
                self.advanced_content.setMaximumHeight(0)
            return

        if expanded:
            self.advanced_content.setVisible(True)
            self.advanced_content.layout().activate()
            target_h = max(120, self.advanced_content.sizeHint().height())
            self._adv_anim.setStartValue(max(0, self.advanced_content.height()))
            self._adv_anim.setEndValue(target_h)
        else:
            self._adv_anim.setStartValue(max(0, self.advanced_content.height()))
            self._adv_anim.setEndValue(0)
        self._adv_anim.start()

    def _on_adv_anim_finished(self) -> None:
        if self.advanced_toggle_btn.isChecked():
            self.advanced_content.setMaximumHeight(16777215)
        else:
            self.advanced_content.setVisible(False)
            self.advanced_content.setMaximumHeight(0)

    def _update_advanced_summary(self) -> None:
        lossy = self.lossy_spin.value()
        parts = [
            "Lossless" if lossy == 0 else f"Lossy {lossy}",
            f"{self.colors_spin.value()} col",
            f"≤{self.max_width_spin.value()}p" if self.max_width_spin.value() > 0 else "Original",
            f"≤{self.max_fps_spin.value():g} fps" if self.max_fps_spin.value() > 0 else "Source FPS",
        ]
        if self.target_mb_sw.isChecked():
            parts.append(f"≤{self.target_mb_spin.value():g} MB")
        set_badge(self.advanced_summary_badge, " · ".join(parts), "badge")

    def _refresh_preset_highlights(self) -> None:
        for row_idx, preset in enumerate(COMPRESS_PRESETS):
            if preset["name"] == self._active_preset:
                self.preset_table.selectRow(row_idx)
                return
        self.preset_table.clearSelection()

    def _mark_custom_if_modified(self, *_args: Any) -> None:
        if self._syncing_preset:
            return
        if self._active_preset != "Custom":
            self._active_preset = "Custom"
            set_badge(self.preset_badge, "Custom Compression", "badgeWarn")
            self._refresh_preset_highlights()

    def select_preset(self, name: str) -> None:
        """Apply one of the named presets in COMPRESS_PRESETS."""
        preset = _PRESET_MAP.get(name)
        if not preset:
            return
        self._syncing_preset = True
        try:
            self._active_preset = name
            idx_eng = self.engine_mode.findData(preset["engine_mode"])
            if idx_eng >= 0:
                self.engine_mode.setCurrentIndex(idx_eng)
            self.lossy_spin.setValue(int(preset["lossy_level"]))
            self.colors_spin.setValue(int(preset["colors"]))
            self.opt_level.setValue(int(preset["opt_level"]))
            idx_dit = self.dither_combo.findData(preset["dither"])
            if idx_dit >= 0:
                self.dither_combo.setCurrentIndex(idx_dit)
            drop_val = int(preset["drop_nth"])
            self._prev_drop_nth = drop_val
            self.drop_nth_spin.setValue(drop_val)
            self.dedup_sw.setChecked(bool(preset["dedup"]))
            self.strip_meta_sw.setChecked(bool(preset["strip_metadata"]))
            self.max_width_spin.setValue(int(preset["max_width"]))
            self.max_fps_spin.setValue(float(preset["max_fps"]))

            target_mb = float(preset["target_size_mb"])
            self.target_mb_sw.setChecked(target_mb > 0.0)
            if target_mb > 0.0:
                self.target_mb_spin.setValue(target_mb)
        finally:
            self._syncing_preset = False

        self._refresh_target_enabled()
        self._refresh_chip_states()
        set_badge(self.preset_badge, preset["short_title"], "badge")
        self._refresh_preset_highlights()

    def current_config(self) -> dict[str, Any]:
        """Return a clean dictionary of the active compression configuration."""
        drop_val = self.drop_nth_spin.value()
        return {
            "preset_name": self._active_preset,
            "engine_mode": str(self.engine_mode.currentData() or "auto"),
            "lossy_level": int(self.lossy_spin.value()),
            "colors": int(self.colors_spin.value()),
            "opt_level": int(self.opt_level.value()),
            "dither": str(self.dither_combo.currentData() or "bayer"),
            "drop_nth": int(drop_val if drop_val >= 2 else 0),
            "dedup": bool(self.dedup_sw.isChecked()),
            "strip_metadata": bool(self.strip_meta_sw.isChecked()),
            "max_width": int(self.max_width_spin.value()),
            "max_fps": float(self.max_fps_spin.value()),
            "target_size_mb": float(self.target_mb_spin.value()) if self.target_mb_sw.isChecked() else 0.0,
        }

    def set_busy(self, busy: bool) -> None:
        self.compress_selected_btn.setEnabled(not busy)
        self.compress_all_btn.setEnabled(not busy)
        self.sync_quick_btn.setEnabled(not busy)

    def show_result(self, res: ConversionResult, output_dir: str = "") -> None:
        """Update the result banner after a compression job finishes."""
        if res.success:
            out_path = Path(res.output_path)
            self._last_output_path = str(out_path)
            self._last_output_dir = output_dir or str(out_path.parent)
            set_badge(self.result_badge, "Compressed", "badgeOk")
            dims = f"{res.output_width}×{res.output_height}" if res.output_width > 0 else "GIF"
            summary = res.savings_summary() or format_bytes(res.output_bytes)
            self.result_detail.setText(f"{out_path.name} · {dims} · {summary} in {res.elapsed_sec:.1f}s")
            self.preview_btn.setEnabled(out_path.is_file())
            self.open_folder_btn.setEnabled(Path(self._last_output_dir).exists())
        else:
            set_badge(self.result_badge, "Error", "badgeErr")
            self.result_detail.setText(res.error or "Compression failed.")
            self.preview_btn.setEnabled(False)
            self.open_folder_btn.setEnabled(bool(self._last_output_dir and Path(self._last_output_dir).exists()))

    def _emit_compress_selected(self) -> None:
        self.compress_selected_requested.emit(self.current_config())

    def _emit_compress_all(self) -> None:
        self.compress_all_requested.emit(self.current_config())

    def _emit_sync_quick(self) -> None:
        self.apply_to_quick_requested.emit(self.current_config())

    def _emit_preview_last(self) -> None:
        if self._last_output_path and Path(self._last_output_path).is_file():
            self.preview_last_requested.emit(self._last_output_path)

    def _open_last_folder(self) -> None:
        target = self._last_output_dir or (str(Path(self._last_output_path).parent) if self._last_output_path else "")
        if target and Path(target).exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(target))
