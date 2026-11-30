"""RAM-backed animated preview widget (never locks files on disk) and full inspection dialog."""
from __future__ import annotations

import io
import os
from pathlib import Path
import subprocess

from PIL import Image
from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QMimeData, QRectF, QSize, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QMovie, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from models import ConversionResult, MediaInfo, format_bytes
from theme import Switch, configure_combo, make_badge, make_button, make_label, make_subcard, set_badge


class AnimatedPreviewWidget(QWidget):
    """Self-painted animated GIF/WebP/image preview loaded strictly in RAM via QBuffer."""

    frame_changed = Signal(int, int)

    def __init__(self, width: int = 0, height: int = 0, *, radius: float = 10.0, parent=None):
        super().__init__(parent)
        if width > 0 and height > 0:
            self.setFixedSize(width, height)
        else:
            self.setMinimumSize(180, 140)
            self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._radius = radius
        self._qbytes: QByteArray | None = None
        self._buffer: QBuffer | None = None
        self._movie: QMovie | None = None
        self._static_pix: QPixmap | None = None
        self._placeholder = "Drop video or\nselect item"
        self._checkerboard = False
        self._paused = False
        self._natural_size = QSize(0, 0)
        self._zoom = 0.0  # 0.0 = auto fit

    def set_placeholder(self, text: str) -> None:
        self.clear(keep_placeholder=False)
        self._placeholder = text
        self.update()

    def set_checkerboard(self, enabled: bool) -> None:
        self._checkerboard = bool(enabled)
        self.update()

    def set_zoom(self, factor: float) -> None:
        self._zoom = max(0.0, float(factor))
        if self._zoom > 0 and not self._natural_size.isEmpty():
            self.setFixedSize(
                max(64, int(round(self._natural_size.width() * self._zoom))),
                max(64, int(round(self._natural_size.height() * self._zoom))),
            )
        else:
            self.setMinimumSize(180, 140)
            self.setMaximumSize(16777215, 16777215)
        self.update()

    def clear(self, keep_placeholder: bool = True) -> None:
        if self._movie is not None:
            self._movie.stop()
            try:
                self._movie.frameChanged.disconnect()
            except (RuntimeError, TypeError):
                pass
            self._movie.deleteLater()
            self._movie = None
        if self._buffer is not None:
            self._buffer.close()
            self._buffer.deleteLater()
            self._buffer = None
        self._qbytes = None
        self._static_pix = None
        self._natural_size = QSize(0, 0)
        self._paused = False
        if keep_placeholder:
            self.update()

    def load_file(self, path: Path) -> bool:
        if not path.is_file():
            return False
        try:
            raw = path.read_bytes()
        except OSError:
            return False
        return self.load_bytes(raw, ext=path.suffix.lower())

    def load_bytes(self, raw: bytes, ext: str = "") -> bool:
        self.clear(keep_placeholder=False)
        if not raw:
            self.update()
            return False

        # Try QMovie from RAM buffer first for animated GIF / WebP
        if ext in (".gif", ".webp", ""):
            qbytes = QByteArray(raw)
            buf = QBuffer()
            buf.setData(qbytes)
            buf.open(QIODevice.OpenModeFlag.ReadOnly)
            fmt = b"gif" if ext == ".gif" else (b"webp" if ext == ".webp" else b"")
            movie = QMovie(buf, fmt)
            movie.setCacheMode(QMovie.CacheMode.CacheAll)
            if movie.isValid() and movie.frameCount() != 1:
                self._qbytes = qbytes
                self._buffer = buf
                self._movie = movie
                movie.frameChanged.connect(self._on_movie_frame)
                movie.start()
                pix = movie.currentPixmap()
                if not pix.isNull():
                    self._natural_size = pix.size()
                self.update()
                return True
            buf.close()
            buf.deleteLater()
            movie.deleteLater()

        pix = QPixmap()
        if not pix.loadFromData(raw):
            try:
                with Image.open(io.BytesIO(raw)) as im:
                    out = io.BytesIO()
                    im.convert("RGBA").save(out, format="PNG")
                    if not pix.loadFromData(out.getvalue()):
                        return False
            except Exception:
                return False
        self._static_pix = pix
        self._natural_size = pix.size()
        self.frame_changed.emit(0, 1)
        self.update()
        return True

    def _on_movie_frame(self, idx: int) -> None:
        if self._movie is not None:
            if self._natural_size.isEmpty():
                pix = self._movie.currentPixmap()
                if not pix.isNull():
                    self._natural_size = pix.size()
            self.frame_changed.emit(idx, max(1, self._movie.frameCount()))
        self.update()

    def is_animated(self) -> bool:
        return self._movie is not None and self._movie.frameCount() != 1

    def is_paused(self) -> bool:
        return self._paused

    def set_paused(self, paused: bool) -> None:
        self._paused = bool(paused)
        if self._movie is not None:
            self._movie.setPaused(self._paused)

    def toggle_pause(self) -> bool:
        self.set_paused(not self._paused)
        return self._paused

    def step_frame(self, delta: int) -> None:
        if self._movie is None:
            return
        total = max(1, self._movie.frameCount())
        self.set_paused(True)
        cur = self._movie.currentFrameNumber()
        nxt = (cur + delta) % total
        self._movie.jumpToFrame(nxt)
        self.frame_changed.emit(nxt, total)
        self.update()

    def frame_info(self) -> tuple[int, int]:
        if self._movie is not None:
            return max(0, self._movie.currentFrameNumber()), max(1, self._movie.frameCount())
        return (0, 1) if self._static_pix is not None else (0, 0)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        clip = QPainterPath()
        clip.addRoundedRect(rect, self._radius, self._radius)

        painter.save()
        painter.setClipPath(clip)
        if self._checkerboard:
            tile = 12
            c1 = QColor("#1c2030")
            c2 = QColor("#292e45")
            cols = int(rect.width() // tile) + 2
            rows = int(rect.height() // tile) + 2
            for r in range(rows):
                for c in range(cols):
                    painter.fillRect(
                        QRectF(c * tile, r * tile, tile, tile),
                        c1 if (r + c) % 2 == 0 else c2,
                    )
        else:
            painter.fillRect(rect, QColor("#141622"))

        pix = self._movie.currentPixmap() if self._movie is not None else self._static_pix
        if pix is not None and not pix.isNull():
            iw, ih = pix.width(), pix.height()
            tw, th = rect.width(), rect.height()
            if iw > 0 and ih > 0:
                scale = min(tw / iw, th / ih)
                dw, dh = iw * scale, ih * scale
                dx = rect.left() + (tw - dw) / 2.0
                dy = rect.top() + (th - dh) / 2.0
                painter.drawPixmap(QRectF(dx, dy, dw, dh), pix, QRectF(0, 0, iw, ih))
        else:
            font = painter.font()
            font.setPointSizeF(9.5)
            painter.setFont(font)
            painter.setPen(QColor("#858aa0"))
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, self._placeholder)
        painter.restore()

        painter.setPen(QPen(QColor("#2d3044"), 1.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(rect, self._radius, self._radius)


def copy_file_to_clipboard(path: Path) -> bool:
    if not path.exists():
        return False
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(path))])
    QApplication.clipboard().setMimeData(mime)
    return True


