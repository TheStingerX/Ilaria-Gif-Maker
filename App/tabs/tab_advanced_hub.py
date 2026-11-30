"""Tab 5: Unified Advanced Settings hub with left section navigation."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLineEdit,
    QListWidget,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from options_model import GifOptions, HWACCEL_CHOICES
from theme import (
    configure_combo,
    make_badge,
    make_button,
    make_label,
    make_scroll_tab,
    make_subcard,
    make_switch_row,
)

_SECTION_TITLES: tuple[str, ...] = (
    "Presets & System",
    "Palette & Optimize",
    "Files & Naming",
    "Automation & Drop",
    "CLI & Engine",
    "Log & History",
)


class AdvancedSettingsTab(QWidget):
    changed = Signal()
    apply_preset_requested = Signal()
    save_preset_requested = Signal()
    import_json_requested = Signal()
    export_json_requested = Signal()
    reset_defaults_requested = Signal()
    tool_action_requested = Signal(str, str)
    recheck_tools_requested = Signal()

    def __init__(
        self,
        *,
        tab_palette: QWidget,
        tab_files: QWidget,
        tab_cli: QWidget,
        tab_console: QWidget,
        compact: bool = False,
        parent=None,
    ):
        super().__init__(parent)
        self._loading = False
        self._tools_state = {
            "ffmpeg": False,
            "ffprobe": False,
            "pillow": False,
            "gifsicle": False,
        }

        root = QHBoxLayout(self)
        margin = 8 if compact else 10
        root.setContentsMargins(margin, margin, margin, margin)
        root.setSpacing(10)

        self.nav_list = QListWidget()
        self.nav_list.setObjectName("advNav")
        self.nav_list.setFixedWidth(166)
        self.nav_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.nav_list.setSpacing(2)
        for label in _SECTION_TITLES:
            self.nav_list.addItem(label)
        root.addWidget(self.nav_list)

        self.stack = QStackedWidget()
        root.addWidget(self.stack, 1)

        # Page 0: Presets & System
        page0_scroll, _c0, p0_lay = make_scroll_tab(compact)
        env_card, env_lay = make_subcard("System Environment & Tools")
        env_grid = QGridLayout()
        env_grid.setHorizontalSpacing(10)
        env_grid.setVerticalSpacing(8)
        env_grid.setColumnStretch(0, 1)

        self.badge_ffmpeg = make_badge("FFmpeg: checking…", "badge")
        self.badge_ffprobe = make_badge("FFprobe: checking…", "badge")
        self.badge_pillow = make_badge("Pillow: checking…", "badge")
        self.badge_gifsicle = make_badge("Gifsicle: checking…", "badge")

        self.btn_dl_ffmpeg = make_button(
            "Download",
            lambda: self.tool_action_requested.emit("ffmpeg", "install"),
            tooltip="Download & install FFmpeg (WinGet Gyan.FFmpeg or portable App\\bin)",
        )
        self.btn_upd_ffmpeg = make_button(
            "Update",
            lambda: self.tool_action_requested.emit("ffmpeg", "upgrade"),
            tooltip="Update FFmpeg to the latest release",
        )
        self.btn_dl_ffprobe = make_button(
            "Download",
            lambda: self.tool_action_requested.emit("ffprobe", "install"),
            tooltip="Download & install FFprobe (bundled with Gyan.FFmpeg)",
        )
        self.btn_upd_ffprobe = make_button(
            "Update",
            lambda: self.tool_action_requested.emit("ffprobe", "upgrade"),
            tooltip="Update FFprobe to the latest release",
        )
        self.btn_dl_pillow = make_button(
            "Download",
            lambda: self.tool_action_requested.emit("pillow", "install"),
            tooltip="Download / reinstall Pillow inside the Python environment",
        )
        self.btn_upd_pillow = make_button(
            "Update",
            lambda: self.tool_action_requested.emit("pillow", "upgrade"),
            tooltip="Update Pillow to the latest PyPI release",
        )
        self.btn_dl_gifsicle = make_button(
            "Download",
            lambda: self.tool_action_requested.emit("gifsicle", "install"),
            tooltip="Download & install 64-bit Gifsicle into App\\bin\\gifsicle.exe",
        )
        self.btn_upd_gifsicle = make_button(
            "Update",
            lambda: self.tool_action_requested.emit("gifsicle", "upgrade"),
            tooltip="Update Gifsicle to the latest Windows build",
        )

        self._dl_buttons = {
            "ffmpeg": self.btn_dl_ffmpeg,
            "ffprobe": self.btn_dl_ffprobe,
            "pillow": self.btn_dl_pillow,
            "gifsicle": self.btn_dl_gifsicle,
        }
        self._upd_buttons = {
            "ffmpeg": self.btn_upd_ffmpeg,
            "ffprobe": self.btn_upd_ffprobe,
            "pillow": self.btn_upd_pillow,
            "gifsicle": self.btn_upd_gifsicle,
        }

        for r, (title_txt, desc_txt, badge_w, dl_btn, upd_btn) in enumerate((
            ("FFmpeg", "Video decoding, filtergraphs, GIF/WebP/APNG/AVIF/MP4", self.badge_ffmpeg, self.btn_dl_ffmpeg, self.btn_upd_ffmpeg),
            ("FFprobe", "Resolution, FPS, duration & stream metadata inspector", self.badge_ffprobe, self.btn_dl_ffprobe, self.btn_upd_ffprobe),
            ("Pillow", "Frame editor, sprite sheets & lossless/lossy GIF assembly", self.badge_pillow, self.btn_dl_pillow, self.btn_upd_pillow),
            ("Gifsicle", "Extra lossy LZW compression (-O3 / --lossy)", self.badge_gifsicle, self.btn_dl_gifsicle, self.btn_upd_gifsicle),
        )):
            lbl_box = QVBoxLayout()
            lbl_box.setContentsMargins(0, 0, 0, 0)
            lbl_box.setSpacing(1)
            lbl_box.addWidget(make_label(title_txt, "strong"))
            lbl_box.addWidget(make_label(desc_txt, "muted", word_wrap=True))
            dl_btn.setMinimumWidth(86)
            upd_btn.setMinimumWidth(78)
            env_grid.addLayout(lbl_box, r, 0)
            env_grid.addWidget(badge_w, r, 1, alignment=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            env_grid.addWidget(dl_btn, r, 2, alignment=Qt.AlignmentFlag.AlignVCenter)
            env_grid.addWidget(upd_btn, r, 3, alignment=Qt.AlignmentFlag.AlignVCenter)
        env_lay.addLayout(env_grid)

        env_bar = QHBoxLayout()
        env_bar.setSpacing(8)
        self.btn_tool_download_missing = make_button(
            "Download Missing",
            lambda: self.tool_action_requested.emit("download_missing", "install"),
            tooltip="Download and install any missing environment tools",
        )
        self.btn_tool_update_all = make_button(
            "Update All Tools",
            lambda: self.tool_action_requested.emit("update_all", "upgrade"),
            "primary",
            tooltip="Update FFmpeg, FFprobe, Pillow, and Gifsicle in sequence",
        )
        self.btn_tool_recheck = make_button("Recheck", self.recheck_tools_requested.emit)
        self.btn_tool_view_log = make_button("View Log", self.show_log)
        env_bar.addWidget(self.btn_tool_download_missing)
        env_bar.addWidget(self.btn_tool_update_all)
        env_bar.addWidget(self.btn_tool_recheck)
        env_bar.addStretch()
        env_bar.addWidget(self.btn_tool_view_log)
        env_lay.addLayout(env_bar)
        p0_lay.addWidget(env_card)

        preset_card, preset_lay = make_subcard("Presets & Configuration")
        row1 = QHBoxLayout()
        row1.setSpacing(8)
        row1.addWidget(make_label("Preset:", "brand"))
        self.preset_combo = configure_combo(QComboBox())
        self.preset_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.preset_combo.setMinimumContentsLength(12)
        row1.addWidget(self.preset_combo, 1)
        row1.addWidget(make_button("Apply preset", self.apply_preset_requested.emit, "primary"))
        row1.addWidget(make_button("Save preset…", self.save_preset_requested.emit))
        preset_lay.addLayout(row1)

        row2 = QHBoxLayout()
        row2.setSpacing(8)
        row2.addWidget(make_button("Import JSON…", self.import_json_requested.emit))
        row2.addWidget(make_button("Export JSON…", self.export_json_requested.emit))
        row2.addStretch()
        row2.addWidget(make_button("Reset defaults", self.reset_defaults_requested.emit))
        preset_lay.addLayout(row2)
        p0_lay.addWidget(preset_card)
        p0_lay.addStretch()

        # Page 3: Automation & Drop
        page_auto_scroll, _ca, pa_lay = make_scroll_tab(compact)
        auto_card, auto_lay = make_subcard("Drag & Drop Behavior, Performance & Watch Folder")

        row_drop, self.auto_convert_on_drop = make_switch_row(
            "Instant Convert on Drop",
            "Automatically start converting videos immediately when dropped onto the window or exe.",
        )
        row_probe, self.auto_probe_on_add = make_switch_row(
            "Auto-probe dropped media metadata",
            "Reads resolution, FPS, duration, and extracts a thumbnail automatically.",
        )
        self.auto_convert_on_drop.toggled.connect(self._emit_changed)
        self.auto_probe_on_add.toggled.connect(self._emit_changed)
        auto_lay.addWidget(row_drop)
        auto_lay.addWidget(row_probe)

        agrid = QGridLayout()
        agrid.setHorizontalSpacing(12)
        agrid.setVerticalSpacing(8)
        agrid.setColumnStretch(0, 1)
        agrid.setColumnStretch(1, 1)

        agrid.addWidget(make_label("Parallel batch workers (1–4)", "muted"), 0, 0)
        self.max_concurrent_jobs = QSpinBox()
        self.max_concurrent_jobs.setRange(1, 4)
        self.max_concurrent_jobs.valueChanged.connect(self._emit_changed)
        agrid.addWidget(self.max_concurrent_jobs, 1, 0)

        agrid.addWidget(make_label("Hardware decode acceleration", "muted"), 0, 1)
        self.hwaccel = configure_combo(QComboBox())
        for lbl, val in HWACCEL_CHOICES:
            self.hwaccel.addItem(lbl, val)
        self.hwaccel.currentIndexChanged.connect(self._emit_changed)
        agrid.addWidget(self.hwaccel, 1, 1)
        auto_lay.addLayout(agrid)

        row_watch, self.watch_folder_enabled = make_switch_row(
            "Watch folder for new videos & auto-convert",
            "Monitors the folder below every 3 seconds and converts newly saved clips automatically.",
        )
        self.watch_folder_enabled.toggled.connect(self._emit_changed)
        auto_lay.addWidget(row_watch)

        wrow = QHBoxLayout()
        wrow.setSpacing(8)
        self.watch_folder_path = QLineEdit()
        self.watch_folder_path.setPlaceholderText("Select watch folder (e.g. Screen Recordings)…")
        self.watch_folder_path.textChanged.connect(self._emit_changed)
        wrow.addWidget(self.watch_folder_path, 1)
        wrow.addWidget(make_button("Browse…", self._pick_watch_folder))
        auto_lay.addLayout(wrow)
        pa_lay.addWidget(auto_card)
        pa_lay.addStretch()

        self.stack.addWidget(page0_scroll)
        self.stack.addWidget(tab_palette)
        self.stack.addWidget(tab_files)
        self.stack.addWidget(page_auto_scroll)
        self.stack.addWidget(tab_cli)
        self.stack.addWidget(tab_console)

        self.nav_list.currentRowChanged.connect(self.stack.setCurrentIndex)
        self.nav_list.setCurrentRow(0)

    def _emit_changed(self, *_args) -> None:
        if not self._loading:
            self.changed.emit()

    def _pick_watch_folder(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Select Watch Folder", self.watch_folder_path.text().strip())
        if d:
            self.watch_folder_path.setText(d)

    def select_section(self, index: int) -> None:
        idx = max(0, min(self.nav_list.count() - 1, int(index)))
        self.nav_list.setCurrentRow(idx)

    def show_log(self) -> None:
        self.select_section(5)

    @staticmethod
    def _set_btn_primary(btn, is_primary: bool) -> None:
        btn.setObjectName("primary" if is_primary else "")
        btn.style().unpolish(btn)
        btn.style().polish(btn)

    def update_tools_state(self, info: dict) -> None:
        self._tools_state = {
            "ffmpeg": bool(info.get("ffmpeg_path")),
            "ffprobe": bool(info.get("ffprobe_path")),
            "pillow": bool(info.get("pillow_version")),
            "gifsicle": bool(info.get("gifsicle_path")),
        }
        any_missing = False
        for key, installed in self._tools_state.items():
            dl_btn = self._dl_buttons[key]
            upd_btn = self._upd_buttons[key]
            if installed:
                dl_btn.setText("Reinstall")
                self._set_btn_primary(dl_btn, False)
                upd_btn.setEnabled(True)
            else:
                any_missing = True
                dl_btn.setText("Download")
                self._set_btn_primary(dl_btn, True)
                upd_btn.setEnabled(True)

        self._set_btn_primary(self.btn_tool_download_missing, any_missing)
        self._set_btn_primary(self.btn_tool_update_all, not any_missing)

    def set_tools_busy(self, busy: bool) -> None:
        for btn in (
            *self._dl_buttons.values(),
            *self._upd_buttons.values(),
            self.btn_tool_download_missing,
            self.btn_tool_update_all,
            self.btn_tool_recheck,
        ):
            btn.setEnabled(not busy)

    def load_options(self, opts: GifOptions) -> None:
        self._loading = True
        try:
            self.auto_convert_on_drop.setChecked(opts.auto_convert_on_drop)
            self.auto_probe_on_add.setChecked(opts.auto_probe_on_add)
            self.max_concurrent_jobs.setValue(int(opts.max_concurrent_jobs))
            self.hwaccel.setCurrentIndex(max(0, self.hwaccel.findData(opts.hwaccel)))
            self.watch_folder_enabled.setChecked(opts.watch_folder_enabled)
            self.watch_folder_path.setText(opts.watch_folder_path)
        finally:
            self._loading = False

    def save_options(self, opts: GifOptions) -> None:
        opts.auto_convert_on_drop = self.auto_convert_on_drop.isChecked()
        opts.auto_probe_on_add = self.auto_probe_on_add.isChecked()
        opts.max_concurrent_jobs = self.max_concurrent_jobs.value()
        opts.hwaccel = self.hwaccel.currentData() or "auto"
        opts.watch_folder_enabled = self.watch_folder_enabled.isChecked()
        opts.watch_folder_path = self.watch_folder_path.text().strip()
