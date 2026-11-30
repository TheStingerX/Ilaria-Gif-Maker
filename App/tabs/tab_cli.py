"""Advanced Page 5: Executables, Raw FFmpeg Filters/Args & Live CLI Command Preview."""
from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLineEdit,
    QPlainTextEdit,
    QWidget,
)

from options_model import GifOptions
from theme import make_button, make_label, make_scroll_tab, make_subcard, make_switch_row


class CliEngineTab(QWidget):
    changed = Signal()

    def __init__(self, compact: bool = False, parent=None):
        super().__init__(parent)
        self._loading = False

        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll, _content, layout = make_scroll_tab(compact)
        outer.addWidget(scroll)

        # --- Binaries ---
        bin_card, bin_lay = make_subcard("FFmpeg, FFprobe & Gifsicle Executables")
        bgrid = QGridLayout()
        bgrid.setHorizontalSpacing(8)
        bgrid.setVerticalSpacing(8)
        bgrid.setColumnStretch(1, 1)

        for r, (lbl, attr, ph, picker) in enumerate((
            ("FFmpeg", "ffmpeg_path", "Auto-detected from App\\bin / PATH / WinGet", self._pick_ffmpeg),
            ("FFprobe", "ffprobe_path", "Auto-detected alongside FFmpeg", self._pick_ffprobe),
            ("Gifsicle (optional)", "gifsicle_path", "Optional for --lossy=N optimization", self._pick_gifsicle),
        )):
            bgrid.addWidget(make_label(lbl, "muted"), r, 0)
            edit = QLineEdit()
            edit.setPlaceholderText(ph)
            edit.textChanged.connect(self._emit_changed)
            setattr(self, attr, edit)
            bgrid.addWidget(edit, r, 1)
            bgrid.addWidget(make_button("Browse…", picker), r, 2)
        bin_lay.addLayout(bgrid)
        layout.addWidget(bin_card)

        # --- Raw Filters & Arguments ---
        raw_card, raw_lay = make_subcard("Extra FFmpeg Filter & CLI Arguments")
        raw_lay.addWidget(make_label("Extra raw -vf filter chain (appended before palettegen):", "muted"))
        self.extra_vf = QLineEdit()
        self.extra_vf.setPlaceholderText("e.g. tblend=all_mode=average")
        self.extra_vf.textChanged.connect(self._emit_changed)
        raw_lay.addWidget(self.extra_vf)

        raw_lay.addWidget(make_label("Extra raw FFmpeg output CLI args (appended verbatim):", "muted"))
        self.extra_args = QLineEdit()
        self.extra_args.setPlaceholderText("e.g. -threads 4")
        self.extra_args.textChanged.connect(self._emit_changed)
        raw_lay.addWidget(self.extra_args)

        row_verb, self.verbose = make_switch_row(
            "Verbose FFmpeg logging",
            "Print full filtergraphs and FFmpeg diagnostic lines to Log & History.",
        )
        self.verbose.toggled.connect(self._emit_changed)
        raw_lay.addWidget(row_verb)
        layout.addWidget(raw_card)

        # --- Live Command Preview ---
        cmd_card, cmd_lay = make_subcard("Live FFmpeg CLI Command Preview")
        cmd_hdr = QHBoxLayout()
        cmd_hdr.addWidget(make_label("Command assembled dynamically from all GUI tabs:", "muted"))
        cmd_hdr.addStretch()
        cmd_hdr.addWidget(make_button("Copy command", self._copy_preview, "primary"))
        cmd_lay.addLayout(cmd_hdr)

        self.command_preview = QPlainTextEdit()
        self.command_preview.setObjectName("mono")
        self.command_preview.setReadOnly(True)
        self.command_preview.setMinimumHeight(110)
        self.command_preview.setMaximumHeight(160)
        cmd_lay.addWidget(self.command_preview)
        layout.addWidget(cmd_card)
        layout.addStretch()

    def _emit_changed(self, *_args) -> None:
        if not self._loading:
            self.changed.emit()

    def _pick_ffmpeg(self) -> None:
        p, _ = QFileDialog.getOpenFileName(self, "Select ffmpeg.exe", "", "Executables (*.exe);;All Files (*)")
        if p:
            self.ffmpeg_path.setText(p)

    def _pick_ffprobe(self) -> None:
        p, _ = QFileDialog.getOpenFileName(self, "Select ffprobe.exe", "", "Executables (*.exe);;All Files (*)")
        if p:
            self.ffprobe_path.setText(p)

    def _pick_gifsicle(self) -> None:
        p, _ = QFileDialog.getOpenFileName(self, "Select gifsicle.exe", "", "Executables (*.exe);;All Files (*)")
        if p:
            self.gifsicle_path.setText(p)

    def _copy_preview(self) -> None:
        QApplication.clipboard().setText(self.command_preview.toPlainText())

    def set_command_preview(self, text: str) -> None:
        self.command_preview.setPlainText(text)

    def load_options(self, opts: GifOptions) -> None:
        self._loading = True
        try:
            self.ffmpeg_path.setText(opts.ffmpeg_path)
            self.ffprobe_path.setText(opts.ffprobe_path)
            self.gifsicle_path.setText(opts.gifsicle_path)
            self.extra_vf.setText(opts.extra_vf)
            self.extra_args.setText(opts.extra_args)
            self.verbose.setChecked(opts.verbose)
        finally:
            self._loading = False

    def save_options(self, opts: GifOptions) -> None:
        opts.ffmpeg_path = self.ffmpeg_path.text().strip()
        opts.ffprobe_path = self.ffprobe_path.text().strip()
        opts.gifsicle_path = self.gifsicle_path.text().strip()
        opts.extra_vf = self.extra_vf.text().strip()
        opts.extra_args = self.extra_args.text().strip()
        opts.verbose = self.verbose.isChecked()
