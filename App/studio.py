"""Ilaria Gif Maker — Instant Drag & Drop Video-to-GIF Converter & Ezgif+ Studio in the Ilaria AI design system."""
from __future__ import annotations

import ctypes
import json
import logging
import os
from pathlib import Path
import sys

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, QSettings, Qt, QTimer, QUrl
from PySide6.QtGui import QCursor, QDesktopServices, QIcon, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from gif_engine import (
    build_conversion_plan,
    format_output_path,
    output_extension_for_format,
    resolve_ffmpeg_executable,
    resolve_gifsicle_executable,
)
from models import ARCHIVE_EXTENSIONS, ConversionResult, MediaInfo, STATIC_IMAGE_EXTENSIONS, is_supported_media_file
from options_model import (
    BUILTIN_PRESETS,
    GifOptions,
    apply_preset_patch,
    list_user_presets,
    load_user_preset,
    save_user_preset,
)
from preview_dialog import PreviewDialog, copy_file_to_clipboard
from tabs.queue_panel import QueuePanel, expand_media_paths
from tabs.tab_advanced_hub import AdvancedSettingsTab
from tabs.tab_cli import CliEngineTab
from tabs.tab_compress import CompressGifTab
from tabs.tab_console import ConsoleHistoryTab
from tabs.tab_effects import EffectsTextTab
from tabs.tab_files import FilesNamingTab
from tabs.tab_frames import FramesMakerTab
from tabs.tab_palette import PaletteOptimizeTab
from tabs.tab_quick import QuickConvertTab
from tabs.tab_transform import TransformTab
from theme import (
    APP_ROOT,
    ASSETS_DIR,
    install_no_wheel_guard,
    load_stylesheet,
    make_badge,
    make_button,
    make_card,
    make_label,
    set_badge,
)
from workers import (
    AutoCropWorker,
    CompressWorker,
    ConvertWorker,
    FrameSeekWorker,
    FrameTaskWorker,
    ProbeWorker,
    ToolCheckWorker,
    UtilityWorker,
)

PRESETS_DIR = APP_ROOT / "presets"
LOGS_DIR = APP_ROOT / "logs"
CONFIG_FILE = APP_ROOT / "config.json"


def _setup_logging() -> None:
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        filename=str(LOGS_DIR / "studio.log"),
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        encoding="utf-8",
    )


def _rounded_icon_pixmap(path: Path, size: int = 48) -> QPixmap:
    pix = QPixmap(str(path))
    if pix.isNull():
        return QPixmap()
    scaled = pix.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
    out = QPixmap(size, size)
    out.fill(Qt.GlobalColor.transparent)
    painter = QPainter(out)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    clip = QPainterPath()
    clip.addRoundedRect(0, 0, size, size, 12, 12)
    painter.setClipPath(clip)
    painter.drawPixmap(0, 0, scaled)
    painter.end()
    return out


