"""Tab 4: Frame Editor / GIF Maker, Sprite Sheet Studio, and Media Combiner."""
from __future__ import annotations

from pathlib import Path
import shutil
import tempfile

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from frame_engine import load_images_or_zip_as_frames
from models import ARCHIVE_EXTENSIONS, FrameItem, STATIC_IMAGE_EXTENSIONS
from options_model import GifOptions
from theme import (
    ColorSwatchButton,
    Switch,
    configure_combo,
    make_badge,
    make_button,
    make_label,
    make_scroll_tab,
    make_subcard,
    make_switch_row,
    set_badge,
)


class FramesMakerTab(QWidget):
    changed = Signal()
    extract_selected_requested = Signal(float)
    build_animation_requested = Signal(dict)
    export_frames_requested = Signal(dict)
    make_sprite_requested = Signal(dict)
    cut_sprite_requested = Signal(dict)
    combine_queue_requested = Signal(dict)

    def __init__(self, compact: bool = False, parent=None):
        super().__init__(parent)
        self._loading = False
        self._work_dir = Path(tempfile.mkdtemp(prefix="ilaria_frames_"))
        self._frames: dict[int, FrameItem] = {}
        self._next_uid = 1000
        self.setAcceptDrops(True)

        root = QVBoxLayout(self)
        root.setContentsMargins(10 if compact else 12, 8 if compact else 10, 10 if compact else 12, 8)
        root.setSpacing(8)

        # Segmented top mode switcher
        mode_bar = QHBoxLayout()
        mode_bar.setSpacing(6)
        self._mode_btns: list = []
        for idx, title in enumerate((
            "Frame Editor & GIF Maker",
            "Sprite Sheet Studio",
            "Combine / Stack Clips",
        )):
            btn = make_button(title, lambda _=False, i=idx: self._set_mode(i), "chip")
            self._mode_btns.append(btn)
            mode_bar.addWidget(btn)
        mode_bar.addStretch()
        self.frame_count_badge = make_badge("0 frames", "badge")
        mode_bar.addWidget(self.frame_count_badge)
        root.addLayout(mode_bar)

        self.stack = QStackedWidget()
        root.addWidget(self.stack, 1)

        # ---------------- Page 0: Frame Editor & GIF Maker ----------------
        p0 = QWidget()
        p0_lay = QVBoxLayout(p0)
        p0_lay.setContentsMargins(0, 0, 0, 0)
        p0_lay.setSpacing(8)

        top_bar = QHBoxLayout()
        top_bar.setSpacing(6)
        top_bar.addWidget(make_button("Add Images / ZIP…", self._browse_images, "primary"))
        top_bar.addWidget(make_button("Extract from Selected Queue", self._emit_extract_selected))
        top_bar.addWidget(make_label("Extract FPS (0=native):", "muted"))
        self.extract_fps = QDoubleSpinBox()
        self.extract_fps.setRange(0.0, 60.0)
        self.extract_fps.setDecimals(1)
        self.extract_fps.setSpecialValueText("Native")
        top_bar.addWidget(self.extract_fps)
        top_bar.addStretch()
        p0_lay.addLayout(top_bar)

        edit_bar = QHBoxLayout()
        edit_bar.setSpacing(6)
        edit_bar.addWidget(make_button("Up", lambda: self._move_selected(-1)))
        edit_bar.addWidget(make_button("Down", lambda: self._move_selected(1)))
        edit_bar.addWidget(make_button("Reverse Order", self._reverse_order))
        edit_bar.addWidget(make_button("Duplicate", self._duplicate_selected))
        edit_bar.addWidget(make_button("Delete", self._delete_selected))
        edit_bar.addWidget(make_button("Clear", self.clear_frames))
        edit_bar.addStretch()
        p0_lay.addLayout(edit_bar)

        self.frame_list = QListWidget()
        self.frame_list.setIconSize(QSize(52, 52))
        self.frame_list.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.frame_list.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.frame_list.setMinimumHeight(175)
        self.frame_list.itemChanged.connect(self._on_item_check_changed)
        self.frame_list.currentRowChanged.connect(self._on_frame_selected)
        p0_lay.addWidget(self.frame_list, 1)

        # Maker Options Card
        mk_card, mk_lay = make_subcard("Frame Timing & Animation Assembly (Ezgif GIF Maker)")
        d_row = QHBoxLayout()
        d_row.setSpacing(8)
        d_row.addWidget(make_label("Delay (ms):", "muted"))
        self.delay_spin = QSpinBox()
        self.delay_spin.setRange(10, 30000)
        self.delay_spin.setSingleStep(10)
        self.delay_spin.setValue(100)
        self.delay_spin.setSuffix(" ms")
        d_row.addWidget(self.delay_spin)
        d_row.addWidget(make_button("Apply to Selected", self._apply_delay_selected))
        d_row.addWidget(make_button("Apply to All", self._apply_delay_all))
        d_row.addStretch()
        d_row.addWidget(make_label("Crossfade frames:", "muted"))
        self.crossfade_spin = QSpinBox()
        self.crossfade_spin.setRange(0, 10)
        self.crossfade_spin.setSpecialValueText("Off")
        d_row.addWidget(self.crossfade_spin)
        mk_lay.addLayout(d_row)

        mk_grid = QGridLayout()
        mk_grid.setHorizontalSpacing(10)
        mk_grid.setVerticalSpacing(6)

        mk_grid.addWidget(make_label("Canvas alignment", "muted"), 0, 0)
        self.canvas_mode = configure_combo(QComboBox())
        for lbl, val in (
            ("Pad to Largest Frame", "largest"),
            ("Fit to First Frame", "first"),
            ("Fill & Crop to Largest", "cover"),
            ("Stretch to Largest", "stretch"),
        ):
            self.canvas_mode.addItem(lbl, val)
        mk_grid.addWidget(self.canvas_mode, 1, 0)

        mk_grid.addWidget(make_label("Playback order", "muted"), 0, 1)
        self.maker_playback = configure_combo(QComboBox())
        for lbl, val in (
            ("Normal", "normal"),
            ("Reverse", "reverse"),
            ("Boomerang (Ping-Pong)", "boomerang"),
            ("Reverse Boomerang", "reverse_boomerang"),
        ):
            self.maker_playback.addItem(lbl, val)
        mk_grid.addWidget(self.maker_playback, 1, 1)

        mk_grid.addWidget(make_label("Output format", "muted"), 0, 2)
        self.maker_format = configure_combo(QComboBox())
        for lbl, val in (("GIF", "gif"), ("Animated WebP", "webp"), ("APNG", "apng"), ("MP4", "mp4")):
            self.maker_format.addItem(lbl, val)
        mk_grid.addWidget(self.maker_format, 1, 2)

        mk_grid.addWidget(make_label("Drop every Nth", "muted"), 2, 0)
        self.maker_drop_nth = configure_combo(QComboBox())
        for lbl, val in (("Off", 0), ("Every 2nd", 2), ("Every 3rd", 3), ("Every 4th", 4)):
            self.maker_drop_nth.addItem(lbl, val)
        mk_grid.addWidget(self.maker_drop_nth, 3, 0)

        mk_grid.addWidget(make_label("Loop count", "muted"), 2, 1)
        self.maker_loops = QSpinBox()
        self.maker_loops.setRange(0, 1000)
        self.maker_loops.setSpecialValueText("0 (Infinite)")
        mk_grid.addWidget(self.maker_loops, 3, 1)

        bg_row = QHBoxLayout()
        bg_row.setSpacing(6)
        self.maker_transparent = Switch(checked=True)
        self.maker_bg_color = ColorSwatchButton("#000000")
        bg_row.addWidget(make_label("Transparent", "muted"))
        bg_row.addWidget(self.maker_transparent)
        bg_row.addWidget(self.maker_bg_color)
        mk_grid.addWidget(make_label("Background", "muted"), 2, 2)
        mk_grid.addLayout(bg_row, 3, 2)
        mk_lay.addLayout(mk_grid)

        row_ds, self.dont_stack = make_switch_row(
            "Don't stack frames (Dispose previous frame)",
            "Clears each frame before drawing the next — essential for transparent stickers.",
        )
        mk_lay.addWidget(row_ds)

        act_row = QHBoxLayout()
        act_row.setSpacing(8)
        act_row.addWidget(make_button("Export Frames Folder…", lambda: self._emit_export_frames(False)))
        act_row.addWidget(make_button("Export ZIP Archive…", lambda: self._emit_export_frames(True)))
        act_row.addStretch()
        act_row.addWidget(make_button("Build Animation from Frames", self._emit_build_animation, "primary"))
        mk_lay.addLayout(act_row)
        p0_lay.addWidget(mk_card)
        self.stack.addWidget(p0)

        # ---------------- Page 1: Sprite Sheet Studio ----------------
        p1_scroll, _c1, p1_lay = make_scroll_tab(compact)

        sp_mk_card, sp_mk_lay = make_subcard("Make Sprite Sheet from Loaded Frames")
        sp_grid = QGridLayout()
        sp_grid.setHorizontalSpacing(10)
        sp_grid.setVerticalSpacing(6)

        sp_grid.addWidget(make_label("Columns", "muted"), 0, 0)
        self.sprite_columns = QSpinBox()
        self.sprite_columns.setRange(1, 50)
        self.sprite_columns.valueChanged.connect(self._emit_changed)
        sp_grid.addWidget(self.sprite_columns, 1, 0)

        sp_grid.addWidget(make_label("Padding (px)", "muted"), 0, 1)
        self.sprite_padding = QSpinBox()
        self.sprite_padding.setRange(0, 64)
        self.sprite_padding.setSuffix(" px")
        self.sprite_padding.valueChanged.connect(self._emit_changed)
        sp_grid.addWidget(self.sprite_padding, 1, 1)

        sp_grid.addWidget(make_label("Background", "muted"), 0, 2)
        sp_bg_row = QHBoxLayout()
        self.sprite_transparent = Switch(checked=True)
        self.sprite_transparent.toggled.connect(self._emit_changed)
        self.sprite_bg_color = ColorSwatchButton("#000000")
        self.sprite_bg_color.color_changed.connect(self._emit_changed)
        sp_bg_row.addWidget(make_label("Transp.", "muted"))
        sp_bg_row.addWidget(self.sprite_transparent)
        sp_bg_row.addWidget(self.sprite_bg_color)
        sp_grid.addLayout(sp_bg_row, 1, 2)
        sp_mk_lay.addLayout(sp_grid)

        row_json, self.sprite_export_json = make_switch_row(
            "Also export .json frame coordinates map",
            "Generates a game-engine friendly JSON file alongside the sprite sheet PNG.",
        )
        self.sprite_export_json.toggled.connect(self._emit_changed)
        sp_mk_lay.addWidget(row_json)

        sp_btn_row = QHBoxLayout()
        sp_btn_row.addStretch()
        sp_btn_row.addWidget(make_button("Build Sprite Sheet PNG…", self._emit_make_sprite, "primary"))
        sp_mk_lay.addLayout(sp_btn_row)
        p1_lay.addWidget(sp_mk_card)

        sp_cut_card, sp_cut_lay = make_subcard("Cut Sprite Sheet into Frame Studio")
        cut_path_row = QHBoxLayout()
        cut_path_row.setSpacing(8)
        self.cut_path = QLineEdit()
        self.cut_path.setPlaceholderText("Select a sprite sheet PNG/JPG/WebP to slice…")
        cut_path_row.addWidget(self.cut_path, 1)
        cut_path_row.addWidget(make_button("Browse…", self._pick_sprite_sheet))
        sp_cut_lay.addLayout(cut_path_row)

        cut_grid = QGridLayout()
        cut_grid.setHorizontalSpacing(10)
        cut_grid.setVerticalSpacing(6)

        cut_grid.addWidget(make_label("Slice mode", "muted"), 0, 0)
        self.cut_mode = configure_combo(QComboBox())
        self.cut_mode.addItem("Grid (Columns × Rows)", "grid")
        self.cut_mode.addItem("Tile Size (Width × Height)", "tile")
        self.cut_mode.currentIndexChanged.connect(self._on_cut_mode_changed)
        cut_grid.addWidget(self.cut_mode, 1, 0)

        self.cut_cols = self._int_spin(1, 100, 4)
        self.cut_rows = self._int_spin(1, 100, 4)
        self.cut_tile_w = self._int_spin(4, 2048, 64, " px")
        self.cut_tile_h = self._int_spin(4, 2048, 64, " px")
        self.cut_margin = self._int_spin(0, 512, 0, " px")
        self.cut_spacing = self._int_spin(0, 256, 0, " px")
        self.cut_max_frames = self._int_spin(0, 5000, 0)
        self.cut_max_frames.setSpecialValueText("All")
        self.cut_delay_ms = self._int_spin(10, 10000, 100, " ms")

        for col_i, (lbl, w) in enumerate((
            ("Cols", self.cut_cols),
            ("Rows", self.cut_rows),
            ("Tile W", self.cut_tile_w),
            ("Tile H", self.cut_tile_h),
        ), start=1):
            cut_grid.addWidget(make_label(lbl, "muted"), 0, col_i)
            cut_grid.addWidget(w, 1, col_i)

        for col_i, (lbl, w) in enumerate((
            ("Outer Margin", self.cut_margin),
            ("Spacing", self.cut_spacing),
            ("Max Tiles", self.cut_max_frames),
            ("Frame Delay", self.cut_delay_ms),
        )):
            cut_grid.addWidget(make_label(lbl, "muted"), 2, col_i)
            cut_grid.addWidget(w, 3, col_i)
        sp_cut_lay.addLayout(cut_grid)

        cut_btn_row = QHBoxLayout()
        cut_btn_row.addStretch()
        cut_btn_row.addWidget(make_button("Slice into Frame Studio", self._emit_cut_sprite, "primary"))
        sp_cut_lay.addLayout(cut_btn_row)
        p1_lay.addWidget(sp_cut_card)
        p1_lay.addStretch()
        self.stack.addWidget(p1_scroll)

        # ---------------- Page 2: Combine / Stack Queue Items ----------------
        p2_scroll, _c2, p2_lay = make_scroll_tab(compact)
        comb_card, comb_lay = make_subcard("Combine / Stack Multiple Queue Videos & GIFs")
        comb_lay.addWidget(
            make_label(
                "Combines all files currently in the Queue on the left sequentially or side-by-side.",
                "muted",
                word_wrap=True,
            )
        )
        cb_grid = QGridLayout()
        cb_grid.setHorizontalSpacing(12)
        cb_grid.setVerticalSpacing(8)

        cb_grid.addWidget(make_label("Layout", "muted"), 0, 0)
        self.combine_layout = configure_combo(QComboBox())
        for lbl, val in (
            ("Sequential Concatenate (One after another)", "concat"),
            ("Side-by-Side (Horizontal Stack)", "hstack"),
            ("Top-and-Bottom (Vertical Stack)", "vstack"),
            ("2×2 Grid Collage", "grid2x2"),
        ):
            self.combine_layout.addItem(lbl, val)
        cb_grid.addWidget(self.combine_layout, 1, 0)

        cb_grid.addWidget(make_label("Output format", "muted"), 0, 1)
        self.combine_format = configure_combo(QComboBox())
        for lbl, val in (("GIF", "gif"), ("Animated WebP", "webp"), ("APNG", "apng"), ("MP4", "mp4")):
            self.combine_format.addItem(lbl, val)
        cb_grid.addWidget(self.combine_format, 1, 1)

        cb_grid.addWidget(make_label("Target width (per tile/frame)", "muted"), 2, 0)
        self.combine_width = self._int_spin(64, 1920, 640, " px")
        cb_grid.addWidget(self.combine_width, 3, 0)

        cb_grid.addWidget(make_label("Target FPS", "muted"), 2, 1)
        self.combine_fps = QDoubleSpinBox()
        self.combine_fps.setRange(1.0, 60.0)
        self.combine_fps.setValue(15.0)
        self.combine_fps.setSuffix(" fps")
        cb_grid.addWidget(self.combine_fps, 3, 1)
        comb_lay.addLayout(cb_grid)

        cb_btn_row = QHBoxLayout()
        cb_btn_row.addStretch()
        cb_btn_row.addWidget(make_button("Combine Queue Files…", self._emit_combine, "primary"))
        comb_lay.addLayout(cb_btn_row)
        p2_lay.addWidget(comb_card)
        p2_lay.addStretch()
        self.stack.addWidget(p2_scroll)

        self._set_mode(0)
        self._on_cut_mode_changed()

    @staticmethod
    def _int_spin(mn: int, mx: int, val: int, suffix: str = "") -> QSpinBox:
        sp = QSpinBox()
        sp.setRange(mn, mx)
        sp.setValue(val)
        if suffix:
            sp.setSuffix(suffix)
        return sp

    def cleanup(self) -> None:
        shutil.rmtree(self._work_dir, ignore_errors=True)

    def _emit_changed(self, *_args) -> None:
        if not self._loading:
            self.changed.emit()

    def _set_mode(self, idx: int) -> None:
        self.stack.setCurrentIndex(idx)
        for i, btn in enumerate(self._mode_btns):
            btn.setProperty("active", "true" if i == idx else "false")
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def _on_cut_mode_changed(self) -> None:
        is_grid = (self.cut_mode.currentData() or "grid") == "grid"
        self.cut_cols.setEnabled(is_grid)
        self.cut_rows.setEnabled(is_grid)
        self.cut_tile_w.setEnabled(not is_grid)
        self.cut_tile_h.setEnabled(not is_grid)

    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dropEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            paths = [Path(u.toLocalFile()) for u in event.mimeData().urls() if u.isLocalFile()]
            img_paths = [
                p for p in paths
                if p.is_file() and p.suffix.lower() in (STATIC_IMAGE_EXTENSIONS | ARCHIVE_EXTENSIONS | {".gif", ".webp", ".apng"})
            ]
            if img_paths:
                self.import_paths(img_paths)
                event.acceptProposedAction()
                return
        super().dropEvent(event)

    def _browse_images(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "Add Images, GIFs, or ZIP Archive",
            "",
            "Images & ZIP (*.png *.jpg *.jpeg *.webp *.gif *.bmp *.tiff *.zip);;All Files (*)",
        )
        if paths:
            self.import_paths([Path(p) for p in paths])

    def import_paths(self, paths: list[Path]) -> None:
        loaded = load_images_or_zip_as_frames(
            paths, self._work_dir, default_delay_ms=self.delay_spin.value(), start_uid=self._next_uid
        )
        if loaded:
            self._next_uid = max(f.uid for f in loaded) + 1
            self.append_frames(loaded)

    def set_frames(self, frames: list[FrameItem]) -> None:
        self.clear_frames()
        self.append_frames(frames)

    def append_frames(self, frames: list[FrameItem]) -> None:
        for f in frames:
            if f.uid in self._frames:
                self._next_uid += 1
                f.uid = self._next_uid
            self._next_uid = max(self._next_uid, f.uid + 1)
            self._frames[f.uid] = f
            it = QListWidgetItem()
            it.setData(Qt.ItemDataRole.UserRole, f.uid)
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(Qt.CheckState.Checked if f.enabled else Qt.CheckState.Unchecked)
            if f.thumb_bytes:
                pix = QPixmap()
                if pix.loadFromData(f.thumb_bytes):
                    it.setIcon(QIcon(pix))
            self.frame_list.addItem(it)
            self._refresh_item_label(it)
        self._update_frame_badge()

    def _refresh_item_label(self, it: QListWidgetItem) -> None:
        uid = int(it.data(Qt.ItemDataRole.UserRole))
        f = self._frames.get(uid)
        if not f:
            return
        row = self.frame_list.row(it) + 1
        it.setText(f"#{row:03d}  ·  {f.delay_ms} ms  ·  {f.width}×{f.height}  ·  {f.source_name}")

    def _refresh_all_labels(self) -> None:
        for i in range(self.frame_list.count()):
            it = self.frame_list.item(i)
            if it:
                self._refresh_item_label(it)
        self._update_frame_badge()

    def _update_frame_badge(self) -> None:
        n = self.frame_list.count()
        set_badge(self.frame_count_badge, f"{n} frame{'s' if n != 1 else ''}", "badgeOk" if n > 0 else "badge")

    def ordered_frames(self) -> list[FrameItem]:
        out: list[FrameItem] = []
        for i in range(self.frame_list.count()):
            it = self.frame_list.item(i)
            if not it:
                continue
            uid = int(it.data(Qt.ItemDataRole.UserRole))
            f = self._frames.get(uid)
            if f:
                f.enabled = it.checkState() == Qt.CheckState.Checked
                out.append(f)
        return out

    def _on_item_check_changed(self, it: QListWidgetItem) -> None:
        uid = int(it.data(Qt.ItemDataRole.UserRole))
        f = self._frames.get(uid)
        if f:
            f.enabled = it.checkState() == Qt.CheckState.Checked

    def _on_frame_selected(self, row: int) -> None:
        if row < 0:
            return
        it = self.frame_list.item(row)
        if it:
            f = self._frames.get(int(it.data(Qt.ItemDataRole.UserRole)))
            if f:
                self.delay_spin.blockSignals(True)
                self.delay_spin.setValue(f.delay_ms)
                self.delay_spin.blockSignals(False)

    def _move_selected(self, delta: int) -> None:
        row = self.frame_list.currentRow()
        if row < 0:
            return
        nxt = row + delta
        if not (0 <= nxt < self.frame_list.count()):
            return
        it = self.frame_list.takeItem(row)
        self.frame_list.insertItem(nxt, it)
        self.frame_list.setCurrentRow(nxt)
        self._refresh_all_labels()

    def _reverse_order(self) -> None:
        items = [self.frame_list.takeItem(0) for _ in range(self.frame_list.count())]
        for it in reversed(items):
            self.frame_list.addItem(it)
        self._refresh_all_labels()

    def _duplicate_selected(self) -> None:
        row = self.frame_list.currentRow()
        if row < 0:
            return
        it = self.frame_list.item(row)
        if not it:
            return
        orig = self._frames.get(int(it.data(Qt.ItemDataRole.UserRole)))
        if not orig:
            return
        self._next_uid += 1
        dup = FrameItem(
            uid=self._next_uid,
            path=orig.path,
            source_name=f"{orig.source_name} (copy)",
            width=orig.width,
            height=orig.height,
            delay_ms=orig.delay_ms,
            enabled=orig.enabled,
            thumb_bytes=orig.thumb_bytes,
        )
        self._frames[dup.uid] = dup
        new_it = QListWidgetItem()
        new_it.setData(Qt.ItemDataRole.UserRole, dup.uid)
        new_it.setFlags(new_it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
        new_it.setCheckState(Qt.CheckState.Checked if dup.enabled else Qt.CheckState.Unchecked)
        if dup.thumb_bytes:
            pix = QPixmap()
            if pix.loadFromData(dup.thumb_bytes):
                new_it.setIcon(QIcon(pix))
        self.frame_list.insertItem(row + 1, new_it)
        self.frame_list.setCurrentRow(row + 1)
        self._refresh_all_labels()

    def _delete_selected(self) -> None:
        row = self.frame_list.currentRow()
        if row < 0:
            return
        it = self.frame_list.takeItem(row)
        if it:
            self._frames.pop(int(it.data(Qt.ItemDataRole.UserRole)), None)
        self._refresh_all_labels()

    def clear_frames(self) -> None:
        self.frame_list.clear()
        self._frames.clear()
        self._update_frame_badge()

    def _apply_delay_selected(self) -> None:
        row = self.frame_list.currentRow()
        if row < 0:
            return
        it = self.frame_list.item(row)
        if not it:
            return
        f = self._frames.get(int(it.data(Qt.ItemDataRole.UserRole)))
        if f:
            f.delay_ms = self.delay_spin.value()
            self._refresh_item_label(it)

    def _apply_delay_all(self) -> None:
        val = self.delay_spin.value()
        for f in self._frames.values():
            f.delay_ms = val
        self._refresh_all_labels()

    def _emit_extract_selected(self) -> None:
        self.extract_selected_requested.emit(self.extract_fps.value())

    def _emit_build_animation(self) -> None:
        frames = self.ordered_frames()
        if not frames:
            return
        self.build_animation_requested.emit({
            "frames": frames,
            "output_format": self.maker_format.currentData() or "gif",
            "canvas_mode": self.canvas_mode.currentData() or "largest",
            "bg_color": self.maker_bg_color.color(),
            "transparent": self.maker_transparent.isChecked(),
            "loop_count": self.maker_loops.value(),
            "dont_stack": self.dont_stack.isChecked(),
            "crossfade_frames": self.crossfade_spin.value(),
            "drop_nth": int(self.maker_drop_nth.currentData() or 0),
            "playback_mode": self.maker_playback.currentData() or "normal",
        })

    def _emit_export_frames(self, as_zip: bool) -> None:
        frames = self.ordered_frames()
        if not frames:
            return
        self.export_frames_requested.emit({"frames": frames, "as_zip": as_zip})

    def _emit_make_sprite(self) -> None:
        self.make_sprite_requested.emit({
            "frames": self.ordered_frames(),
            "cols": self.sprite_columns.value(),
            "padding": self.sprite_padding.value(),
            "bg_color": self.sprite_bg_color.color(),
            "transparent": self.sprite_transparent.isChecked(),
            "export_json": self.sprite_export_json.isChecked(),
        })

    def _pick_sprite_sheet(self) -> None:
        p, _ = QFileDialog.getOpenFileName(
            self, "Select Sprite Sheet Image", "", "Images (*.png *.jpg *.jpeg *.webp *.bmp);;All Files (*)"
        )
        if p:
            self.cut_path.setText(p)

    def _emit_cut_sprite(self) -> None:
        p = self.cut_path.text().strip()
        if not p:
            return
        self.cut_sprite_requested.emit({
            "image_path": Path(p),
            "out_dir": self._work_dir / f"cut_{self._next_uid}",
            "mode": self.cut_mode.currentData() or "grid",
            "cols": self.cut_cols.value(),
            "rows": self.cut_rows.value(),
            "tile_w": self.cut_tile_w.value(),
            "tile_h": self.cut_tile_h.value(),
            "margin": self.cut_margin.value(),
            "spacing": self.cut_spacing.value(),
            "max_frames": self.cut_max_frames.value(),
            "delay_ms": self.cut_delay_ms.value(),
        })

    def _emit_combine(self) -> None:
        self.combine_queue_requested.emit({
            "layout": self.combine_layout.currentData() or "concat",
            "output_format": self.combine_format.currentData() or "gif",
            "target_width": self.combine_width.value(),
            "target_fps": self.combine_fps.value(),
        })

    def load_options(self, opts: GifOptions) -> None:
        self._loading = True
        try:
            self.sprite_columns.setValue(int(opts.sprite_columns))
            self.sprite_padding.setValue(int(opts.sprite_padding))
            self.sprite_transparent.setChecked(opts.sprite_transparent)
            self.sprite_bg_color.set_color(opts.sprite_bg_color)
            self.sprite_export_json.setChecked(opts.sprite_export_json)
        finally:
            self._loading = False

    def save_options(self, opts: GifOptions) -> None:
        opts.sprite_columns = self.sprite_columns.value()
        opts.sprite_padding = self.sprite_padding.value()
        opts.sprite_transparent = self.sprite_transparent.isChecked()
        opts.sprite_bg_color = self.sprite_bg_color.color()
        opts.sprite_export_json = self.sprite_export_json.isChecked()
