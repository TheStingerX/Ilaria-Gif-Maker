"""Advanced Page 6: Colorized Console Output & Completed Conversions History."""
from __future__ import annotations

import os
from pathlib import Path
import re
import subprocess

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QHBoxLayout,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QVBoxLayout,
    QWidget,
)

from preview_dialog import copy_file_to_clipboard
from theme import Switch, make_button, make_label, make_subcard

_ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")

_LEVEL_COLORS = {
    "info": "#d7dcf0",
    "accent": "#b6a5ff",
    "ok": "#7ee2b8",
    "warning": "#f5c97a",
    "error": "#ff8aa3",
}


class ConsoleHistoryTab(QWidget):
    preview_file_requested = Signal(str)

    def __init__(self, compact: bool = False, parent=None):
        super().__init__(parent)
        root = QVBoxLayout(self)
        margin = 10 if compact else 14
        root.setContentsMargins(margin, margin, margin, margin)
        root.setSpacing(10 if compact else 12)

        # --- Console output ---
        log_card, log_lay = make_subcard("FFmpeg & Conversion Console Output")
        log_bar = QHBoxLayout()
        log_bar.setSpacing(8)
        log_bar.addWidget(make_label("Auto-scroll", "muted"))
        self.autoscroll = Switch(checked=True)
        log_bar.addWidget(self.autoscroll)
        log_bar.addStretch()
        log_bar.addWidget(make_button("Copy log", self._copy_log))
        log_bar.addWidget(make_button("Export…", self._export_log))
        log_bar.addWidget(make_button("Clear", self.clear_log))
        log_lay.addLayout(log_bar)

        self.console = QPlainTextEdit()
        self.console.setObjectName("mono")
        self.console.setReadOnly(True)
        self.console.setMaximumBlockCount(5000)
        self.console.setMinimumHeight(180)
        log_lay.addWidget(self.console, 1)
        root.addWidget(log_card, 3)

        # --- Completed history ---
        hist_card, hist_lay = make_subcard("Completed GIFs & Animations History")
        self.history_list = QListWidget()
        self.history_list.setMinimumHeight(120)
        self.history_list.itemDoubleClicked.connect(lambda _: self.preview_selected_file())
        hist_lay.addWidget(self.history_list, 1)

        hist_bar = QHBoxLayout()
        hist_bar.setSpacing(8)
        hist_bar.addWidget(make_button("Preview", self.preview_selected_file, "primary"))
        hist_bar.addWidget(make_button("Open file", self.open_selected_file))
        hist_bar.addWidget(make_button("Show in Explorer", self.reveal_selected_file))
        hist_bar.addWidget(make_button("Copy file", self.copy_selected_file))
        hist_bar.addStretch()
        hist_bar.addWidget(make_button("Clear history", self.history_list.clear))
        hist_lay.addLayout(hist_bar)
        root.addWidget(hist_card, 2)

    def append_log(self, text: str, level: str = "info") -> None:
        clean = _ANSI_RE.sub("", text)
        cursor = self.console.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        fmt = QTextCharFormat()
        fmt.setForeground(QColor(_LEVEL_COLORS.get(level, "#d7dcf0")))
        if self.console.document().characterCount() > 1:
            cursor.insertText("\n")
        cursor.insertText(clean, fmt)
        if self.autoscroll.isChecked():
            self.console.setTextCursor(cursor)
            self.console.ensureCursorVisible()

    def clear_log(self) -> None:
        self.console.clear()

    def _copy_log(self) -> None:
        QApplication.clipboard().setText(self.console.toPlainText())

    def _export_log(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export Log", "ilaria_gif_maker_log.txt", "Text files (*.txt)")
        if path:
            Path(path).write_text(self.console.toPlainText(), encoding="utf-8")

    def add_completed_file(self, file_path: str, summary: str = "") -> None:
        p = Path(file_path)
        lbl = f"{p.name}"
        if summary:
            lbl += f"  ({summary})"
        lbl += f"   —   {p.parent}"
        item = QListWidgetItem(lbl)
        item.setData(Qt.ItemDataRole.UserRole, str(p))
        item.setToolTip(str(p))
        self.history_list.insertItem(0, item)
        self.history_list.setCurrentRow(0)

    def _selected_path(self) -> Path | None:
        item = self.history_list.currentItem()
        if not item:
            return None
        return Path(item.data(Qt.ItemDataRole.UserRole))

    def preview_selected_file(self) -> None:
        p = self._selected_path()
        if p and p.exists():
            self.preview_file_requested.emit(str(p))

    def open_selected_file(self) -> None:
        p = self._selected_path()
        if p and p.exists():
            if os.name == "nt":
                os.startfile(str(p))
            else:
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(p)))

    def reveal_selected_file(self) -> None:
        p = self._selected_path()
        if not p:
            return
        if os.name == "nt" and p.exists():
            subprocess.Popen(["explorer", f"/select,{p}"])
        elif p.parent.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(p.parent)))

    def copy_selected_file(self) -> None:
        p = self._selected_path()
        if p and p.exists():
            copy_file_to_clipboard(p)
