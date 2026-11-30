"""Advanced Page 3: Output Filename Templates, Collision Handling & Filename Hygiene."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QComboBox, QGridLayout, QHBoxLayout, QLineEdit, QSpinBox, QWidget

from gif_engine import format_output_path
from models import MediaInfo
from options_model import GifOptions
from theme import configure_combo, make_button, make_label, make_scroll_tab, make_subcard, make_switch_row

_SAMPLE_PATH = Path("My Epic Gameplay Clip.mp4")
_SAMPLE_INFO = MediaInfo(path=str(_SAMPLE_PATH), filename=_SAMPLE_PATH.name, width=1920, height=1080, fps=60.0)


class FilesNamingTab(QWidget):
    changed = Signal()

    def __init__(self, compact: bool = False, parent=None):
        super().__init__(parent)
        self._loading = False

        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll, _content, layout = make_scroll_tab(compact)
        outer.addWidget(scroll)

        # --- Output Template ---
        tpl_card, tpl_lay = make_subcard("Output Filename Template")
        tpl_top = QHBoxLayout()
        tpl_top.setSpacing(8)
        self.tpl_preset = configure_combo(QComboBox())
        for lbl, pat in (
            ("Source Name (Default)", "{name}"),
            ("Name + Width & FPS", "{name}_{width}px_{fps}fps"),
            ("Date Subfolder / Name", "{date}/{name}"),
            ("Name + Timestamp", "{name}_{date}_{time}"),
        ):
            self.tpl_preset.addItem(lbl, pat)
        self.tpl_preset.currentIndexChanged.connect(self._apply_tpl_preset)
        tpl_top.addWidget(make_label("Quick presets:", "muted"))
        tpl_top.addWidget(self.tpl_preset, 1)
        tpl_lay.addLayout(tpl_top)

        self.output_template = QLineEdit()
        self.output_template.setToolTip("Path template relative to Output Folder (supports / subfolders)")
        self.output_template.textChanged.connect(self._on_template_changed)
        tpl_lay.addWidget(self.output_template)

        token_row = QHBoxLayout()
        token_row.setSpacing(5)
        for token in ("{name}", "{fps}", "{width}", "{height}", "{format}", "{date}", "{time}"):
            token_row.addWidget(make_button(token, lambda _=False, t=token: self._insert_token(t), "chip"))
        token_row.addStretch()
        tpl_lay.addLayout(token_row)

        self.preview_label = make_label("Preview: My Epic Gameplay Clip.gif", "muted", word_wrap=True)
        tpl_lay.addWidget(self.preview_label)
        layout.addWidget(tpl_card)

        # --- Collisions & Hygiene ---
        fs_card, fs_lay = make_subcard("Collisions & Filename Rules")
        fs_grid = QGridLayout()
        fs_grid.setHorizontalSpacing(12)
        fs_grid.setVerticalSpacing(8)
        fs_grid.setColumnStretch(0, 1)
        fs_grid.setColumnStretch(1, 1)

        fs_grid.addWidget(make_label("When output file exists", "muted"), 0, 0)
        self.overwrite_mode = configure_combo(QComboBox())
        self.overwrite_mode.addItem("Auto-rename: clip (1).gif", "rename")
        self.overwrite_mode.addItem("Overwrite existing file", "overwrite")
        self.overwrite_mode.addItem("Skip existing file", "skip")
        self.overwrite_mode.currentIndexChanged.connect(self._emit_changed)
        fs_grid.addWidget(self.overwrite_mode, 1, 0)

        fs_grid.addWidget(make_label("Max filename component length", "muted"), 0, 1)
        self.trim_filenames = QSpinBox()
        self.trim_filenames.setRange(40, 240)
        self.trim_filenames.setSuffix(" chars")
        self.trim_filenames.valueChanged.connect(self._on_template_changed)
        fs_grid.addWidget(self.trim_filenames, 1, 1)
        fs_lay.addLayout(fs_grid)

        for title, sub, attr in (
            ("Windows-safe filenames", "Replaces reserved characters (<>:\"/\\|?*) and device names safely.", "windows_filenames"),
            ("ASCII-only filenames", "Transliterates accents and strips non-ASCII characters.", "restrict_filenames"),
        ):
            row, sw = make_switch_row(title, sub)
            sw.toggled.connect(self._on_template_changed)
            setattr(self, attr, sw)
            fs_lay.addWidget(row)
        layout.addWidget(fs_card)
        layout.addStretch()

    def _emit_changed(self, *_args) -> None:
        if not self._loading:
            self.changed.emit()

    def _on_template_changed(self, *_args) -> None:
        self._update_preview()
        self._emit_changed()

    def _update_preview(self) -> None:
        tmp = GifOptions(
            output_dir="",
            output_template=self.output_template.text().strip() or "{name}",
            windows_filenames=self.windows_filenames.isChecked(),
            restrict_filenames=self.restrict_filenames.isChecked(),
            trim_filenames=self.trim_filenames.value(),
        )
        rendered = format_output_path(_SAMPLE_PATH, tmp, info=_SAMPLE_INFO)
        self.preview_label.setText(f"Preview: {rendered.as_posix()}")

    def _apply_tpl_preset(self) -> None:
        if self._loading:
            return
        pat = self.tpl_preset.currentData()
        if pat:
            self.output_template.setText(pat)

    def _insert_token(self, token: str) -> None:
        cur = self.output_template.text()
        pos = self.output_template.cursorPosition()
        self.output_template.setText(cur[:pos] + token + cur[pos:])
        self.output_template.setFocus()

    def load_options(self, opts: GifOptions) -> None:
        self._loading = True
        try:
            self.output_template.setText(opts.output_template)
            idx = self.tpl_preset.findData(opts.output_template)
            if idx >= 0:
                self.tpl_preset.setCurrentIndex(idx)
            self.overwrite_mode.setCurrentIndex(max(0, self.overwrite_mode.findData(opts.overwrite_mode)))
            self.trim_filenames.setValue(int(opts.trim_filenames))
            self.windows_filenames.setChecked(opts.windows_filenames)
            self.restrict_filenames.setChecked(opts.restrict_filenames)
            self._update_preview()
        finally:
            self._loading = False

    def save_options(self, opts: GifOptions) -> None:
        opts.output_template = self.output_template.text().strip() or "{name}"
        opts.overwrite_mode = self.overwrite_mode.currentData() or "rename"
        opts.trim_filenames = self.trim_filenames.value()
        opts.windows_filenames = self.windows_filenames.isChecked()
        opts.restrict_filenames = self.restrict_filenames.isChecked()
