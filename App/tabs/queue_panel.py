"""Left-column Drag & Drop Queue and Live Media Preview panel."""
from __future__ import annotations

import os
from pathlib import Path
import subprocess

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QSizePolicy,
    QVBoxLayout,
)

from models import (
    ALL_MEDIA_EXTENSIONS,
    ConversionResult,
    MediaInfo,
    format_bytes,
    is_supported_media_file,
)
from preview_dialog import AnimatedPreviewWidget, copy_file_to_clipboard
from theme import Switch, make_badge, make_button, make_label, make_subcard, set_badge

_FILE_DIALOG_FILTER = (
    "All Media (*.mp4 *.mkv *.webm *.mov *.avi *.flv *.wmv *.m4v *.ts *.gif *.webp *.apng *.png *.jpg *.jpeg *.bmp *.tiff *.avif);;"
    "Video Files (*.mp4 *.mkv *.webm *.mov *.avi *.flv *.wmv *.m4v *.ts *.m2ts *.mpg *.mpeg *.3gp *.ogv);;"
    "Animated Images (*.gif *.webp *.apng);;"
    "Static Images (*.png *.jpg *.jpeg *.bmp *.tif *.tiff *.avif);;"
    "All Files (*)"
)


class DropZoneFrame(QFrame):
    """Interactive drag-and-drop drop card with click-to-browse and drag visual highlight."""

    paths_dropped = Signal(list)
    clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("dropZone")
        self.setAcceptDrops(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def _set_dragging(self, active: bool) -> None:
        self.setProperty("dragging", "true" if active else "false")
        self.style().unpolish(self)
        self.style().polish(self)

    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            self._set_dragging(True)
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dragLeaveEvent(self, event) -> None:
        self._set_dragging(False)
        super().dragLeaveEvent(event)

    def dropEvent(self, event) -> None:
        self._set_dragging(False)
        if event.mimeData().hasUrls():
            paths = [Path(u.toLocalFile()) for u in event.mimeData().urls() if u.isLocalFile()]
            if paths:
                self.paths_dropped.emit(paths)
                event.acceptProposedAction()
                return
        super().dropEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
            event.accept()
            return
        super().mousePressEvent(event)


def expand_media_paths(raw_paths: list[Path]) -> list[Path]:
    """Expand files & directories into sorted supported media paths."""
    collected: list[Path] = []
    seen: set[str] = set()
    for p in raw_paths:
        if p.is_file() and is_supported_media_file(p):
            key = str(p.resolve()).lower()
            if key not in seen:
                seen.add(key)
                collected.append(p)
        elif p.is_dir():
            for child in sorted(p.rglob("*")):
                if child.is_file() and is_supported_media_file(child):
                    key = str(child.resolve()).lower()
                    if key not in seen:
                        seen.add(key)
                        collected.append(child)
    return collected


class QueuePanel(QFrame):
    queue_changed = Signal()
    selection_changed = Signal(int)
    files_dropped = Signal(list)
    auto_convert_toggled = Signal(bool)
    convert_item_requested = Signal(int)
    preview_requested = Signal(int)
    split_frames_requested = Signal(int)
    load_crop_requested = Signal(int)

    def __init__(self, compact: bool = False, parent=None):
        super().__init__(parent)
        self.setObjectName("card")
        self._next_id = 1
        self._entries: dict[int, dict] = {}
        self._busy = False
        self._preview_mode = "result"  # "source" or "result"

        self.setMinimumWidth(400)
        layout = QVBoxLayout(self)
        v_margin = 10 if compact else 15
        layout.setContentsMargins(16, v_margin, 16, v_margin)
        layout.setSpacing(8 if compact else 10)

        # Header row
        hdr = QHBoxLayout()
        hdr.addWidget(make_label("Queue & Media", "section"))
        hdr.addStretch()
        self.count_badge = make_badge("0 items", "badgeWarn")
        hdr.addWidget(self.count_badge)
        layout.addLayout(hdr)

        # Drag & Drop zone
        self.drop_zone = DropZoneFrame()
        dz_lay = QVBoxLayout(self.drop_zone)
        dz_lay.setContentsMargins(12, 10 if compact else 14, 12, 10 if compact else 12)
        dz_lay.setSpacing(4)
        title_lbl = make_label("Drop Videos, GIFs, or Images Here", "strong")
        title_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sub_lbl = make_label("MP4, MKV, WebM, MOV, AVI, GIF, WebP, PNG, JPG · Click to browse", "muted", word_wrap=True)
        sub_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        dz_lay.addWidget(title_lbl)
        dz_lay.addWidget(sub_lbl)

        # Instant Convert Switch inside drop card
        sw_row = QHBoxLayout()
        sw_row.setContentsMargins(4, 4, 4, 0)
        sw_row.setSpacing(8)
        sw_txt = make_label("Instant Convert on Drop", "strong")
        sw_txt.setToolTip("Automatically start converting dropped videos to GIF immediately")
        self.instant_drop_sw = Switch(checked=False, tooltip="Automatically start converting dropped files immediately")
        self.instant_drop_sw.toggled.connect(self.auto_convert_toggled.emit)
        sw_row.addStretch()
        sw_row.addWidget(sw_txt)
        sw_row.addWidget(self.instant_drop_sw)
        sw_row.addStretch()
        dz_lay.addLayout(sw_row)

        self.drop_zone.paths_dropped.connect(self._on_drop_zone_paths)
        self.drop_zone.clicked.connect(self.browse_files)
        layout.addWidget(self.drop_zone)

        # Queue Buttons (two clean rows so labels never clip)
        btn_row1 = QHBoxLayout()
        btn_row1.setSpacing(6)
        self.add_files_btn = make_button("Add Files…", self.browse_files, "primary")
        self.add_folder_btn = make_button("Add Folder…", self.browse_folder)
        btn_row1.addWidget(self.add_files_btn, 1)
        btn_row1.addWidget(self.add_folder_btn, 1)
        layout.addLayout(btn_row1)

        btn_row2 = QHBoxLayout()
        btn_row2.setSpacing(6)
        self.remove_btn = make_button("Remove", self.remove_selected)
        self.clear_btn = make_button("Clear", self.clear_queue)
        for q_btn in (self.add_files_btn, self.add_folder_btn, self.remove_btn, self.clear_btn):
            q_btn.setProperty("compactBtn", "true")
            q_btn.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        btn_row2.addWidget(self.remove_btn, 1)
        btn_row2.addWidget(self.clear_btn, 1)
        layout.addLayout(btn_row2)

        # Queue List
        self.queue_list = QListWidget()
        self.queue_list.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.queue_list.setMinimumHeight(130)
        self.queue_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.queue_list.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.queue_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.queue_list.customContextMenuRequested.connect(self._show_context_menu)
        self.queue_list.currentRowChanged.connect(self._on_row_changed)
        self.queue_list.itemDoubleClicked.connect(lambda _: self._emit_preview_selected())
        layout.addWidget(self.queue_list, 1)

        # Media Preview Subcard
        insp_frame, insp = make_subcard("Media Preview")
        layout.addWidget(insp_frame)

        insp_top = QHBoxLayout()
        insp_top.setSpacing(12)
        self.thumb_preview = AnimatedPreviewWidget(120, 96)
        insp_top.addWidget(self.thumb_preview)

        meta_col = QVBoxLayout()
        meta_col.setSpacing(4)
        self.media_title = make_label("Drop or add a video to inspect", "strong", word_wrap=True)
        self.media_subtitle = make_label(
            "Shows resolution, FPS, duration, and live animated GIF output preview.",
            "muted",
            word_wrap=True,
        )
        meta_col.addWidget(self.media_title)
        meta_col.addWidget(self.media_subtitle)

        fmt_row = QHBoxLayout()
        fmt_row.setSpacing(6)
        self.media_fmt_badge = make_badge("Ready", "badge")
        fmt_row.addWidget(self.media_fmt_badge)
        fmt_row.addStretch()
        meta_col.addLayout(fmt_row)
        insp_top.addLayout(meta_col, 1)
        insp.addLayout(insp_top)

        self.media_size_badge = make_badge("—", "badge")
        self.media_size_badge.setWordWrap(True)
        self.media_size_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.media_size_badge.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        insp.addWidget(self.media_size_badge)

        # Source / Result toggle + action buttons (balanced rows so "Split Frames" never clips)
        self.open_out_btn = make_button("Open", self._open_selected_output)
        self.inspect_btn = make_button("Inspect", self._emit_preview_selected)
        self.split_btn = make_button("Split Frames", self._emit_split_selected)
        for act_btn in (self.inspect_btn, self.split_btn, self.open_out_btn):
            act_btn.setProperty("compactBtn", "true")
            act_btn.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)

        mode_row = QHBoxLayout()
        mode_row.setSpacing(6)
        mode_row.addWidget(make_label("View:", "muted"))
        self.chip_src = make_button("Source", lambda: self._set_preview_mode("source"), "chip")
        self.chip_res = make_button("Result", lambda: self._set_preview_mode("result"), "chip")
        self.chip_res.setProperty("active", "true")
        mode_row.addWidget(self.chip_src)
        mode_row.addWidget(self.chip_res)
        mode_row.addStretch()
        mode_row.addWidget(self.open_out_btn)
        insp.addLayout(mode_row)

        insp_act = QHBoxLayout()
        insp_act.setSpacing(6)
        insp_act.addWidget(self.inspect_btn, 0)
        insp_act.addWidget(self.split_btn, 1)
        insp.addLayout(insp_act)

        self._refresh_buttons()

    def _on_drop_zone_paths(self, paths: list[Path]) -> None:
        self.files_dropped.emit(paths)

    def browse_files(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, "Add Videos, GIFs, or Images", "", _FILE_DIALOG_FILTER)
        if paths:
            self.files_dropped.emit([Path(p) for p in paths])

    def browse_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Add Folder of Media Files", "")
        if folder:
            self.files_dropped.emit([Path(folder)])

    def set_instant_drop(self, enabled: bool) -> None:
        self.instant_drop_sw.blockSignals(True)
        try:
            self.instant_drop_sw.setChecked(bool(enabled))
        finally:
            self.instant_drop_sw.blockSignals(False)

    def is_instant_drop(self) -> bool:
        return self.instant_drop_sw.isChecked()

    def set_busy(self, busy: bool) -> None:
        self._busy = busy
        self._refresh_buttons()

    def add_paths(self, paths: list[Path], *, select_last: bool = True) -> list[int]:
        media_paths = expand_media_paths(paths)
        added_ids: list[int] = []
        existing_lower = {str(e["path"].resolve()).lower(): eid for eid, e in self._entries.items()}

        for p in media_paths:
            key = str(p.resolve()).lower()
            if key in existing_lower:
                eid = existing_lower[key]
                added_ids.append(eid)
                continue
            row_id = self._next_id
            self._next_id += 1
            entry = {
                "id": row_id,
                "path": p,
                "status": "Queued",
                "info": None,
                "result": None,
            }
            self._entries[row_id] = entry
            item = QListWidgetItem(f"[Queued]  {p.name}")
            item.setData(Qt.ItemDataRole.UserRole, row_id)
            item.setToolTip(str(p))
            self.queue_list.addItem(item)
            added_ids.append(row_id)

        if select_last and added_ids:
            self.select_by_id(added_ids[-1])
        self._update_count_badge()
        self._refresh_buttons()
        self.queue_changed.emit()
        return added_ids

    def select_by_id(self, row_id: int) -> None:
        for i in range(self.queue_list.count()):
            it = self.queue_list.item(i)
            if it and it.data(Qt.ItemDataRole.UserRole) == row_id:
                self.queue_list.setCurrentRow(i)
                return

    def all_items(self) -> list[tuple[int, Path, MediaInfo | None]]:
        out = []
        for i in range(self.queue_list.count()):
            it = self.queue_list.item(i)
            if not it:
                continue
            eid = int(it.data(Qt.ItemDataRole.UserRole))
            ent = self._entries.get(eid)
            if ent:
                out.append((eid, ent["path"], ent["info"]))
        return out

    def entry_by_id(self, row_id: int) -> dict | None:
        return self._entries.get(row_id)

    def selected_entry(self) -> dict | None:
        it = self.queue_list.currentItem()
        if not it:
            return None
        return self._entries.get(int(it.data(Qt.ItemDataRole.UserRole)))

    def _sync_list_item_text(self, row_id: int) -> None:
        ent = self._entries.get(row_id)
        if not ent:
            return
        for i in range(self.queue_list.count()):
            it = self.queue_list.item(i)
            if it and it.data(Qt.ItemDataRole.UserRole) == row_id:
                st = ent["status"]
                p: Path = ent["path"]
                res: ConversionResult | None = ent["result"]
                if res and res.success and res.output_bytes > 0:
                    it.setText(f"[{st}]  {p.name}  ({format_bytes(res.output_bytes)})")
                else:
                    it.setText(f"[{st}]  {p.name}")
                return

    def set_item_status(self, row_id: int, status: str) -> None:
        ent = self._entries.get(row_id)
        if not ent:
            return
        ent["status"] = status
        self._sync_list_item_text(row_id)

    def set_item_info(self, row_id: int, info: MediaInfo) -> None:
        ent = self._entries.get(row_id)
        if not ent:
            return
        ent["info"] = info
        sel = self.selected_entry()
        if sel and sel["id"] == row_id:
            self._refresh_inspector()

    def set_item_result(self, row_id: int, result: ConversionResult) -> None:
        ent = self._entries.get(row_id)
        if not ent:
            return
        ent["result"] = result
        self._sync_list_item_text(row_id)
        sel = self.selected_entry()
        if sel and sel["id"] == row_id:
            self._preview_mode = "result"
            self._refresh_inspector()

    def reset_statuses(self) -> None:
        for row_id, ent in self._entries.items():
            ent["status"] = "Queued"
            self._sync_list_item_text(row_id)

    def remove_selected(self) -> None:
        if self._busy:
            return
        row = self.queue_list.currentRow()
        if row < 0:
            return
        it = self.queue_list.takeItem(row)
        if it:
            eid = int(it.data(Qt.ItemDataRole.UserRole))
            self._entries.pop(eid, None)
        self._update_count_badge()
        self._refresh_buttons()
        self._refresh_inspector()
        self.queue_changed.emit()

    def clear_queue(self) -> None:
        if self._busy:
            return
        self.queue_list.clear()
        self._entries.clear()
        self._update_count_badge()
        self._refresh_buttons()
        self._refresh_inspector()
        self.queue_changed.emit()
        self.selection_changed.emit(-1)

    def _update_count_badge(self) -> None:
        n = self.queue_list.count()
        txt = f"{n} item" if n == 1 else f"{n} items"
        set_badge(self.count_badge, txt, "badgeOk" if n > 0 else "badgeWarn")

    def _set_preview_mode(self, mode: str) -> None:
        self._preview_mode = mode
        self._refresh_inspector()

    def _refresh_inspector(self) -> None:
        ent = self.selected_entry()
        self.chip_src.setProperty("active", "true" if self._preview_mode == "source" else "false")
        self.chip_res.setProperty("active", "true" if self._preview_mode == "result" else "false")
        for chip in (self.chip_src, self.chip_res):
            chip.style().unpolish(chip)
            chip.style().polish(chip)

        if not ent:
            self.thumb_preview.set_placeholder("Drop video or\nselect item")
            self.media_title.setText("Drop or add a video to inspect")
            self.media_subtitle.setText("Shows resolution, FPS, duration, and live animated GIF output preview.")
            set_badge(self.media_fmt_badge, "Ready", "badge")
            set_badge(self.media_size_badge, "—", "badge")
            self.media_size_badge.setToolTip("")
            self._refresh_buttons()
            return

        src: Path = ent["path"]
        info: MediaInfo | None = ent["info"]
        res: ConversionResult | None = ent["result"]

        self.media_title.setText(src.name)
        has_result = res is not None and res.success and Path(res.output_path).is_file()
        self.chip_res.setEnabled(has_result)

        if info:
            sub = f"{info.resolution_str()} · {info.fps_str()} · {info.duration_str()}"
            if info.codec:
                sub += f" · {info.codec.upper()}"
            self.media_subtitle.setText(sub)
            set_badge(self.media_fmt_badge, info.format_tag(), "badge")
        else:
            self.media_subtitle.setText(f"Analyzing {src.name}…")
            set_badge(self.media_fmt_badge, src.suffix.lstrip(".").upper() or "MEDIA", "badge")

        if has_result and res is not None:
            size_txt = res.savings_summary() or format_bytes(res.output_bytes)
            size_tone = "badgeOk"
        elif info and info.file_size_bytes > 0:
            size_txt = info.size_str()
            size_tone = "badge"
        else:
            size_txt = "—"
            size_tone = "badge"
        set_badge(self.media_size_badge, size_txt, size_tone)
        self.media_size_badge.setToolTip("" if size_txt == "—" else size_txt)

        show_result = self._preview_mode == "result" and has_result and res is not None
        if show_result and res is not None:
            out_p = Path(res.output_path)
            if not self.thumb_preview.load_file(out_p):
                if info and info.thumb_bytes:
                    self.thumb_preview.load_bytes(info.thumb_bytes, ext=".png")
                else:
                    self.thumb_preview.set_placeholder(out_p.suffix.upper() or "DONE")
        else:
            if src.suffix.lower() in (".gif", ".webp", ".png", ".jpg", ".jpeg", ".bmp"):
                if not self.thumb_preview.load_file(src):
                    self.thumb_preview.set_placeholder("No\npreview")
            elif info and info.thumb_bytes:
                self.thumb_preview.load_bytes(info.thumb_bytes, ext=".png")
            else:
                self.thumb_preview.set_placeholder("Probing…")
        self._refresh_buttons()

    def _refresh_buttons(self) -> None:
        has_items = self.queue_list.count() > 0
        ent = self.selected_entry()
        has_sel = ent is not None
        has_out = bool(ent and ent["result"] and ent["result"].success and Path(ent["result"].output_path).exists())
        self.remove_btn.setEnabled(has_sel and not self._busy)
        self.clear_btn.setEnabled(has_items and not self._busy)
        self.inspect_btn.setEnabled(has_sel)
        self.split_btn.setEnabled(has_sel and not self._busy)
        self.open_out_btn.setEnabled(has_out)

    def _on_row_changed(self, _row: int) -> None:
        ent = self.selected_entry()
        if ent and ent["result"] and ent["result"].success:
            self._preview_mode = "result"
        else:
            self._preview_mode = "source"
        self._refresh_inspector()
        self.selection_changed.emit(ent["id"] if ent else -1)

    def _emit_preview_selected(self) -> None:
        ent = self.selected_entry()
        if ent:
            self.preview_requested.emit(ent["id"])

    def _emit_split_selected(self) -> None:
        ent = self.selected_entry()
        if ent:
            self.split_frames_requested.emit(ent["id"])

    def _open_selected_output(self) -> None:
        ent = self.selected_entry()
        if not ent or not ent["result"]:
            return
        p = Path(ent["result"].output_path)
        if p.exists():
            if os.name == "nt":
                os.startfile(str(p))
            else:
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(p)))

    def _show_context_menu(self, pos) -> None:
        it = self.queue_list.itemAt(pos)
        if it is None:
            return
        self.queue_list.setCurrentItem(it)
        ent = self.selected_entry()
        if not ent:
            return
        eid = ent["id"]
        res: ConversionResult | None = ent["result"]
        out_p = Path(res.output_path) if (res and res.success) else None

        menu = QMenu(self)
        act_conv = menu.addAction("Convert This Item")
        act_conv.setEnabled(not self._busy)
        act_prev = menu.addAction("Inspect / Preview Output")
        act_crop = menu.addAction("Load Frame in Crop Canvas")
        act_split = menu.addAction("Split into Frame Studio")
        act_split.setEnabled(not self._busy)
        menu.addSeparator()
        act_open = menu.addAction("Open Output File")
        act_exp = menu.addAction("Show Output in Explorer")
        act_copy_file = menu.addAction("Copy Output File to Clipboard")
        act_copy_path = menu.addAction("Copy Output Path")
        has_out = bool(out_p and out_p.exists())
        for act in (act_open, act_exp, act_copy_file, act_copy_path):
            act.setEnabled(has_out)
        menu.addSeparator()
        act_rem = menu.addAction("Remove")
        act_rem.setEnabled(not self._busy)
        act_clr = menu.addAction("Clear Queue")
        act_clr.setEnabled(not self._busy)

        chosen = menu.exec(self.queue_list.mapToGlobal(pos))
        if chosen is None:
            return
        if chosen == act_conv:
            self.convert_item_requested.emit(eid)
        elif chosen == act_prev:
            self.preview_requested.emit(eid)
        elif chosen == act_crop:
            self.load_crop_requested.emit(eid)
        elif chosen == act_split:
            self.split_frames_requested.emit(eid)
        elif chosen == act_open and out_p:
            if os.name == "nt":
                os.startfile(str(out_p))
            else:
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(out_p)))
        elif chosen == act_exp and out_p:
            if os.name == "nt":
                subprocess.Popen(["explorer", f"/select,{out_p}"])
            else:
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(out_p.parent)))
        elif chosen == act_copy_file and out_p:
            copy_file_to_clipboard(out_p)
        elif chosen == act_copy_path and out_p:
            QApplication.clipboard().setText(str(out_p))
        elif chosen == act_rem:
            self.remove_selected()
        elif chosen == act_clr:
            self.clear_queue()