class PreviewDialog(QDialog):
    """Full-size interactive output inspector with frame stepping, checkerboard, zoom, and actions."""

    send_to_frames_requested = Signal(str)

    def __init__(
        self,
        file_path: Path,
        result: ConversionResult | None = None,
        info: MediaInfo | None = None,
        parent=None,
    ):
        super().__init__(parent)
        self.file_path = file_path
        self.setWindowTitle(f"Preview — {file_path.name}")
        self.resize(840, 650)

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(10)

        # Header
        hdr = QHBoxLayout()
        hdr.addWidget(make_label(file_path.name, "section"), 1)
        self.frame_badge = make_badge("Frame 1/1", "badge")
        hdr.addWidget(self.frame_badge)
        if result and result.success and result.output_bytes > 0:
            hdr.addWidget(make_badge(result.savings_summary() or format_bytes(result.output_bytes), "badgeOk"))
        root.addLayout(hdr)

        # Preview Viewport inside scroll area
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.preview = AnimatedPreviewWidget(radius=12.0)
        self.preview.frame_changed.connect(self._on_frame_changed)
        self.scroll.setWidget(self.preview)
        root.addWidget(self.scroll, 1)

        # Playback & View controls
        ctrl_card, ctrl_lay = make_subcard()
        ctrl_row = QHBoxLayout()
        ctrl_row.setSpacing(8)
        self.play_btn = make_button("Pause", self._toggle_play, "primary")
        self.prev_btn = make_button("< Prev", lambda: self._step(-1))
        self.next_btn = make_button("Next >", lambda: self._step(1))
        ctrl_row.addWidget(self.play_btn)
        ctrl_row.addWidget(self.prev_btn)
        ctrl_row.addWidget(self.next_btn)

        ctrl_row.addSpacing(12)
        ctrl_row.addWidget(make_label("Checkerboard", "muted"))
        self.checker_sw = Switch(checked=False, tooltip="Show transparency checkerboard background")
        self.checker_sw.toggled.connect(self.preview.set_checkerboard)
        ctrl_row.addWidget(self.checker_sw)

        ctrl_row.addStretch()
        ctrl_row.addWidget(make_label("Zoom:", "muted"))
        self.zoom_combo = configure_combo(QComboBox())
        self.zoom_combo.addItem("Fit Window", 0.0)
        self.zoom_combo.addItem("100% (1:1)", 1.0)
        self.zoom_combo.addItem("200% (2:1)", 2.0)
        self.zoom_combo.currentIndexChanged.connect(self._on_zoom_changed)
        ctrl_row.addWidget(self.zoom_combo)
        ctrl_lay.addLayout(ctrl_row)

        # Stats summary
        stats_parts = []
        if result and result.output_width > 0:
            stats_parts.append(f"Dimensions: {result.output_width}×{result.output_height}")
        elif info and info.width > 0:
            stats_parts.append(f"Dimensions: {info.resolution_str()}")
        if result and result.output_frames > 0:
            stats_parts.append(f"Frames: {result.output_frames}")
        if result and result.elapsed_sec > 0:
            stats_parts.append(f"Time: {result.elapsed_sec:.2f}s")
        if file_path.is_file():
            stats_parts.append(f"Size: {format_bytes(file_path.stat().st_size)}")
        ctrl_lay.addWidget(make_label("  ·  ".join(stats_parts) if stats_parts else str(file_path), "muted"))
        root.addWidget(ctrl_card)

        # Bottom actions
        act_row = QHBoxLayout()
        act_row.setSpacing(8)
        act_row.addWidget(make_button("Open File", self._open_file))
        act_row.addWidget(make_button("Show in Explorer", self._show_explorer))
        act_row.addWidget(make_button("Copy File to Clipboard", self._copy_file))
        act_row.addWidget(make_button("Edit in Frame Studio", self._send_to_frames))
        act_row.addStretch()
        act_row.addWidget(make_button("Close", self.accept, "primary"))
        root.addLayout(act_row)

        self.preview.load_file(file_path)
        anim = self.preview.is_animated()
        self.play_btn.setEnabled(anim)
        self.prev_btn.setEnabled(anim)
        self.next_btn.setEnabled(anim)
        cur, tot = self.preview.frame_info()
        self._on_frame_changed(cur, tot)

    def _on_frame_changed(self, cur: int, total: int) -> None:
        if total <= 0:
            set_badge(self.frame_badge, "Static", "badge")
        else:
            set_badge(self.frame_badge, f"Frame {cur + 1}/{total}", "badge")

    def _toggle_play(self) -> None:
        paused = self.preview.toggle_pause()
        self.play_btn.setText("Play" if paused else "Pause")

    def _step(self, delta: int) -> None:
        self.preview.step_frame(delta)
        self.play_btn.setText("Play")

    def _on_zoom_changed(self) -> None:
        z = float(self.zoom_combo.currentData() or 0.0)
        self.scroll.setWidgetResizable(z == 0.0)
        self.preview.set_zoom(z)

    def _open_file(self) -> None:
        if self.file_path.exists():
            if os.name == "nt":
                os.startfile(str(self.file_path))
            else:
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.file_path)))

    def _show_explorer(self) -> None:
        if os.name == "nt" and self.file_path.exists():
            subprocess.Popen(["explorer", f"/select,{self.file_path}"])
        elif self.file_path.parent.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.file_path.parent)))

    def _copy_file(self) -> None:
        copy_file_to_clipboard(self.file_path)

    def _send_to_frames(self) -> None:
        self.send_to_frames_requested.emit(str(self.file_path))
        self.accept()