class Studio(QMainWindow):
    def __init__(self):
        super().__init__()
        install_no_wheel_guard()
        self.setWindowTitle("Ilaria Gif Maker")
        ico = ASSETS_DIR / "icon.ico"
        png = ASSETS_DIR / "icon.png"
        if ico.is_file():
            self.setWindowIcon(QIcon(str(ico)))
        elif png.is_file():
            self.setWindowIcon(QIcon(str(png)))

        screen = QApplication.screenAt(QCursor.pos()) or QApplication.primaryScreen()
        available = screen.availableGeometry()
        compact = available.height() < 860
        self.setProperty("compact", compact)
        self.setMinimumSize(min(1060, available.width() - 24), min(660, available.height() - 48))
        self.setAcceptDrops(True)

        self.settings = QSettings("IlariaAI", "IlariaGifMaker")
        self.options = self._load_saved_options()
        self.tools_info: dict = {}

        self.convert_worker: ConvertWorker | None = None
        self.compress_worker: CompressWorker | None = None
        self.probe_worker: ProbeWorker | None = None
        self._dying_probes: list[ProbeWorker] = []
        self.seek_worker: FrameSeekWorker | None = None
        self._dying_seeks: list[FrameSeekWorker] = []
        self.autocrop_worker: AutoCropWorker | None = None
        self.frame_worker: FrameTaskWorker | None = None
        self.tool_worker: ToolCheckWorker | None = None
        self.util_worker: UtilityWorker | None = None
        self._pending_auto_ids: list[int] = []
        self._pending_probe_items: list[tuple[int, str]] = []
        self._closing = False

        # Scrub debounce timer
        self._scrub_pending: tuple[str, float] | None = None
        self._scrub_timer = QTimer(self)
        self._scrub_timer.setSingleShot(True)
        self._scrub_timer.setInterval(95)
        self._scrub_timer.timeout.connect(self._run_debounced_seek)

        # Watch folder timer
        self._watch_seen: dict[str, int] = {}
        self._watch_folder_active: str = ""
        self._watch_timer = QTimer(self)
        self._watch_timer.setInterval(3000)
        self._watch_timer.timeout.connect(self._poll_watch_folder)

        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        v_pad = 10 if compact else 16
        root.setContentsMargins(18, v_pad, 18, v_pad)
        root.setSpacing(8 if compact else 12)

        # --- Header ---
        header = QHBoxLayout()
        header.setSpacing(12)
        if png.is_file():
            logo = QLabel()
            logo.setFixedSize(46 if compact else 52, 46 if compact else 52)
            logo.setPixmap(_rounded_icon_pixmap(png, logo.width()))
            header.addWidget(logo, alignment=Qt.AlignmentFlag.AlignVCenter)

        titles = QVBoxLayout()
        titles.setSpacing(1)
        titles.addWidget(make_label("Ilaria Gif Maker", "compactTitle" if compact else "title"))
        titles.addWidget(
            make_label(
                "Instant Drag & Drop Video-to-GIF Studio · Crop, Trim, Speed, Effects, Meme Text, Frames, Sprite Sheets & WebP/APNG/AVIF",
                "muted",
            )
        )
        header.addLayout(titles, 1)
        root.addLayout(header)

        # --- Main Splitter (Queue Left | Editor Tabs Right) ---
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)
        root.addWidget(splitter, 1)

        self.queue_panel = QueuePanel(compact=compact)
        self.queue_panel.setMinimumWidth(400)
        self.queue_panel.queue_changed.connect(self._on_queue_changed)
        self.queue_panel.selection_changed.connect(self._on_queue_selection_changed)
        self.queue_panel.files_dropped.connect(self._handle_dropped_paths)
        self.queue_panel.auto_convert_toggled.connect(self._on_instant_drop_toggled)
        self.queue_panel.convert_item_requested.connect(self.start_single_conversion)
        self.queue_panel.preview_requested.connect(self._open_preview_for_row)
        self.queue_panel.split_frames_requested.connect(self._split_row_to_frames)
        self.queue_panel.load_crop_requested.connect(self._load_row_in_crop)
        splitter.addWidget(self.queue_panel)

        right_card, right_lay = make_card("", compact=True)
        right_lay.setContentsMargins(10, 10, 10, 10)
        self.tabs = QTabWidget()
        self.tabs.tabBar().setUsesScrollButtons(True)
        self.tabs.tabBar().setElideMode(Qt.TextElideMode.ElideNone)
        right_lay.addWidget(self.tabs, 1)
        splitter.addWidget(right_card)

        splitter.setCollapsible(0, False)
        splitter.setCollapsible(1, False)
        splitter.setStretchFactor(0, 2)
        splitter.setStretchFactor(1, 5)
        splitter.setSizes([400, 880])

        # --- Tabs ---
        self.tab_quick = QuickConvertTab(compact=compact)
        self.tab_compress = CompressGifTab(compact=compact)
        self.tab_transform = TransformTab(compact=compact)
        self.tab_effects = EffectsTextTab(compact=compact)
        self.tab_frames = FramesMakerTab(compact=compact)
        self.tab_palette = PaletteOptimizeTab(compact=compact)
        self.tab_files = FilesNamingTab(compact=compact)
        self.tab_cli = CliEngineTab(compact=compact)
        self.tab_console = ConsoleHistoryTab(compact=compact)
        self.tab_advanced_hub = AdvancedSettingsTab(
            tab_palette=self.tab_palette,
            tab_files=self.tab_files,
            tab_cli=self.tab_cli,
            tab_console=self.tab_console,
            compact=compact,
        )
        self.preset_combo = self.tab_advanced_hub.preset_combo
        self._populate_presets()

        self.option_tabs = (
            self.tab_quick,
            self.tab_transform,
            self.tab_effects,
            self.tab_frames,
            self.tab_palette,
            self.tab_files,
            self.tab_cli,
            self.tab_advanced_hub,
        )
        for tab in self.option_tabs:
            tab.changed.connect(self._on_options_changed)

        self.tab_quick.apply_quick_preset_requested.connect(self._apply_builtin_preset_by_name)
        self.tab_quick.scrub_requested.connect(self._on_timeline_scrub)
        self.tab_compress.compress_selected_requested.connect(self._compress_selected_item)
        self.tab_compress.compress_all_requested.connect(self._compress_all_items)
        self.tab_compress.apply_to_quick_requested.connect(self._apply_compress_to_quick)
        self.tab_compress.preview_last_requested.connect(self._open_preview_path)
        self.tab_transform.auto_crop_requested.connect(self._start_auto_crop)
        self.tab_frames.extract_selected_requested.connect(self._extract_selected_to_frames)
        self.tab_frames.build_animation_requested.connect(self._build_animation_from_frames)
        self.tab_frames.export_frames_requested.connect(self._export_frames_from_studio)
        self.tab_frames.make_sprite_requested.connect(self._make_sprite_from_studio)
        self.tab_frames.cut_sprite_requested.connect(self._cut_sprite_into_studio)
        self.tab_frames.combine_queue_requested.connect(self._combine_queue_items)

        self.tab_advanced_hub.apply_preset_requested.connect(self._apply_selected_preset)
        self.tab_advanced_hub.save_preset_requested.connect(self._save_custom_preset)
        self.tab_advanced_hub.import_json_requested.connect(self._import_json_config)
        self.tab_advanced_hub.export_json_requested.connect(self._export_json_config)
        self.tab_advanced_hub.reset_defaults_requested.connect(self._reset_defaults)
        self.tab_advanced_hub.tool_action_requested.connect(self._run_utility)
        self.tab_advanced_hub.recheck_tools_requested.connect(self._run_tool_check)
        self.tab_console.preview_file_requested.connect(self._open_preview_path)

        self.tabs.addTab(self.tab_quick, "Quick Convert")
        self.tabs.addTab(self.tab_compress, "Compress GIF")
        self.tabs.addTab(self.tab_transform, "Crop && Transform")
        self.tabs.addTab(self.tab_effects, "Effects && Text")
        self.tabs.addTab(self.tab_frames, "Frames && Maker")
        self.tabs.addTab(self.tab_advanced_hub, "Advanced Settings")

        # --- Bottom Progress & Action Bar ---
        bottom_card = QFrame()
        bottom_card.setObjectName("card")
        bottom_lay = QVBoxLayout(bottom_card)
        bottom_lay.setContentsMargins(16, 10, 16, 10)
        bottom_lay.setSpacing(8)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 1000)
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setFixedHeight(7)
        bottom_lay.addWidget(self.progress_bar)

        self.progress_anim = QPropertyAnimation(self.progress_bar, b"value", self)
        self.progress_anim.setDuration(200)
        self.progress_anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        act_row = QHBoxLayout()
        act_row.setSpacing(8)
        self.status_label = make_label(
            "Drag & drop videos, GIFs, or images to queue them (or enable Instant Convert on Drop).",
            "muted",
        )
        self.status_label.setWordWrap(True)
        act_row.addWidget(self.status_label, 1)

        self.metrics_badge = make_badge("Ready", "badge")
        act_row.addWidget(self.metrics_badge)

        self.preview_btn = make_button("Preview Output", self._open_selected_preview)
        self.cancel_btn = make_button("Cancel", self.cancel_active_task, "danger")
        self.convert_btn = make_button("Convert Now", self.start_conversions, "primary")
        act_row.addWidget(self.preview_btn)
        act_row.addWidget(self.cancel_btn)
        act_row.addWidget(self.convert_btn)
        bottom_lay.addLayout(act_row)
        root.addWidget(bottom_card)

        self._load_all_tabs(self.options)
        self._update_command_preview()
        self._refresh_action_buttons()
        self._sync_watch_timer()

        width = min(1360, available.width() - 32)
        height = min(880 if not compact else available.height() - 42, available.height() - 40)
        self.resize(width, height)
        self.move(
            available.x() + (available.width() - width) // 2,
            available.y() + max(4, (available.height() - height - 24) // 2),
        )
        self.restoreGeometry(self.settings.value("geometry", b""))

        self._run_tool_check()

        # Forward CLI file arguments (e.g., dropped onto Ilaria Gif Maker.exe)
        cli_paths = [Path(a) for a in sys.argv[1:] if Path(a).exists()]
        if cli_paths:
            QTimer.singleShot(250, lambda: self._handle_dropped_paths(cli_paths))

    # ------------------------------------------------------------------
    # Persistence & Presets
    # ------------------------------------------------------------------
    def _load_saved_options(self) -> GifOptions:
        opts = GifOptions()
        if CONFIG_FILE.is_file():
            try:
                data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
                opts = GifOptions.from_dict(data)
            except Exception as exc:
                logging.warning("Failed to load config.json: %s", exc)
        return opts

    def _save_config_file(self) -> None:
        try:
            self._collect_all_tabs()
            CONFIG_FILE.write_text(
                json.dumps(self.options.to_dict(), indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
        except Exception as exc:
            logging.warning("Failed to save config.json: %s", exc)

    def _populate_presets(self) -> None:
        current = self.preset_combo.currentData()
        self.preset_combo.clear()
        for name in BUILTIN_PRESETS:
            self.preset_combo.addItem(name, ("builtin", name))
        for name in list_user_presets(PRESETS_DIR):
            self.preset_combo.addItem(f"[Custom] {name}", ("user", name))
        if current:
            idx = self.preset_combo.findData(current)
            if idx >= 0:
                self.preset_combo.setCurrentIndex(idx)

    def _apply_builtin_preset_by_name(self, name: str) -> None:
        patch = BUILTIN_PRESETS.get(name)
        if not patch:
            return
        self._collect_all_tabs()
        self.options = apply_preset_patch(self.options, patch)
        self._load_all_tabs(self.options)
        self._update_command_preview()
        self.status_label.setText(f"Applied preset: {name}")

    def _apply_selected_preset(self) -> None:
        data = self.preset_combo.currentData()
        if not data:
            return
        kind, name = data
        self._collect_all_tabs()
        if kind == "builtin":
            self.options = apply_preset_patch(self.options, BUILTIN_PRESETS[name])
        else:
            try:
                self.options = load_user_preset(PRESETS_DIR, name)
            except Exception as exc:
                QMessageBox.warning(self, "Preset Error", f"Could not load preset:\n{exc}")
                return
        self._load_all_tabs(self.options)
        self._update_command_preview()
        self.status_label.setText(f"Applied preset: {name}")

    def _save_custom_preset(self) -> None:
        name, ok = QInputDialog.getText(self, "Save Custom Preset", "Preset name:")
        if not ok or not name.strip():
            return
        self._collect_all_tabs()
        save_user_preset(PRESETS_DIR, name.strip(), self.options)
        self._populate_presets()
        idx = self.preset_combo.findData(("user", name.strip()))
        if idx >= 0:
            self.preset_combo.setCurrentIndex(idx)
        self.status_label.setText(f"Saved preset: {name.strip()}")

    def _import_json_config(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Import JSON Config", "", "JSON (*.json)")
        if not path:
            return
        try:
            raw = json.loads(Path(path).read_text(encoding="utf-8"))
            self.options = GifOptions.from_dict(raw)
            self._load_all_tabs(self.options)
            self._update_command_preview()
            self.status_label.setText(f"Imported configuration from {Path(path).name}")
        except Exception as exc:
            QMessageBox.warning(self, "Import Error", f"Invalid JSON file:\n{exc}")

    def _export_json_config(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export JSON Config", "ilaria_gif_maker_preset.json", "JSON (*.json)")
        if not path:
            return
        self._collect_all_tabs()
        Path(path).write_text(json.dumps(self.options.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
        self.status_label.setText(f"Exported configuration to {Path(path).name}")

    def _reset_defaults(self) -> None:
        self.options = GifOptions()
        self._load_all_tabs(self.options)
        self.tab_quick.quick_preset_combo.setCurrentIndex(0)
        self.preset_combo.setCurrentIndex(0)
        self._update_command_preview()
        self.status_label.setText("Restored default settings (Original Resolution · Source FPS · GIF).")

    # ------------------------------------------------------------------
    # Options Sync & Command Preview
    # ------------------------------------------------------------------
    def _load_all_tabs(self, opts: GifOptions) -> None:
        for tab in self.option_tabs:
            tab.load_options(opts)
        self.queue_panel.set_instant_drop(opts.auto_convert_on_drop)

    def _collect_all_tabs(self) -> None:
        for tab in self.option_tabs:
            tab.save_options(self.options)
        self.options.auto_convert_on_drop = self.queue_panel.is_instant_drop()

    def _on_options_changed(self) -> None:
        self._collect_all_tabs()
        self.queue_panel.set_instant_drop(self.options.auto_convert_on_drop)
        self._update_command_preview()
        self._sync_watch_timer()

    def _on_instant_drop_toggled(self, checked: bool) -> None:
        self.options.auto_convert_on_drop = checked
        self.tab_advanced_hub.auto_convert_on_drop.blockSignals(True)
        self.tab_advanced_hub.auto_convert_on_drop.setChecked(checked)
        self.tab_advanced_hub.auto_convert_on_drop.blockSignals(False)
        self.status_label.setText(
            "Instant Convert on Drop enabled — dropped videos will convert automatically."
            if checked
            else "Instant Convert on Drop disabled — adjust settings before clicking Convert Now."
        )

    def _on_queue_changed(self) -> None:
        self._update_command_preview()
        self._refresh_action_buttons()

    def _update_command_preview(self) -> None:
        ent = self.queue_panel.selected_entry()
        if ent:
            src: Path = ent["path"]
            info: MediaInfo | None = ent["info"]
        else:
            src = Path("input.mp4")
            info = None
        out_p = format_output_path(src, self.options, info=info)
        plan = build_conversion_plan(src, out_p, self.options, info=info, temp_dir=None)
        self.tab_cli.set_command_preview(plan.preview_command)

    # ------------------------------------------------------------------
    # Tool Detection & Utilities
    # ------------------------------------------------------------------
    def _run_tool_check(self) -> None:
        if self.tool_worker is not None and self.tool_worker.isRunning():
            return
        self.tool_worker = ToolCheckWorker(
            self.options.ffmpeg_path,
            self.options.ffprobe_path,
            self.options.gifsicle_path,
            self,
        )
        self.tool_worker.checked.connect(self._on_tools_checked)
        self.tool_worker.finished.connect(self._clear_tool_worker)
        self.tool_worker.start()

    def _on_tools_checked(self, info: dict) -> None:
        self.tools_info = info
        if info.get("ffmpeg_path"):
            ver = info.get("ffmpeg_version") or "OK"
            set_badge(self.tab_advanced_hub.badge_ffmpeg, f"FFmpeg {ver}", "badgeOk")
        else:
            set_badge(self.tab_advanced_hub.badge_ffmpeg, "FFmpeg missing", "badgeErr")

        if info.get("ffprobe_path"):
            set_badge(self.tab_advanced_hub.badge_ffprobe, "FFprobe OK", "badgeOk")
        else:
            set_badge(self.tab_advanced_hub.badge_ffprobe, "FFprobe missing", "badgeWarn")

        pv = info.get("pillow_version") or "OK"
        set_badge(self.tab_advanced_hub.badge_pillow, f"Pillow {pv}", "badgeOk")

        if info.get("gifsicle_path"):
            gv = info.get("gifsicle_version") or "OK"
            set_badge(self.tab_advanced_hub.badge_gifsicle, f"Gifsicle {gv}", "badgeOk")
        else:
            set_badge(self.tab_advanced_hub.badge_gifsicle, "Gifsicle missing", "badgeWarn")

        self.tab_advanced_hub.update_tools_state(info)
        self._refresh_action_buttons()

    def _clear_tool_worker(self) -> None:
        if self.tool_worker:
            self.tool_worker.deleteLater()
            self.tool_worker = None

    def _run_utility(self, action: str, mode: str) -> None:
        if self._is_busy():
            return
        self.status_label.setText("Running system utility…")
        self.util_worker = UtilityWorker(action, mode, self)
        self.util_worker.output_line.connect(self.tab_console.append_log)
        self.util_worker.finished_report.connect(self._on_utility_finished)
        self.util_worker.finished.connect(self._clear_util_worker)
        self._refresh_action_buttons()
        self.util_worker.start()

    def _on_utility_finished(self, ok: bool, summary: str) -> None:
        self.status_label.setText(summary)
        self.tab_console.append_log(summary, "ok" if ok else "error")
        self._run_tool_check()

    def _clear_util_worker(self) -> None:
        if self.util_worker:
            self.util_worker.deleteLater()
            self.util_worker = None
        self._refresh_action_buttons()

    # ------------------------------------------------------------------
    # Media Probing, Frame Seeking & Auto-Crop
    # ------------------------------------------------------------------
    def _enqueue_probes(self, row_ids: list[int]) -> None:
        if not row_ids:
            return
        items: list[tuple[int, str]] = []
        for rid in row_ids:
            ent = self.queue_panel.entry_by_id(rid)
            if ent and ent["info"] is None:
                items.append((rid, str(ent["path"])))
        if not items:
            return
        if self.probe_worker is not None and self.probe_worker.isRunning():
            self._pending_probe_items.extend(items)
            return
        self._start_probe_worker(items)

    def _start_probe_worker(self, items: list[tuple[int, str]]) -> None:
        self._collect_all_tabs()
        self.probe_worker = ProbeWorker(items, self.options, self)
        self.probe_worker.probed.connect(self._on_media_probed)
        self.probe_worker.failed.connect(self._on_media_probe_failed)
        self.probe_worker.finished.connect(self._clear_probe_worker)
        self.probe_worker.start()

    def _on_media_probed(self, row_id: int, info: MediaInfo) -> None:
        self.queue_panel.set_item_info(row_id, info)
        sel = self.queue_panel.selected_entry()
        if sel and sel["id"] == row_id:
            self._sync_selected_media_to_tabs(sel)

    def _on_media_probe_failed(self, row_id: int, err: str) -> None:
        self.tab_console.append_log(f"Probe failed (row {row_id}): {err}", "warning")

    def _clear_probe_worker(self) -> None:
        sender = self.sender()
        if self.probe_worker is not None and (sender is None or sender is self.probe_worker):
            self.probe_worker.deleteLater()
            self.probe_worker = None
        if self._pending_probe_items and not self._closing:
            nxt = list(self._pending_probe_items)
            self._pending_probe_items.clear()
            self._start_probe_worker(nxt)

    def _on_queue_selection_changed(self, row_id: int) -> None:
        if row_id < 0:
            self.tab_transform.clear_source_frame()
            self._update_command_preview()
            self._refresh_action_buttons()
            return
        ent = self.queue_panel.entry_by_id(row_id)
        if ent:
            self._sync_selected_media_to_tabs(ent)
        self._update_command_preview()
        self._refresh_action_buttons()

    def _sync_selected_media_to_tabs(self, ent: dict) -> None:
        info: MediaInfo | None = ent["info"]
        src: Path = ent["path"]
        if info:
            if info.duration_sec > 0:
                self.tab_quick.set_media_duration(info.duration_sec)
            if info.thumb_bytes:
                self.tab_transform.set_source_frame(info.thumb_bytes, info.width, info.height)
            else:
                self._request_frame_seek(str(src), 0.0)
        else:
            self._request_frame_seek(str(src), 0.0)

    def _on_timeline_scrub(self, sec: float) -> None:
        ent = self.queue_panel.selected_entry()
        if not ent:
            return
        self._scrub_pending = (str(ent["path"]), sec)
        self._scrub_timer.start()

    def _run_debounced_seek(self) -> None:
        if not self._scrub_pending:
            return
        path, sec = self._scrub_pending
        self._scrub_pending = None
        self._request_frame_seek(path, sec)

    def _request_frame_seek(self, path: str, sec: float) -> None:
        if self._closing:
            return
        if self.seek_worker is not None and self.seek_worker.isRunning():
            old = self.seek_worker
            self.seek_worker = None
            try:
                old.frame_ready.disconnect()
            except (RuntimeError, TypeError):
                pass
            old.requestInterruption()
            self._dying_seeks.append(old)
            old.finished.connect(lambda w=old: self._finalize_dying_seek(w))

        self.seek_worker = FrameSeekWorker(path, sec, self.options.ffmpeg_path, max_width=720, parent=self)
        self.seek_worker.frame_ready.connect(self._on_frame_seek_ready)
        self.seek_worker.finished.connect(self._clear_seek_worker)
        self.seek_worker.start()

    def _on_frame_seek_ready(self, path: str, _sec: float, raw: bytes) -> None:
        ent = self.queue_panel.selected_entry()
        if not ent or str(ent["path"]) != path:
            return
        info: MediaInfo | None = ent["info"]
        sw = info.width if info else 0
        sh = info.height if info else 0
        self.tab_transform.set_source_frame(raw, sw, sh)

    def _clear_seek_worker(self) -> None:
        sender = self.sender()
        if self.seek_worker is not None and (sender is None or sender is self.seek_worker):
            self.seek_worker.deleteLater()
            self.seek_worker = None

    def _finalize_dying_seek(self, worker: FrameSeekWorker) -> None:
        if worker in self._dying_seeks:
            self._dying_seeks.remove(worker)
        worker.deleteLater()

    def _start_auto_crop(self) -> None:
        ent = self.queue_panel.selected_entry()
        if not ent:
            self.status_label.setText("Select a video or GIF in the queue first to auto-detect crop.")
            return
        if self.autocrop_worker is not None and self.autocrop_worker.isRunning():
            return
        self.status_label.setText(f"Detecting black bars on {ent['path'].name}…")
        self.autocrop_worker = AutoCropWorker(str(ent["path"]), self.options.ffmpeg_path, self)
        self.autocrop_worker.crop_detected.connect(self._on_auto_crop_detected)
        self.autocrop_worker.failed.connect(lambda msg: self.status_label.setText(msg))
        self.autocrop_worker.finished.connect(self._clear_autocrop_worker)
        self.autocrop_worker.start()

    def _on_auto_crop_detected(self, path: str, x: int, y: int, w: int, h: int) -> None:
        self.tab_transform.apply_detected_crop(x, y, w, h)
        self.status_label.setText(f"Auto-crop applied on {Path(path).name}: {w}×{h} at ({x}, {y})")

    def _clear_autocrop_worker(self) -> None:
        if self.autocrop_worker:
            self.autocrop_worker.deleteLater()
            self.autocrop_worker = None

    # ------------------------------------------------------------------
    # Drag & Drop + Watch Folder
    # ------------------------------------------------------------------
    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dropEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            paths = [Path(u.toLocalFile()) for u in event.mimeData().urls() if u.isLocalFile()]
            if paths:
                self._handle_dropped_paths(paths)
                event.acceptProposedAction()
                return
        super().dropEvent(event)

    def _handle_dropped_paths(self, paths: list[Path]) -> None:
        if not paths:
            return
        # If user is in Frames & Maker tab and drops static images / ZIP, send straight to Frame Studio
        if self.tabs.currentWidget() is self.tab_frames:
            frame_inputs = [
                p for p in paths
                if p.is_file() and p.suffix.lower() in (STATIC_IMAGE_EXTENSIONS | ARCHIVE_EXTENSIONS)
            ]
            if frame_inputs and len(frame_inputs) == len(paths):
                self.tab_frames.import_paths(frame_inputs)
                self.status_label.setText(f"Imported {len(frame_inputs)} image/archive file(s) into Frame Studio.")
                return

        added_ids = self.queue_panel.add_paths(paths, select_last=True)
        if not added_ids:
            self.status_label.setText("No supported video or image files found in drop.")
            return

        if self.options.auto_probe_on_add:
            self._enqueue_probes(added_ids)

        if self.queue_panel.is_instant_drop():
            if self._is_busy():
                for rid in added_ids:
                    if rid not in self._pending_auto_ids:
                        self._pending_auto_ids.append(rid)
                self.status_label.setText(f"Queued {len(added_ids)} dropped file(s) for auto-conversion…")
            else:
                self._launch_conversion_ids(added_ids, reset_all=False)
        else:
            self.status_label.setText(f"Added {len(added_ids)} file(s). Adjust options and click Convert Now.")

    def _sync_watch_timer(self) -> None:
        folder = self.options.watch_folder_path.strip()
        if self.options.watch_folder_enabled and folder and Path(folder).is_dir():
            if folder != self._watch_folder_active:
                self._watch_folder_active = folder
                self._watch_seen = {
                    str(p.resolve()): p.stat().st_size
                    for p in Path(folder).iterdir()
                    if p.is_file() and is_supported_media_file(p)
                }
            if not self._watch_timer.isActive():
                self._watch_timer.start()
        else:
            self._watch_timer.stop()
            self._watch_folder_active = ""
            self._watch_seen.clear()

    def _poll_watch_folder(self) -> None:
        folder = self.options.watch_folder_path.strip()
        if not self.options.watch_folder_enabled or not folder:
            return
        d = Path(folder)
        if not d.is_dir():
            return
        ready: list[Path] = []
        for p in sorted(d.iterdir()):
            if not p.is_file() or not is_supported_media_file(p):
                continue
            key = str(p.resolve())
            try:
                sz = p.stat().st_size
            except OSError:
                continue
            if key not in self._watch_seen:
                # Wait one tick so writes finish before converting
                self._watch_seen[key] = -sz
            elif self._watch_seen[key] < 0:
                prev = -self._watch_seen[key]
                if sz == prev and sz > 0:
                    self._watch_seen[key] = sz
                    ready.append(p)
                else:
                    self._watch_seen[key] = -sz
        if ready:
            self.tab_console.append_log(f"Watch folder detected {len(ready)} new file(s).", "accent")
            self._handle_dropped_paths(ready)

    # ------------------------------------------------------------------
    # Conversion Execution
    # ------------------------------------------------------------------
    def _is_busy(self) -> bool:
        return any(
            w is not None
            for w in (self.convert_worker, self.compress_worker, self.util_worker, self.frame_worker)
        )

    def _refresh_action_buttons(self) -> None:
        busy = self._is_busy()
        has_items = len(self.queue_panel.all_items()) > 0
        has_ffmpeg = bool(self.tools_info.get("ffmpeg_path") or self.options.ffmpeg_path)
        ent = self.queue_panel.selected_entry()
        has_sel = ent is not None

        self.queue_panel.set_busy(busy)
        self.tab_compress.set_busy(busy)
        self.tab_advanced_hub.set_tools_busy(busy)
        self.convert_btn.setEnabled(has_items and not busy and has_ffmpeg)
        self.preview_btn.setEnabled(has_sel)
        self.cancel_btn.setEnabled(
            (self.convert_worker is not None and not self.convert_worker.isInterruptionRequested())
            or (self.compress_worker is not None and not self.compress_worker.isInterruptionRequested())
            or (self.util_worker is not None and not self.util_worker.isInterruptionRequested())
        )

    def start_conversions(self) -> None:
        items = self.queue_panel.all_items()
        if not items:
            return
        self._launch_conversion_batch(items, reset_all=True)

    def start_single_conversion(self, row_id: int) -> None:
        self._launch_conversion_ids([row_id], reset_all=False)

    def _launch_conversion_ids(self, row_ids: list[int], *, reset_all: bool = False) -> None:
        id_set = set(row_ids)
        chosen = [item for item in self.queue_panel.all_items() if item[0] in id_set]
        if chosen:
            self._launch_conversion_batch(chosen, reset_all=reset_all)

    def _launch_conversion_batch(
        self,
        items: list[tuple[int, Path, MediaInfo | None]],
        *,
        reset_all: bool = True,
    ) -> None:
        if not items or self._is_busy():
            return
        has_ffmpeg = bool(self.tools_info.get("ffmpeg_path") or self.options.ffmpeg_path or resolve_ffmpeg_executable(""))
        if not has_ffmpeg:
            self.status_label.setText("FFmpeg not detected. Install FFmpeg in Advanced Settings -> Presets & System.")
            return

        self._collect_all_tabs()
        run_opts = self.options.copy()

        if reset_all:
            self.queue_panel.reset_statuses()
        else:
            for row_id, _p, _info in items:
                self.queue_panel.set_item_status(row_id, "Queued")

        self._animate_progress(0)
        set_badge(self.metrics_badge, "Starting…", "badge")
        self.status_label.setText(f"Converting {len(items)} item(s)…")

        self.convert_worker = ConvertWorker(items, run_opts, parent=self)
        self.convert_worker.item_started.connect(self._on_conv_started)
        self.convert_worker.progress_updated.connect(self._on_conv_progress)
        self.convert_worker.file_completed.connect(self._on_conv_file_completed)
        self.convert_worker.item_finished.connect(self._on_conv_item_finished)
        self.convert_worker.log_line.connect(self.tab_console.append_log)
        self.convert_worker.batch_finished.connect(self._on_conv_batch_finished)
        self.convert_worker.finished.connect(self._clear_convert_worker)
        self._refresh_action_buttons()
        self.convert_worker.start()

    def _on_conv_started(self, row_id: int, name: str) -> None:
        self.queue_panel.set_item_status(row_id, "Converting")
        self.status_label.setText(f"Converting {name}…")

    def _on_conv_progress(self, _row_id: int, pct: float, speed_s: str, _eta_s: str, detail: str) -> None:
        self._animate_progress(round(pct * 10))
        spd_part = f" · {speed_s}" if speed_s and speed_s != "—" else ""
        set_badge(self.metrics_badge, f"{pct:.0f}%{spd_part}", "badge")
        self.status_label.setText(detail)

    def _on_conv_file_completed(self, row_id: int, res: ConversionResult) -> None:
        self.queue_panel.set_item_result(row_id, res)
        self.tab_console.add_completed_file(res.output_path, res.savings_summary())
        if self.options.copy_output_to_clipboard and Path(res.output_path).is_file():
            copy_file_to_clipboard(Path(res.output_path))

    def _on_conv_item_finished(self, row_id: int, success: bool, msg: str) -> None:
        status = "Done" if success else ("Cancelled" if msg == "Cancelled" else "Error")
        if msg == "Skipped":
            status = "Skipped"
        self.queue_panel.set_item_status(row_id, status)

    def _on_conv_batch_finished(self, completed: int, total: int, cancelled: bool) -> None:
        if cancelled:
            self.status_label.setText(f"Cancelled ({completed}/{total} completed).")
            set_badge(self.metrics_badge, "Cancelled", "badgeWarn")
        elif completed == total:
            self.status_label.setText(f"Completed {completed}/{total} file(s).")
            set_badge(self.metrics_badge, "Done", "badgeOk")
            self._animate_progress(1000)
            if self.options.open_folder_after and not self.options.save_next_to_source:
                out_d = Path(self.options.output_dir or ".")
                if out_d.is_dir():
                    if os.name == "nt":
                        os.startfile(str(out_d))
                    else:
                        QDesktopServices.openUrl(QUrl.fromLocalFile(str(out_d)))
        else:
            self.status_label.setText(f"Finished: {completed}/{total} completed. Check Log & History for errors.")
            set_badge(self.metrics_badge, "With errors", "badgeErr")

    def _clear_convert_worker(self) -> None:
        if self.convert_worker:
            self.convert_worker.deleteLater()
            self.convert_worker = None
        self._refresh_action_buttons()
        if self._closing:
            self.close()
            return
        if self._pending_auto_ids:
            queued = list(self._pending_auto_ids)
            self._pending_auto_ids.clear()
            self._launch_conversion_ids(queued, reset_all=False)

    def cancel_active_task(self) -> None:
        if self.convert_worker:
            self._pending_auto_ids.clear()
            self.convert_worker.requestInterruption()
            self.status_label.setText("Cancelling conversion…")
        elif self.compress_worker:
            self.compress_worker.requestInterruption()
            self.status_label.setText("Cancelling compression…")
        elif self.util_worker:
            self.util_worker.requestInterruption()
            self.status_label.setText("Cancelling tool operation…")
        self._refresh_action_buttons()

    def _compress_selected_item(self, cfg: dict) -> None:
        ent = self.queue_panel.selected_entry()
        if ent is not None:
            items = [(int(ent["id"]), ent["path"], ent["info"])]
        else:
            all_q = self.queue_panel.all_items()
            items = [all_q[0]] if all_q else []
        if not items:
            self.status_label.setText("Add a GIF or video to the Queue first to compress.")
            return
        self._launch_compression_batch(items, cfg, reset_all=False)

    def _compress_all_items(self, cfg: dict) -> None:
        items = self.queue_panel.all_items()
        if not items:
            self.status_label.setText("Add GIFs or videos to the Queue first to compress.")
            return
        self._launch_compression_batch(items, cfg, reset_all=True)

    def _launch_compression_batch(
        self,
        items: list[tuple[int, Path, MediaInfo | None]],
        cfg: dict,
        *,
        reset_all: bool = False,
    ) -> None:
        if not items or self._is_busy():
            return
        self._collect_all_tabs()
        direct_gifs_only = str(cfg.get("engine_mode", "auto")).lower() == "direct" and all(
            src.suffix.lower() == ".gif" for _rid, src, _info in items
        )
        if direct_gifs_only:
            has_gs = bool(
                self.tools_info.get("gifsicle_path")
                or self.options.gifsicle_path
                or resolve_gifsicle_executable("")
            )
            if not has_gs:
                self.status_label.setText(
                    "Gifsicle not detected. Install Gifsicle in Advanced Settings -> Presets & System."
                )
                return
        else:
            has_ffmpeg = bool(
                self.tools_info.get("ffmpeg_path")
                or self.options.ffmpeg_path
                or resolve_ffmpeg_executable("")
            )
            if not has_ffmpeg:
                self.status_label.setText(
                    "FFmpeg not detected. Install FFmpeg in Advanced Settings -> Presets & System."
                )
                return

        run_opts = self.options.copy()
        if reset_all:
            self.queue_panel.reset_statuses()
        else:
            for row_id, _p, _info in items:
                self.queue_panel.set_item_status(row_id, "Queued")

        self._animate_progress(0)
        set_badge(self.metrics_badge, "Starting…", "badge")
        self.status_label.setText(f"Compressing {len(items)} item(s)…")

        self.compress_worker = CompressWorker(items, run_opts, cfg, parent=self)
        self.compress_worker.item_started.connect(self._on_comp_started)
        self.compress_worker.progress_updated.connect(self._on_conv_progress)
        self.compress_worker.file_completed.connect(self._on_compress_file_completed)
        self.compress_worker.item_finished.connect(self._on_conv_item_finished)
        self.compress_worker.log_line.connect(self.tab_console.append_log)
        self.compress_worker.batch_finished.connect(self._on_conv_batch_finished)
        self.compress_worker.finished.connect(self._clear_compress_worker)
        self._refresh_action_buttons()
        self.compress_worker.start()

    def _on_comp_started(self, row_id: int, name: str) -> None:
        self.queue_panel.set_item_status(row_id, "Compressing")
        self.status_label.setText(f"Compressing {name}…")

    def _on_compress_file_completed(self, row_id: int, res: ConversionResult) -> None:
        self._on_conv_file_completed(row_id, res)
        self.tab_compress.show_result(res, self.options.output_dir)

    def _clear_compress_worker(self) -> None:
        if self.compress_worker:
            self.compress_worker.deleteLater()
            self.compress_worker = None
        self._refresh_action_buttons()
        if self._closing:
            self.close()

    def _apply_compress_to_quick(self, cfg: dict) -> None:
        self._collect_all_tabs()
        self.options.output_format = "gif"
        self.options.lossy_level = int(cfg.get("lossy_level", 0) or 0)
        self.options.max_colors = int(cfg.get("colors", 256) or 256)
        raw_opt = cfg.get("opt_level", 2)
        self.options.gifsicle_opt_level = int(2 if raw_opt is None else raw_opt)
        self.options.dither = str(cfg.get("dither", "bayer") or "bayer")
        self.options.drop_every_nth = int(cfg.get("drop_nth", 0) or 0)
        self.options.dedup_frames = bool(cfg.get("dedup", False))
        self.options.strip_metadata = bool(cfg.get("strip_metadata", True))

        target_mb = float(cfg.get("target_size_mb", 0.0) or 0.0)
        self.options.target_size_enabled = target_mb > 0.0
        if target_mb > 0.0:
            self.options.target_size_mb = target_mb

        max_w = int(cfg.get("max_width", 0) or 0)
        if max_w > 0:
            self.options.resize_mode = "fit_width"
            self.options.resize_width = max_w
        else:
            self.options.resize_mode = "original"

        max_fps = float(cfg.get("max_fps", 0.0) or 0.0)
        if max_fps > 0.0:
            self.options.fps_mode = "custom"
            self.options.fps = max_fps
        else:
            self.options.fps_mode = "source"

        self._load_all_tabs(self.options)
        self._update_command_preview()
        self.tabs.setCurrentWidget(self.tab_quick)
        preset_name = str(cfg.get("preset_name", "Custom"))
        self.tab_console.append_log(f"Synced Compress preset ({preset_name}) to Quick Convert.", "accent")
        self.status_label.setText(f"Synced compression settings to Quick Convert: {preset_name}")

    def _animate_progress(self, value: int) -> None:
        self.progress_anim.stop()
        self.progress_anim.setStartValue(self.progress_bar.value())
        self.progress_anim.setEndValue(max(0, min(1000, value)))
        self.progress_anim.start()

    # ------------------------------------------------------------------
    # Frame Studio, Sprite Sheets & Combiner
    # ------------------------------------------------------------------
    def _run_frame_task(self, task: str, kwargs: dict, on_done) -> None:
        if self._is_busy():
            return
        self.frame_worker = FrameTaskWorker(task, kwargs, self)
        self.frame_worker.progress_text.connect(self.status_label.setText)
        self.frame_worker.frames_ready.connect(lambda frames: on_done(frames, None))
        self.frame_worker.result_ready.connect(lambda res: on_done(None, res))
        self.frame_worker.failed.connect(self._on_frame_task_failed)
        self.frame_worker.finished.connect(self._clear_frame_worker)
        self._refresh_action_buttons()
        self.frame_worker.start()

    def _on_frame_task_failed(self, err: str) -> None:
        self.tab_console.append_log(f"Frame Studio error: {err}", "error")
        self.status_label.setText(f"Frame Studio error: {err}")
        set_badge(self.metrics_badge, "Error", "badgeErr")

    def _clear_frame_worker(self) -> None:
        if self.frame_worker:
            self.frame_worker.deleteLater()
            self.frame_worker = None
        self._refresh_action_buttons()

    def _split_row_to_frames(self, row_id: int) -> None:
        self.queue_panel.select_by_id(row_id)
        self.tabs.setCurrentWidget(self.tab_frames)
        self.tab_frames._set_mode(0)
        self._extract_selected_to_frames(self.tab_frames.extract_fps.value())

    def _load_row_in_crop(self, row_id: int) -> None:
        self.queue_panel.select_by_id(row_id)
        self.tabs.setCurrentWidget(self.tab_transform)

    def _extract_selected_to_frames(self, fps: float) -> None:
        ent = self.queue_panel.selected_entry()
        if not ent:
            self.status_label.setText("Select a video or GIF in the queue first to extract frames.")
            return
        src: Path = ent["path"]
        out_dir = self.tab_frames._work_dir / f"ext_{src.stem}"
        ff_exe = resolve_ffmpeg_executable(self.options.ffmpeg_path)

        def _done(frames, _res):
            if frames is not None:
                self.tab_frames.set_frames(frames)
                self.status_label.setText(f"Loaded {len(frames)} frame(s) from {src.name}.")
                set_badge(self.metrics_badge, f"{len(frames)} frames", "badgeOk")

        self._run_frame_task("extract", {"source_path": src, "out_dir": out_dir, "ffmpeg_exe": ff_exe, "fps": fps}, _done)

    def _build_animation_from_frames(self, params: dict) -> None:
        fmt = params.get("output_format", "gif")
        ext = output_extension_for_format(fmt)
        default_dir = Path(self.options.output_dir or ".")
        default_dir.mkdir(parents=True, exist_ok=True)
        out_str, _ = QFileDialog.getSaveFileName(
            self,
            "Save Built Animation",
            str(default_dir / f"custom_animation{ext}"),
            f"Animation (*{ext});;All Files (*)",
        )
        if not out_str:
            return
        self._collect_all_tabs()
        params["output_path"] = Path(out_str)
        params["max_colors"] = self.options.max_colors
        params["dither"] = self.options.dither != "none"
        params["webp_quality"] = self.options.webp_quality
        params["ffmpeg_exe"] = resolve_ffmpeg_executable(self.options.ffmpeg_path)

        def _done(_frames, res: ConversionResult | None):
            if res and res.success:
                self.tab_console.add_completed_file(res.output_path, res.savings_summary())
                self.tab_console.append_log(f"✓ Built animation: {res.output_path}", "ok")
                self.status_label.setText(f"Built {Path(res.output_path).name} ({res.output_frames} frames).")
                set_badge(self.metrics_badge, "Built", "badgeOk")
                if self.options.copy_output_to_clipboard:
                    copy_file_to_clipboard(Path(res.output_path))
                self._open_preview_path(res.output_path)

        self._run_frame_task("build", params, _done)

    def _export_frames_from_studio(self, params: dict) -> None:
        as_zip = bool(params.get("as_zip", False))
        default_dir = Path(self.options.output_dir or ".")
        default_dir.mkdir(parents=True, exist_ok=True)
        if as_zip:
            target_str, _ = QFileDialog.getSaveFileName(
                self, "Export Frames as ZIP", str(default_dir / "frames_export.zip"), "ZIP Archive (*.zip)"
            )
        else:
            target_str = QFileDialog.getExistingDirectory(self, "Choose Folder for Exported Frames", str(default_dir))
        if not target_str:
            return

        def _done(_frames, res: ConversionResult | None):
            if res and res.success:
                self.status_label.setText(f"Exported frames to {res.output_path}")
                self.tab_console.append_log(f"✓ Exported frames: {res.output_path}", "ok")

        self._run_frame_task(
            "export_frames",
            {"frames": params["frames"], "target": Path(target_str), "img_format": "png", "as_zip": as_zip},
            _done,
        )

    def _make_sprite_from_studio(self, params: dict) -> None:
        if not params.get("frames"):
            self.status_label.setText("Load images or extract frames in Frame Editor first.")
            return
        default_dir = Path(self.options.output_dir or ".")
        default_dir.mkdir(parents=True, exist_ok=True)
        out_str, _ = QFileDialog.getSaveFileName(
            self, "Save Sprite Sheet PNG", str(default_dir / "sprite_sheet.png"), "PNG Image (*.png)"
        )
        if not out_str:
            return
        params["output_path"] = Path(out_str)

        def _done(_frames, res: ConversionResult | None):
            if res and res.success:
                self.tab_console.add_completed_file(res.output_path)
                self.status_label.setText(f"Saved sprite sheet: {Path(res.output_path).name}")
                self._open_preview_path(res.output_path)

        self._run_frame_task("make_sprite", params, _done)

    def _cut_sprite_into_studio(self, params: dict) -> None:
        def _done(frames, _res):
            if frames is not None:
                self.tab_frames.set_frames(frames)
                self.tab_frames._set_mode(0)
                self.status_label.setText(f"Sliced sprite sheet into {len(frames)} frame(s).")

        self._run_frame_task("cut_sprite", params, _done)

    def _combine_queue_items(self, params: dict) -> None:
        items = self.queue_panel.all_items()
        if len(items) < 2:
            self.status_label.setText("Add at least 2 videos or GIFs to the Queue on the left to combine.")
            return
        fmt = params.get("output_format", "gif")
        ext = output_extension_for_format(fmt)
        default_dir = Path(self.options.output_dir or ".")
        default_dir.mkdir(parents=True, exist_ok=True)
        out_str, _ = QFileDialog.getSaveFileName(
            self, "Save Combined Animation", str(default_dir / f"combined{ext}"), f"Animation (*{ext});;All Files (*)"
        )
        if not out_str:
            return
        params["paths"] = [p for _rid, p, _info in items]
        params["output_path"] = Path(out_str)
        params["ffmpeg_exe"] = resolve_ffmpeg_executable(self.options.ffmpeg_path)

        def _done(_frames, res: ConversionResult | None):
            if res and res.success:
                self.tab_console.add_completed_file(res.output_path, res.savings_summary())
                self.status_label.setText(f"Combined {len(items)} files → {Path(res.output_path).name}")
                self._open_preview_path(res.output_path)

        self._run_frame_task("combine", params, _done)

    # ------------------------------------------------------------------
    # Preview Dialog
    # ------------------------------------------------------------------
    def _open_selected_preview(self) -> None:
        ent = self.queue_panel.selected_entry()
        if ent:
            self._open_preview_for_row(ent["id"])

    def _open_preview_for_row(self, row_id: int) -> None:
        ent = self.queue_panel.entry_by_id(row_id)
        if not ent:
            return
        res: ConversionResult | None = ent["result"]
        target = Path(res.output_path) if (res and res.success and Path(res.output_path).exists()) else ent["path"]
        dlg = PreviewDialog(target, result=res, info=ent["info"], parent=self)
        dlg.send_to_frames_requested.connect(self._split_path_to_frames)
        dlg.exec()

    def _open_preview_path(self, path_str: str) -> None:
        p = Path(path_str)
        if not p.exists():
            return
        dlg = PreviewDialog(p, parent=self)
        dlg.send_to_frames_requested.connect(self._split_path_to_frames)
        dlg.exec()

    def _split_path_to_frames(self, path_str: str) -> None:
        p = Path(path_str)
        if not p.is_file():
            return
        self.tabs.setCurrentWidget(self.tab_frames)
        self.tab_frames._set_mode(0)
        ff_exe = resolve_ffmpeg_executable(self.options.ffmpeg_path)
        out_dir = self.tab_frames._work_dir / f"ext_{p.stem}"

        def _done(frames, _res):
            if frames is not None:
                self.tab_frames.set_frames(frames)
                self.status_label.setText(f"Loaded {len(frames)} frame(s) from {p.name}.")

        self._run_frame_task("extract", {"source_path": p, "out_dir": out_dir, "ffmpeg_exe": ff_exe, "fps": 0.0}, _done)

    # ------------------------------------------------------------------
    # Close Event
    # ------------------------------------------------------------------
    def closeEvent(self, event) -> None:
        if self._is_busy():
            ans = QMessageBox.question(
                self,
                "Operation in Progress",
                "An active task is still running. Cancel it and close Ilaria Gif Maker?",
            )
            if ans != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
            self._closing = True
            self.cancel_active_task()
            event.ignore()
            return

        self._watch_timer.stop()
        self._scrub_timer.stop()
        if self.probe_worker and self.probe_worker.isRunning():
            self.probe_worker.requestInterruption()
            self.probe_worker.wait(1500)
        if self.seek_worker and self.seek_worker.isRunning():
            self.seek_worker.requestInterruption()
            self.seek_worker.wait(1000)
        if self.autocrop_worker and self.autocrop_worker.isRunning():
            self.autocrop_worker.requestInterruption()
            self.autocrop_worker.wait(1000)
        for w in list(self._dying_probes) + list(self._dying_seeks):
            if w.isRunning():
                w.wait(1000)
        if self.tool_worker and self.tool_worker.isRunning():
            self.tool_worker.wait(1500)

        self.tab_frames.cleanup()
        self._save_config_file()
        self.settings.setValue("geometry", self.saveGeometry())
        super().closeEvent(event)


def main() -> None:
    _setup_logging()
    if sys.platform == "win32":
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Ilaria.GifMaker")
    app = QApplication(sys.argv)
    install_no_wheel_guard(app)
    app.setApplicationDisplayName("Ilaria Gif Maker")
    ico = ASSETS_DIR / "icon.ico"
    png = ASSETS_DIR / "icon.png"
    if ico.is_file():
        app.setWindowIcon(QIcon(str(ico)))
    elif png.is_file():
        app.setWindowIcon(QIcon(str(png)))
    app.setStyleSheet(load_stylesheet())
    win = Studio()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
