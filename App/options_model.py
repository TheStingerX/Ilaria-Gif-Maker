"""Configuration dataclass, UI choice tables, and built-in/user presets for Ilaria Gif Maker."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field, fields
import json
from pathlib import Path
from typing import Any

from PySide6.QtCore import QStandardPaths


def default_output_dir() -> str:
    loc = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation)
    if loc:
        return str(Path(loc))
    return str(Path.home() / "Downloads")


OUTPUT_FORMAT_CHOICES: tuple[tuple[str, str], ...] = (
    ("GIF (Animated)", "gif"),
    ("Animated WebP", "webp"),
    ("APNG (Animated PNG)", "apng"),
    ("Animated AVIF", "avif"),
    ("MP4 (H.264 / H.265 Video)", "mp4"),
    ("WebM (VP9 Video)", "webm"),
    ("Sprite Sheet (PNG + JSON)", "spritesheet"),
    ("Image Sequence (PNG Frames)", "frames_png"),
    ("Image Sequence (JPG Frames)", "frames_jpg"),
    ("Image Sequence (WebP Frames)", "frames_webp"),
)

RESIZE_MODE_CHOICES: tuple[tuple[str, str], ...] = (
    ("Keep Original Size", "original"),
    ("Fit Width (Keep Aspect)", "fit_width"),
    ("Fit Height (Keep Aspect)", "fit_height"),
    ("Fit Inside Box (W × H)", "fit_box"),
    ("Fill & Crop (Exact W × H)", "cover"),
    ("Pad to Exact Box (W × H)", "pad"),
    ("Stretch Exact (W × H)", "stretch"),
    ("Scale by Percentage (%)", "percent"),
)

SCALE_ALGO_CHOICES: tuple[tuple[str, str], ...] = (
    ("Lanczos (Sharpest — Recommended)", "lanczos"),
    ("Bicubic (Smooth)", "bicubic"),
    ("Bilinear (Fast)", "bilinear"),
    ("Spline (Natural)", "spline"),
    ("Nearest Neighbor (Pixel Art)", "neighbor"),
    ("Area (Best for Downscaling)", "area"),
)

PLAYBACK_MODE_CHOICES: tuple[tuple[str, str], ...] = (
    ("Normal (Forward)", "normal"),
    ("Reverse (Backward)", "reverse"),
    ("Boomerang (Forward + Reverse)", "boomerang"),
    ("Reverse Boomerang (Backward + Forward)", "reverse_boomerang"),
    ("Seamless Crossfade Loop", "seamless_loop"),
)

PALETTE_MODE_CHOICES: tuple[tuple[str, str], ...] = (
    ("2-Pass Global Palette (Full Histogram)", "two_pass_full"),
    ("2-Pass Diff Palette (Best for Screencasts/Anime)", "two_pass_diff"),
    ("Per-Frame Palette (Highest Color Fidelity)", "per_frame"),
    ("2-Pass Disk Palette (Low RAM for Long Videos)", "two_pass_disk"),
    ("Single-Pass Fast (No Palettegen)", "single_fast"),
)

DITHER_CHOICES: tuple[tuple[str, str], ...] = (
    ("Sierra2_4a (Default Balanced)", "sierra2_4a"),
    ("Floyd-Steinberg (Smooth Gradients)", "floyd_steinberg"),
    ("Bayer Ordered (Clean Compression)", "bayer"),
    ("Sierra2", "sierra2"),
    ("Sierra3", "sierra3"),
    ("Burkes", "burkes"),
    ("Atkinson (Crisp Retro)", "atkinson"),
    ("Heckbert", "heckbert"),
    ("None (Crisp Flat / Anime / Pixel Art)", "none"),
)

COLOR_FILTER_CHOICES: tuple[tuple[str, str], ...] = (
    ("None", "none"),
    ("Grayscale (Black & White)", "grayscale"),
    ("Sepia (Warm Vintage)", "sepia"),
    ("Vintage Fade", "vintage"),
    ("Warm Sunset", "warm"),
    ("Cool Cyan", "cool"),
    ("High Contrast Punch", "contrast_punch"),
    ("Vibrant Pop", "vibrant"),
    ("Invert / Negative", "invert"),
    ("Thermal Heat", "thermal"),
    ("Vaporwave / Neon", "vaporwave"),
    ("Cyberpunk Teal & Magenta", "cyberpunk"),
    ("CRT Scanlines", "crt"),
    ("Chromatic Aberration (RGB Shift)", "rgb_shift"),
)

POSITION_CHOICES: tuple[tuple[str, str], ...] = (
    ("Top Left", "top_left"),
    ("Top Center", "top_center"),
    ("Top Right", "top_right"),
    ("Middle Left", "middle_left"),
    ("Center", "center"),
    ("Middle Right", "middle_right"),
    ("Bottom Left", "bottom_left"),
    ("Bottom Center", "bottom_center"),
    ("Bottom Right", "bottom_right"),
    ("Custom Coordinates (%)", "custom"),
)

FONT_CHOICES: tuple[tuple[str, str], ...] = (
    ("Impact (Classic Meme)", "Impact"),
    ("Arial Bold", "Arial Bold"),
    ("Segoe UI Bold", "Segoe UI Bold"),
    ("Comic Sans MS Bold", "Comic Sans MS Bold"),
    ("Verdana Bold", "Verdana Bold"),
    ("Trebuchet MS Bold", "Trebuchet MS Bold"),
    ("Georgia", "Georgia"),
    ("Consolas (Monospace)", "Consolas"),
    ("Custom Font File…", "custom"),
)

CENSOR_MODE_CHOICES: tuple[tuple[str, str], ...] = (
    ("Pixelate (Mosaic)", "pixelate"),
    ("Blur", "blur"),
    ("Black Bar", "black_bar"),
    ("Solid Color Box", "solid_color"),
)

MOTION_INTERP_CHOICES: tuple[tuple[str, str], ...] = (
    ("Off (Standard Frame Drop/Dup)", "none"),
    ("Frame Blending (Smooth Motion)", "blend"),
    ("Optical Flow (AI-style 60fps Interpolation)", "mci"),
)

HWACCEL_CHOICES: tuple[tuple[str, str], ...] = (
    ("Automatic", "auto"),
    ("Disabled (CPU Safe)", "none"),
    ("D3D11VA (Windows GPU)", "d3d11va"),
    ("DXVA2 (Windows GPU)", "dxva2"),
    ("CUDA (NVIDIA)", "cuda"),
    ("QSV (Intel)", "qsv"),
)

VIDEO_CODEC_CHOICES: tuple[tuple[str, str], ...] = (
    ("H.264 (libx264 — Universal)", "libx264"),
    ("H.265 / HEVC (libx265 — Smaller)", "libx265"),
)

WEBP_PRESET_CHOICES: tuple[tuple[str, str], ...] = (
    ("Default", "default"),
    ("Picture", "picture"),
    ("Photo", "photo"),
    ("Drawing", "drawing"),
    ("Icon", "icon"),
    ("Text", "text"),
)


@dataclass
class GifOptions:
    # --- Output & Files ---
    output_dir: str = field(default_factory=default_output_dir)
    save_next_to_source: bool = False
    output_format: str = "gif"  # gif, webp, apng, avif, mp4, webm, spritesheet, frames_png, frames_jpg, frames_webp
    output_template: str = "{name}"
    overwrite_mode: str = "rename"  # rename, overwrite, skip
    windows_filenames: bool = True
    restrict_filenames: bool = False
    trim_filenames: int = 180
    open_folder_after: bool = False
    copy_output_to_clipboard: bool = False

    # --- Automation & Drop ---
    auto_convert_on_drop: bool = False
    auto_probe_on_add: bool = True
    max_concurrent_jobs: int = 1
    hwaccel: str = "auto"  # auto, none, d3d11va, dxva2, cuda, qsv
    watch_folder_enabled: bool = False
    watch_folder_path: str = ""

    # --- Trim, Timing & Playback ---
    trim_enabled: bool = False
    start_sec: float = 0.0
    end_sec: float = 0.0
    max_duration_sec: float = 0.0
    skip_start_frames: int = 0
    skip_end_frames: int = 0
    fps_mode: str = "source"  # custom, source
    fps: float = 30.0
    speed_percent: int = 100
    motion_interp: str = "none"  # none, blend, mci
    playback_mode: str = "normal"  # normal, reverse, boomerang, reverse_boomerang, seamless_loop
    seamless_crossfade_sec: float = 0.5
    loop_count: int = 0  # 0 = infinite
    end_pause_ms: int = 0
    drop_nth_frame: int = 0  # 0 = off, 2 = drop every 2nd, etc.
    drop_nth_preserve_timing: bool = True
    target_size_enabled: bool = False
    target_size_mb: float = 8.0

    # --- Crop, Resize & Transform ---
    crop_enabled: bool = False
    crop_x: int = 0
    crop_y: int = 0
    crop_w: int = 0
    crop_h: int = 0
    resize_mode: str = "original"
    resize_width: int = 640
    resize_height: int = 360
    resize_percent: int = 100
    scale_algorithm: str = "lanczos"
    pad_color: str = "#000000"
    pad_transparent: bool = False
    rotate_preset: int = 0  # 0, 90, 180, 270
    rotate_custom_deg: float = 0.0
    flip_h: bool = False
    flip_v: bool = False
    border_px: int = 0
    border_color: str = "#b6a5ff"
    round_corners_px: int = 0
    round_corners_circle: bool = False
    stabilize: bool = False

    # --- Effects, Color & Transparency ---
    brightness: float = 0.0  # -1.0 .. 1.0
    contrast: float = 1.0    # 0.0 .. 3.0
    saturation: float = 1.0  # 0.0 .. 3.0
    gamma: float = 1.0       # 0.1 .. 4.0
    hue_deg: int = 0         # -180 .. 180
    color_filter: str = "none"
    sharpen: float = 0.0     # 0.0 .. 3.0
    blur: float = 0.0        # 0.0 .. 20.0
    pixelate: int = 0        # 0 .. 48 block size
    denoise: float = 0.0     # 0.0 .. 10.0
    grain: int = 0           # 0 .. 40
    vignette: float = 0.0    # 0.0 .. 1.0
    fade_in_sec: float = 0.0
    fade_out_sec: float = 0.0
    fade_color: str = "#000000"
    fading_reflection: bool = False
    reflection_height_pct: int = 30
    colorkey_enabled: bool = False
    colorkey_color: str = "#00ff00"
    colorkey_similarity: float = 0.15
    colorkey_blend: float = 0.05
    bg_matte_enabled: bool = False
    bg_matte_color: str = "#11131d"

    # --- Text, Meme, Subtitles, Overlay & Censor ---
    meme_top_text: str = ""
    meme_bottom_text: str = ""
    meme_all_caps: bool = True
    custom_text: str = ""
    custom_text_pos: str = "bottom_center"
    custom_text_x_pct: int = 50
    custom_text_y_pct: int = 85
    text_start_sec: float = 0.0
    text_end_sec: float = 0.0
    text_font: str = "Impact"
    text_custom_font_path: str = ""
    text_size: int = 36
    text_color: str = "#ffffff"
    text_stroke_width: int = 3
    text_stroke_color: str = "#000000"
    text_box_enabled: bool = False
    text_box_color: str = "#000000"
    text_box_opacity: int = 60
    subtitle_file: str = ""

    overlay_enabled: bool = False
    overlay_path: str = ""
    overlay_pos: str = "bottom_right"
    overlay_x_pct: int = 90
    overlay_y_pct: int = 90
    overlay_scale_pct: int = 25
    overlay_opacity: int = 100
    overlay_start_sec: float = 0.0
    overlay_end_sec: float = 0.0

    censor_enabled: bool = False
    censor_mode: str = "pixelate"
    censor_color: str = "#000000"
    censor_strength: int = 14
    censor_x_pct: int = 35
    censor_y_pct: int = 35
    censor_w_pct: int = 30
    censor_h_pct: int = 20
    censor_start_sec: float = 0.0
    censor_end_sec: float = 0.0

    # --- Palette, Optimization & Codecs ---
    palette_mode: str = "two_pass_full"
    max_colors: int = 256
    dither: str = "bayer"
    bayer_scale: int = 3
    diff_mode: str = "rectangle"  # rectangle, none
    reserve_transparent: bool = True
    alpha_threshold: int = 128
    lossy_level: int = 0
    gifsicle_opt_level: int = 0
    dedup_frames: bool = False
    strip_metadata: bool = True

    webp_lossless: bool = False
    webp_quality: int = 80
    webp_compression: int = 4
    webp_preset: str = "default"
    apng_pred: str = "mixed"  # none, sub, up, avg, paeth, mixed
    avif_crf: int = 28
    avif_speed: int = 6
    video_codec: str = "libx264"
    video_crf: int = 22
    video_mute: bool = True

    sprite_columns: int = 5
    sprite_padding: int = 0
    sprite_bg_color: str = "#000000"
    sprite_transparent: bool = True
    sprite_export_json: bool = True

    # --- CLI & Engine ---
    ffmpeg_path: str = ""
    ffprobe_path: str = ""
    gifsicle_path: str = ""
    extra_vf: str = ""
    extra_args: str = ""
    verbose: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict[str, Any] | None) -> "GifOptions":
        if not raw:
            return cls()
        valid = {f.name for f in fields(cls)}
        filtered = {k: v for k, v in raw.items() if k in valid}
        return cls(**filtered)

    def copy(self) -> "GifOptions":
        return self.from_dict(self.to_dict())


BUILTIN_PRESETS: dict[str, dict[str, Any]] = {
    "Original Quality (Keep Resolution · Source FPS)": {
        "output_format": "gif",
        "resize_mode": "original",
        "fps_mode": "source",
        "palette_mode": "two_pass_full",
        "max_colors": 256,
        "dither": "bayer",
        "bayer_scale": 3,
        "gifsicle_opt_level": 0,
        "diff_mode": "rectangle",
        "target_size_enabled": False,
        "playback_mode": "normal",
    },
    "Balanced High Quality (640px · 15 fps)": {
        "output_format": "gif",
        "resize_mode": "fit_width",
        "resize_width": 640,
        "scale_algorithm": "lanczos",
        "fps_mode": "custom",
        "fps": 15.0,
        "palette_mode": "two_pass_full",
        "max_colors": 256,
        "dither": "bayer",
        "bayer_scale": 3,
        "diff_mode": "rectangle",
        "target_size_enabled": False,
        "playback_mode": "normal",
    },
    "Discord Free (< 8 MB Auto-Fit)": {
        "output_format": "gif",
        "resize_mode": "fit_width",
        "resize_width": 480,
        "fps_mode": "custom",
        "fps": 15.0,
        "palette_mode": "two_pass_diff",
        "max_colors": 192,
        "dither": "bayer",
        "bayer_scale": 3,
        "diff_mode": "rectangle",
        "target_size_enabled": True,
        "target_size_mb": 7.8,
    },
    "Discord Nitro (< 10 MB · 20 fps)": {
        "output_format": "gif",
        "resize_mode": "fit_width",
        "resize_width": 640,
        "fps_mode": "custom",
        "fps": 20.0,
        "palette_mode": "two_pass_full",
        "max_colors": 256,
        "dither": "bayer",
        "bayer_scale": 3,
        "target_size_enabled": True,
        "target_size_mb": 9.8,
    },
    "Twitter / X (< 15 MB · 720p · 24 fps)": {
        "output_format": "gif",
        "resize_mode": "fit_width",
        "resize_width": 720,
        "fps_mode": "custom",
        "fps": 24.0,
        "palette_mode": "two_pass_full",
        "max_colors": 256,
        "dither": "bayer",
        "bayer_scale": 3,
        "target_size_enabled": True,
        "target_size_mb": 14.5,
    },
    "Ultra Smooth (720px · 30 fps · Per-Frame Palette)": {
        "output_format": "gif",
        "resize_mode": "fit_width",
        "resize_width": 720,
        "fps_mode": "custom",
        "fps": 30.0,
        "palette_mode": "per_frame",
        "max_colors": 256,
        "dither": "floyd_steinberg",
        "diff_mode": "none",
    },
    "Tiny Fast Web (< 2 MB · 480px · 12 fps)": {
        "output_format": "gif",
        "resize_mode": "fit_width",
        "resize_width": 480,
        "fps_mode": "custom",
        "fps": 12.0,
        "palette_mode": "two_pass_diff",
        "max_colors": 128,
        "dither": "bayer",
        "bayer_scale": 3,
        "dedup_frames": True,
        "lossy_level": 40,
        "target_size_enabled": True,
        "target_size_mb": 2.0,
    },
    "Anime & Clean UI (No Dither · Diff Palette)": {
        "output_format": "gif",
        "resize_mode": "fit_width",
        "resize_width": 640,
        "fps_mode": "custom",
        "fps": 15.0,
        "palette_mode": "two_pass_diff",
        "max_colors": 256,
        "dither": "none",
        "diff_mode": "rectangle",
    },
    "Pixel Art Sharp (Nearest Neighbor · 64 Colors)": {
        "output_format": "gif",
        "resize_mode": "fit_width",
        "resize_width": 512,
        "scale_algorithm": "neighbor",
        "fps_mode": "custom",
        "fps": 15.0,
        "palette_mode": "two_pass_diff",
        "max_colors": 64,
        "dither": "none",
    },
    "Animated WebP High Quality (Smaller than GIF)": {
        "output_format": "webp",
        "resize_mode": "fit_width",
        "resize_width": 720,
        "fps_mode": "custom",
        "fps": 24.0,
        "webp_lossless": False,
        "webp_quality": 85,
        "webp_compression": 4,
    },
    "Telegram Sticker (512px WebP)": {
        "output_format": "webp",
        "resize_mode": "fit_box",
        "resize_width": 512,
        "resize_height": 512,
        "fps_mode": "custom",
        "fps": 24.0,
        "max_duration_sec": 2.9,
        "webp_quality": 82,
    },
    "Boomerang Loop (Ping-Pong · 15 fps)": {
        "output_format": "gif",
        "resize_mode": "fit_width",
        "resize_width": 540,
        "fps_mode": "custom",
        "fps": 15.0,
        "playback_mode": "boomerang",
        "palette_mode": "two_pass_full",
        "max_colors": 256,
    },
    "Seamless Crossfade Loop (15 fps)": {
        "output_format": "gif",
        "resize_mode": "fit_width",
        "resize_width": 540,
        "fps_mode": "custom",
        "fps": 15.0,
        "playback_mode": "seamless_loop",
        "seamless_crossfade_sec": 0.5,
        "palette_mode": "two_pass_full",
    },
    "Convert GIF to MP4 (H.264 Universal)": {
        "output_format": "mp4",
        "resize_mode": "original",
        "fps_mode": "source",
        "video_codec": "libx264",
        "video_crf": 20,
        "video_mute": True,
    },
}


_PRESERVED_KEYS: tuple[str, ...] = (
    "output_dir",
    "save_next_to_source",
    "auto_convert_on_drop",
    "ffmpeg_path",
    "ffprobe_path",
    "gifsicle_path",
    "watch_folder_enabled",
    "watch_folder_path",
)


def apply_preset_patch(base: GifOptions, patch: dict[str, Any]) -> GifOptions:
    """Apply a built-in preset patch onto clean defaults while preserving user paths & automation."""
    preserved = {k: getattr(base, k) for k in _PRESERVED_KEYS}
    fresh = GifOptions(**preserved)
    merged = fresh.to_dict()
    merged.update(patch)
    return GifOptions.from_dict(merged)


def list_user_presets(presets_dir: Path) -> list[str]:
    if not presets_dir.is_dir():
        return []
    return sorted(p.stem for p in presets_dir.glob("*.json") if p.is_file())


def save_user_preset(presets_dir: Path, name: str, opts: GifOptions) -> Path:
    presets_dir.mkdir(parents=True, exist_ok=True)
    safe = "".join(c for c in name.strip() if c not in '\\/:*?"<>|').strip() or "Preset"
    target = presets_dir / f"{safe}.json"
    target.write_text(json.dumps(opts.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
    return target


def load_user_preset(presets_dir: Path, name: str) -> GifOptions:
    target = presets_dir / f"{name}.json"
    data = json.loads(target.read_text(encoding="utf-8"))
    return GifOptions.from_dict(data)
