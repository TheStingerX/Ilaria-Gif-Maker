"""Core media, frame, and conversion result dataclasses for Ilaria Gif Maker."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

VIDEO_EXTENSIONS: frozenset[str] = frozenset({
    ".mp4", ".mkv", ".webm", ".mov", ".avi", ".flv", ".wmv", ".m4v",
    ".ts", ".m2ts", ".mpg", ".mpeg", ".3gp", ".ogv", ".vob", ".mts",
})

ANIMATED_IMAGE_EXTENSIONS: frozenset[str] = frozenset({
    ".gif", ".webp", ".apng",
})

STATIC_IMAGE_EXTENSIONS: frozenset[str] = frozenset({
    ".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".avif", ".jfif",
})

ARCHIVE_EXTENSIONS: frozenset[str] = frozenset({".zip"})

ALL_MEDIA_EXTENSIONS: frozenset[str] = (
    VIDEO_EXTENSIONS | ANIMATED_IMAGE_EXTENSIONS | STATIC_IMAGE_EXTENSIONS
)


def classify_media_path(path: str | Path) -> str:
    ext = Path(path).suffix.lower()
    if ext in VIDEO_EXTENSIONS:
        return "video"
    if ext == ".gif":
        return "gif"
    if ext in ANIMATED_IMAGE_EXTENSIONS:
        return "animated_image"
    if ext in STATIC_IMAGE_EXTENSIONS:
        return "image"
    return "video"


def is_supported_media_file(path: str | Path) -> bool:
    return Path(path).suffix.lower() in ALL_MEDIA_EXTENSIONS


def format_bytes(num: int | float) -> str:
    val = float(max(0, num))
    for unit in ("B", "KB", "MB", "GB"):
        if val < 1024.0 or unit == "GB":
            if unit == "B":
                return f"{int(val)} B"
            if unit == "KB":
                return f"{val:.1f} KB"
            return f"{val:.2f} MB" if unit == "MB" else f"{val:.2f} GB"
        val /= 1024.0
    return "0 B"


def format_duration(seconds: float) -> str:
    sec = max(0.0, float(seconds or 0.0))
    if sec <= 0.0:
        return "0:00.0"
    total_int = int(sec)
    frac = sec - total_int
    h, rem = divmod(total_int, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h:d}:{m:02d}:{s:02d}.{int(frac * 10)}"
    return f"{m:d}:{s:02d}.{int(frac * 10)}"


@dataclass
class MediaInfo:
    path: str
    filename: str
    media_type: str = "video"  # video, gif, animated_image, image
    width: int = 0
    height: int = 0
    duration_sec: float = 0.0
    fps: float = 0.0
    frame_count: int = 0
    codec: str = ""
    pix_fmt: str = ""
    has_alpha: bool = False
    has_audio: bool = False
    file_size_bytes: int = 0
    bitrate_kbps: int = 0
    thumb_bytes: bytes = b""

    def resolution_str(self) -> str:
        if self.width > 0 and self.height > 0:
            return f"{self.width}×{self.height}"
        return "—"

    def size_str(self) -> str:
        return format_bytes(self.file_size_bytes)

    def duration_str(self) -> str:
        if self.media_type == "image" and self.duration_sec <= 0.0:
            return "Static"
        return format_duration(self.duration_sec) if self.duration_sec > 0 else "—"

    def fps_str(self) -> str:
        if self.fps > 0:
            return f"{self.fps:.2f}".rstrip("0").rstrip(".") + " fps"
        return "—"

    def format_tag(self) -> str:
        ext = Path(self.path).suffix.lstrip(".").upper()
        if ext:
            return ext
        return self.media_type.upper()


@dataclass
class FrameItem:
    uid: int
    path: str
    source_name: str
    width: int = 0
    height: int = 0
    delay_ms: int = 100
    enabled: bool = True
    thumb_bytes: bytes = b""


@dataclass
class ConversionResult:
    source_path: str
    output_path: str
    success: bool
    error: str = ""
    input_bytes: int = 0
    output_bytes: int = 0
    elapsed_sec: float = 0.0
    output_width: int = 0
    output_height: int = 0
    output_frames: int = 0
    output_format: str = "gif"
    attempts: int = 1

    def savings_summary(self) -> str:
        if not self.success or self.output_bytes <= 0:
            return ""
        if self.input_bytes <= 0:
            return format_bytes(self.output_bytes)
        pct = ((self.output_bytes - self.input_bytes) / self.input_bytes) * 100.0
        sign = "+" if pct > 0 else ""
        return f"{format_bytes(self.input_bytes)} → {format_bytes(self.output_bytes)} ({sign}{pct:.0f}%)"
