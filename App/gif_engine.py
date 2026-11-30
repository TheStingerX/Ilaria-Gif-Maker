"""FFmpeg tool resolution, media probing, and full filtergraph/CLI construction for Ilaria Gif Maker."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
import io
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unicodedata
import urllib.parse
import urllib.request
import zipfile

from PIL import Image

from frame_engine import create_reflection_gradient_png, create_rounded_mask_png
from models import (
    ANIMATED_IMAGE_EXTENSIONS,
    MediaInfo,
    STATIC_IMAGE_EXTENSIONS,
    classify_media_path,
)
from options_model import GifOptions

APP_ROOT = Path(__file__).resolve().parent
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_WINDOWS_FORBIDDEN_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_WINDOWS_RESERVED_NAMES = {
    "CON", "PRN", "AUX", "NUL",
    "COM1", "COM2", "COM3", "COM4", "COM5", "COM6", "COM7", "COM8", "COM9",
    "LPT1", "LPT2", "LPT3", "LPT4", "LPT5", "LPT6", "LPT7", "LPT8", "LPT9",
}


def parse_extra_args(raw: str) -> list[str]:
    text = (raw or "").strip()
    if not text:
        return []
    try:
        tokens = shlex.split(text, posix=(sys.platform != "win32"))
    except ValueError:
        tokens = text.split()
    cleaned: list[str] = []
    for tok in tokens:
        if len(tok) >= 2 and ((tok[0] == '"' and tok[-1] == '"') or (tok[0] == "'" and tok[-1] == "'")):
            cleaned.append(tok[1:-1])
        else:
            cleaned.append(tok)
    return cleaned


def _winget_link_candidate(exe_name: str) -> str:
    local_app = os.environ.get("LOCALAPPDATA", "").strip()
    if not local_app:
        return ""
    winget_root = Path(local_app) / "Microsoft" / "WinGet"
    link = winget_root / "Links" / exe_name
    if link.is_file():
        return str(link)
    if exe_name in ("ffmpeg.exe", "ffprobe.exe", "ffplay.exe"):
        pkgs_dir = winget_root / "Packages"
        if pkgs_dir.is_dir():
            for pkg_pat in ("Gyan.FFmpeg*", "yt-dlp.FFmpeg*"):
                for match in sorted(pkgs_dir.glob(f"{pkg_pat}/*/bin/{exe_name}")):
                    if match.is_file():
                        return str(match)
    return ""


def resolve_winget_executable() -> str:
    found = shutil.which("winget")
    if found:
        return found
    local_app = os.environ.get("LOCALAPPDATA", "").strip()
    if local_app:
        cand = Path(local_app) / "Microsoft" / "WindowsApps" / "winget.exe"
        if cand.is_file():
            return str(cand)
    return ""


def resolve_ffmpeg_executable(configured: str = "") -> str:
    if configured:
        p = Path(configured)
        if p.is_file():
            return str(p)
        if p.is_dir():
            exe = p / "ffmpeg.exe"
            if exe.is_file():
                return str(exe)
    for cand in (
        APP_ROOT / "bin" / "ffmpeg.exe",
        APP_ROOT / "ffmpeg.exe",
        APP_ROOT / "assets" / "ffmpeg.exe",
    ):
        if cand.is_file():
            return str(cand)
    return shutil.which("ffmpeg") or _winget_link_candidate("ffmpeg.exe")


def resolve_ffprobe_executable(configured: str = "", ffmpeg_configured: str = "") -> str:
    if configured:
        p = Path(configured)
        if p.is_file():
            return str(p)
        if p.is_dir():
            exe = p / "ffprobe.exe"
            if exe.is_file():
                return str(exe)
    for cand in (
        APP_ROOT / "bin" / "ffprobe.exe",
        APP_ROOT / "ffprobe.exe",
        APP_ROOT / "assets" / "ffprobe.exe",
    ):
        if cand.is_file():
            return str(cand)
    ffmpeg_exe = resolve_ffmpeg_executable(ffmpeg_configured)
    if ffmpeg_exe:
        sibling = Path(ffmpeg_exe).with_name("ffprobe.exe")
        if sibling.is_file():
            return str(sibling)
    return shutil.which("ffprobe") or _winget_link_candidate("ffprobe.exe")


def resolve_gifsicle_executable(configured: str = "") -> str:
    if configured:
        p = Path(configured)
        if p.is_file():
            return str(p)
        if p.is_dir():
            exe = p / "gifsicle.exe"
            if exe.is_file():
                return str(exe)
    for cand in (
        APP_ROOT / "bin" / "gifsicle.exe",
        APP_ROOT / "gifsicle.exe",
    ):
        if cand.is_file():
            return str(cand)
    return shutil.which("gifsicle") or _winget_link_candidate("gifsicle.exe")


def resolve_managed_python() -> str:
    for cand in (
        APP_ROOT / "runtime" / "python.exe",
        APP_ROOT / ".venv" / "Scripts" / "python.exe",
    ):
        if cand.is_file():
            return str(cand)
    return sys.executable or shutil.which("python") or ""


def download_and_install_gifsicle(log_cb=None) -> Path:
    """Download the latest 64-bit Windows build of Gifsicle into App\\bin\\gifsicle.exe."""
    index_url = "https://eternallybored.org/misc/gifsicle/"
    headers = {"User-Agent": "IlariaGifMaker/1.0"}
    rel_href = "releases/gifsicle-1.97-win64.zip"
    if log_cb:
        log_cb(f"Checking latest Windows Gifsicle release at {index_url}…")
    try:
        req = urllib.request.Request(index_url, headers=headers)
        with urllib.request.urlopen(req, timeout=20) as resp:
            html = resp.read().decode("utf-8", errors="replace")
        m = re.search(r'href="([^"]*win64\.zip)"', html, re.IGNORECASE)
        if m:
            rel_href = m.group(1)
    except Exception as exc:
        if log_cb:
            log_cb(f"Release index check fallback ({exc}); trying {rel_href}…")

    zip_url = urllib.parse.urljoin(index_url, rel_href)
    if log_cb:
        log_cb(f"Downloading {zip_url}…")
    req_zip = urllib.request.Request(zip_url, headers=headers)
    with urllib.request.urlopen(req_zip, timeout=45) as resp:
        zip_bytes = resp.read()

    bin_dir = APP_ROOT / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    target = bin_dir / "gifsicle.exe"
    tmp_target = bin_dir / "gifsicle.exe.tmp"

    extracted = False
    with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
        for member in zf.namelist():
            if Path(member).name.lower() == "gifsicle.exe":
                with zf.open(member) as src, open(tmp_target, "wb") as dst:
                    shutil.copyfileobj(src, dst)
                os.replace(tmp_target, target)
                extracted = True
                break
    if not extracted:
        tmp_target.unlink(missing_ok=True)
        raise RuntimeError("Downloaded archive did not contain gifsicle.exe.")
    if log_cb:
        log_cb(f"Installed Gifsicle to {target}")
    return target


def download_and_install_ffmpeg_portable(log_cb=None) -> Path:
    """Download Gyan.FFmpeg essentials zip and extract ffmpeg.exe + ffprobe.exe into App\\bin."""
    url = "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip"
    headers = {"User-Agent": "IlariaGifMaker/1.0"}
    bin_dir = APP_ROOT / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    if log_cb:
        log_cb(f"Downloading portable FFmpeg build from {url}…")

    with tempfile.TemporaryDirectory(prefix="ilaria_ff_dl_") as td:
        zip_path = Path(td) / "ffmpeg.zip"
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=180) as resp, open(zip_path, "wb") as dst:
            shutil.copyfileobj(resp, dst, length=1024 * 256)

        with zipfile.ZipFile(zip_path, "r") as zf:
            for member in zf.namelist():
                fname = Path(member).name.lower()
                if fname in ("ffmpeg.exe", "ffprobe.exe"):
                    dest = bin_dir / fname
                    tmp_dest = bin_dir / f"{fname}.tmp"
                    with zf.open(member) as src, open(tmp_dest, "wb") as out_f:
                        shutil.copyfileobj(src, out_f)
                    os.replace(tmp_dest, dest)
                    if log_cb:
                        log_cb(f"Extracted {dest}")
    return bin_dir / "ffmpeg.exe"


def build_tool_manage_command(
    tool: str,
    *,
    mode: str = "upgrade",
    winget_exe: str = "",
) -> tuple[list[str], str]:
    kind = (tool or "").strip().lower()
    action_word = "Downloading" if mode == "install" else "Updating"
    wg = winget_exe or resolve_winget_executable()
    if kind in ("ffmpeg", "ffprobe"):
        if not wg:
            return [], f"{action_word} FFmpeg (portable)"
        verb = "install" if mode == "install" else "upgrade"
        cmd = [
            wg, verb, "--id", "Gyan.FFmpeg", "-e",
            "--accept-package-agreements", "--accept-source-agreements",
            "--disable-interactivity",
        ]
        label = "FFmpeg & FFprobe"
        return cmd, f"{action_word} {label}"
    if kind == "pillow":
        py = resolve_managed_python()
        if not py:
            return [], f"{action_word} Pillow (Python not found)"
        cmd = [py, "-m", "pip", "install"]
        if mode != "install":
            cmd.append("-U")
        else:
            cmd.append("--force-reinstall")
        cmd.append("Pillow")
        return cmd, f"{action_word} Pillow"
    if kind == "gifsicle":
        return [], f"{action_word} Gifsicle"
    return [], f"Unknown tool: {tool}"


def to_ffmpeg_color(hex_color: str, alpha: float = 1.0) -> str:
    s = (hex_color or "#000000").strip().lstrip("#")
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    if len(s) != 6 or not re.fullmatch(r"[0-9a-fA-F]{6}", s):
        s = "000000"
    if alpha < 0.999:
        a = max(0.0, min(1.0, float(alpha)))
        return f"0x{s.lower()}@{a:.2f}"
    return f"0x{s.lower()}"


def escape_ffmpeg_filter_path(path: str | Path) -> str:
    s = Path(path).as_posix()
    s = s.replace("\\", "/")
    s = s.replace(":", "\\:")
    s = s.replace("'", "\\'")
    s = s.replace(",", "\\,")
    s = s.replace("[", "\\[").replace("]", "\\]")
    return s


def escape_drawtext_literal(text: str) -> str:
    s = text.replace("\\", "\\\\")
    s = s.replace(":", "\\:")
    s = s.replace("'", "\\'")
    s = s.replace("%", "\\%")
    return s


def resolve_font_path(font_name: str, custom_path: str = "") -> str:
    if font_name == "custom" and custom_path and Path(custom_path).is_file():
        return str(Path(custom_path))
    fonts_dir = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
    mapping = {
        "Impact": ("impact.ttf",),
        "Arial Bold": ("arialbd.ttf", "arial.ttf"),
        "Segoe UI Bold": ("segoeuib.ttf", "segoeui.ttf"),
        "Comic Sans MS Bold": ("comicbd.ttf", "comic.ttf"),
        "Verdana Bold": ("verdanab.ttf", "verdana.ttf"),
        "Trebuchet MS Bold": ("trebucbd.ttf", "trebuc.ttf"),
        "Georgia": ("georgiab.ttf", "georgia.ttf"),
        "Consolas": ("consolab.ttf", "consola.ttf"),
    }
    candidates = list(mapping.get(font_name, ())) + ["impact.ttf", "arialbd.ttf", "segoeui.ttf", "arial.ttf"]
    for fname in candidates:
        p = fonts_dir / fname
        if p.is_file():
            return str(p)
    if custom_path and Path(custom_path).is_file():
        return str(Path(custom_path))
    return ""


def _sanitize_component(name: str, windows_safe: bool = True, ascii_only: bool = False, max_len: int = 180) -> str:
    s = name or "output"
    if ascii_only:
        s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode("ascii")
        s = re.sub(r"[^A-Za-z0-9._ \-()]+", "_", s)
    if windows_safe:
        s = _WINDOWS_FORBIDDEN_RE.sub("_", s)
    s = s.strip(" .") or "output"
    if windows_safe and s.upper() in _WINDOWS_RESERVED_NAMES:
        s = f"_{s}"
    if max_len > 0 and len(s) > max_len:
        s = s[:max_len].rstrip(" .")
    return s or "output"


def output_extension_for_format(output_format: str) -> str:
    fmt = (output_format or "gif").lower()
    return {
        "gif": ".gif",
        "webp": ".webp",
        "apng": ".png",
        "avif": ".avif",
        "mp4": ".mp4",
        "webm": ".webm",
        "spritesheet": ".png",
    }.get(fmt, ".gif")


def format_output_path(
    source_path: Path,
    opts: GifOptions,
    info: MediaInfo | None = None,
) -> Path:
    fmt = (opts.output_format or "gif").lower()
    base_dir = source_path.parent if opts.save_next_to_source else Path(opts.output_dir or source_path.parent)
    now = datetime.now()

    fps_val = info.fps if (opts.fps_mode == "source" and info and info.fps > 0) else opts.fps
    w_val = info.width if (opts.resize_mode == "original" and info and info.width > 0) else opts.resize_width
    h_val = info.height if (opts.resize_mode == "original" and info and info.height > 0) else opts.resize_height

    tokens = {
        "name": source_path.stem,
        "fps": f"{fps_val:g}",
        "width": str(w_val),
        "height": str(h_val),
        "format": fmt,
        "date": now.strftime("%Y-%m-%d"),
        "time": now.strftime("%H-%M-%S"),
    }
    tpl = (opts.output_template or "{name}").strip() or "{name}"
    rendered = tpl
    for k, v in tokens.items():
        rendered = rendered.replace("{" + k + "}", str(v))

    parts = [p for p in re.split(r"[\\/]+", rendered) if p and p not in (".", "..")]
    if not parts:
        parts = [source_path.stem]

    clean_parts = [
        _sanitize_component(
            part,
            windows_safe=opts.windows_filenames,
            ascii_only=opts.restrict_filenames,
            max_len=opts.trim_filenames,
        )
        for part in parts
    ]
    rel = Path(*clean_parts)

    if fmt.startswith("frames_"):
        return base_dir / f"{rel}_frames"
    if fmt == "spritesheet":
        return base_dir / f"{rel}_spritesheet.png"
    ext = output_extension_for_format(fmt)
    return (base_dir / rel).with_suffix(ext)


def resolve_collision_path(path: Path, mode: str, is_dir: bool = False) -> Path | None:
    if not path.exists():
        return path
    m = (mode or "rename").lower()
    if m == "overwrite":
        return path
    if m == "skip":
        return None
    stem = path.name if is_dir else path.stem
    suffix = "" if is_dir else path.suffix
    for n in range(1, 10000):
        cand = path.with_name(f"{stem} ({n}){suffix}")
        if not cand.exists():
            return cand
    return path


def format_command_preview(cmd: list[str]) -> str:
    if not cmd:
        return ""
    if sys.platform == "win32":
        parts = []
        for arg in cmd:
            if not arg or any(ch in arg for ch in (' ', '\t', '"', ';', '(', ')', '[', ']')):
                parts.append('"' + arg.replace('"', '\\"') + '"')
            else:
                parts.append(arg)
        return " ".join(parts)
    return shlex.join(cmd)


def _parse_rate(rate_str: str) -> float:
    s = (rate_str or "").strip()
    if not s or s == "0/0":
        return 0.0
    if "/" in s:
        a, b = s.split("/", 1)
        try:
            den = float(b)
            return float(a) / den if den > 0 else 0.0
        except ValueError:
            return 0.0
    try:
        return float(s)
    except ValueError:
        return 0.0


def probe_media(path: str | Path, ffprobe_exe: str = "", ffmpeg_exe: str = "") -> MediaInfo:
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"File not found: {p}")

    media_type = classify_media_path(p)
    info = MediaInfo(
        path=str(p),
        filename=p.name,
        media_type=media_type,
        file_size_bytes=p.stat().st_size,
    )

    ext = p.suffix.lower()
    if ext in STATIC_IMAGE_EXTENSIONS or ext in ANIMATED_IMAGE_EXTENSIONS:
        try:
            with Image.open(p) as im:
                info.width, info.height = im.size
                info.has_alpha = im.mode in ("RGBA", "LA", "PA") or ("transparency" in im.info)
                n_frames = int(getattr(im, "n_frames", 1) or 1)
                info.frame_count = n_frames
                info.codec = (im.format or ext.lstrip(".")).lower()
                info.pix_fmt = im.mode.lower()
                if n_frames > 1:
                    total_ms = 0
                    for idx in range(min(n_frames, 300)):
                        im.seek(idx)
                        total_ms += max(10, int(im.info.get("duration", 100) or 100))
                    if n_frames > 300:
                        total_ms = int(total_ms * (n_frames / 300.0))
                    info.duration_sec = total_ms / 1000.0
                    if info.duration_sec > 0:
                        info.fps = n_frames / info.duration_sec
                    if ext != ".gif":
                        info.media_type = "animated_image"
                else:
                    if ext in STATIC_IMAGE_EXTENSIONS:
                        info.media_type = "image"
                im.seek(0)
                thumb = im.convert("RGBA")
                thumb.thumbnail((320, 320), Image.Resampling.LANCZOS)
                import io
                buf = io.BytesIO()
                thumb.save(buf, format="PNG")
                info.thumb_bytes = buf.getvalue()
        except Exception:
            pass

    if ffprobe_exe and (info.width == 0 or media_type == "video" or ext in (".webp", ".apng")):
        try:
            cmd = [
                ffprobe_exe,
                "-v", "quiet",
                "-print_format", "json",
                "-show_format",
                "-show_streams",
                str(p),
            ]
            res = subprocess.run(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=_NO_WINDOW,
                timeout=15,
            )
            if res.returncode == 0 and res.stdout.strip():
                data = json.loads(res.stdout)
                fmt_obj = data.get("format") or {}
                streams = data.get("streams") or []
                vstream = next((s for s in streams if s.get("codec_type") == "video"), None)
                astream = next((s for s in streams if s.get("codec_type") == "audio"), None)
                info.has_audio = astream is not None
                if vstream:
                    info.width = int(vstream.get("width") or info.width or 0)
                    info.height = int(vstream.get("height") or info.height or 0)
                    info.codec = str(vstream.get("codec_name") or info.codec)
                    info.pix_fmt = str(vstream.get("pix_fmt") or info.pix_fmt)
                    if "a" in info.pix_fmt or "pal8" in info.pix_fmt:
                        info.has_alpha = info.has_alpha or ("yuva" in info.pix_fmt or "rgba" in info.pix_fmt or "bgra" in info.pix_fmt)
                    fps_val = _parse_rate(vstream.get("avg_frame_rate", "")) or _parse_rate(vstream.get("r_frame_rate", ""))
                    if fps_val > 0 and info.fps <= 0:
                        info.fps = fps_val
                    elif fps_val > 0 and media_type == "video":
                        info.fps = fps_val
                    dur_raw = vstream.get("duration") or fmt_obj.get("duration")
                    if dur_raw and info.duration_sec <= 0:
                        try:
                            info.duration_sec = float(dur_raw)
                        except ValueError:
                            pass
                    nb_frames = vstream.get("nb_frames")
                    if nb_frames and info.frame_count <= 0:
                        try:
                            info.frame_count = int(nb_frames)
                        except ValueError:
                            pass
                    if info.frame_count <= 0 and info.duration_sec > 0 and info.fps > 0:
                        info.frame_count = max(1, int(round(info.duration_sec * info.fps)))
                br = fmt_obj.get("bit_rate")
                if br:
                    try:
                        info.bitrate_kbps = int(float(br) / 1000.0)
                    except ValueError:
                        pass
        except Exception:
            pass

    if not info.thumb_bytes and ffmpeg_exe:
        seek_t = min(1.0, info.duration_sec * 0.25) if info.duration_sec > 0.2 else 0.0
        info.thumb_bytes = extract_frame_at(p, seek_t, ffmpeg_exe=ffmpeg_exe, max_width=320)

    return info


def extract_frame_at(
    path: str | Path,
    timestamp_sec: float,
    ffmpeg_exe: str = "",
    max_width: int = 720,
) -> bytes:
    p = Path(path)
    if not p.is_file():
        return b""
    if not ffmpeg_exe:
        try:
            with Image.open(p) as im:
                rgba = im.convert("RGBA")
                if rgba.width > max_width:
                    nh = max(1, int(round(rgba.height * (max_width / rgba.width))))
                    rgba = rgba.resize((max_width, nh), Image.Resampling.LANCZOS)
                import io
                buf = io.BytesIO()
                rgba.save(buf, format="PNG")
                return buf.getvalue()
        except Exception:
            return b""

    ts = max(0.0, float(timestamp_sec))
    vf = f"scale='min({max_width},iw)':-1:flags=lanczos"
    cmd = [ffmpeg_exe, "-y", "-hide_banner", "-loglevel", "error"]
    if ts > 0.0 and p.suffix.lower() not in (ANIMATED_IMAGE_EXTENSIONS | STATIC_IMAGE_EXTENSIONS):
        cmd.extend(["-ss", f"{ts:.3f}"])
    cmd.extend(["-i", str(p)])
    if ts > 0.0 and p.suffix.lower() in ANIMATED_IMAGE_EXTENSIONS:
        vf = f"trim=start={ts:.3f},setpts=PTS-STARTPTS,{vf}"
    cmd.extend(["-frames:v", "1", "-vf", vf, "-f", "image2pipe", "-vcodec", "png", "pipe:1"])
    try:
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=_NO_WINDOW, timeout=15)
        if res.returncode == 0 and res.stdout:
            return res.stdout
    except Exception:
        pass
    return b""


def detect_crop_rect(path: str | Path, ffmpeg_exe: str = "") -> tuple[int, int, int, int] | None:
    if not ffmpeg_exe or not Path(path).is_file():
        return None
    cmd = [
        ffmpeg_exe, "-hide_banner",
        "-i", str(path),
        "-vf", "fps=4,cropdetect=24:2:0",
        "-frames:v", "24",
        "-f", "null", "-",
    ]
    try:
        res = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=_NO_WINDOW,
            timeout=25,
        )
        matches = re.findall(r"crop=(\d+):(\d+):(\d+):(\d+)", res.stderr)
        if matches:
            w, h, x, y = map(int, matches[-1])
            if w > 0 and h > 0:
                return (x, y, w, h)
    except Exception:
        pass
    return None


class FilterGraphBuilder:
    """Composable FFmpeg -filter_complex stream graph manager."""

    def __init__(self, initial_label: str = "0:v"):
        self.cur = initial_label
        self.chains: list[str] = []
        self._counter = 0

    def next_label(self, prefix: str = "v") -> str:
        self._counter += 1
        return f"{prefix}{self._counter}"

    def pipe(self, filters: str | list[str]) -> str:
        if isinstance(filters, list):
            clean = [f for f in filters if f]
            if not clean:
                return self.cur
            chain_str = ",".join(clean)
        else:
            chain_str = filters.strip()
            if not chain_str:
                return self.cur
        nxt = self.next_label()
        self.chains.append(f"[{self.cur}]{chain_str}[{nxt}]")
        self.cur = nxt
        return nxt

    def add_raw(self, statement: str, new_cur: str) -> None:
        self.chains.append(statement)
        self.cur = new_cur

    def render(self) -> str:
        return ";".join(self.chains)


@dataclass
class ConversionPlan:
    commands: list[list[str]]
    expected_duration_sec: float
    temp_dir: Path | None
    output_path: Path
    preview_command: str
    needs_pillow_post: bool = False
    needs_gifsicle: bool = False
    is_image_sequence: bool = False
    is_spritesheet: bool = False
    used_hwaccel: bool = False
    parallel_gif_chunks: list[tuple[list[str], Path, float]] = field(default_factory=list)


def _parse_gif89a_blocks(data: bytes) -> tuple[bytes, list[bytes], list[bytes], int]:
    """Parse GIF89a binary stream into header(+GCT), app/comment blocks, frame blocks, and frame count."""
    if len(data) < 14 or data[:6] not in (b"GIF89a", b"GIF87a"):
        raise ValueError("Invalid GIF header while merging chunks.")
    packed = data[10]
    gct_size = (3 * (1 << ((packed & 7) + 1))) if (packed & 0x80) else 0
    pos = 13 + gct_size
    if pos >= len(data):
        raise ValueError("Truncated GIF global color table.")
    header = data[:pos]
    n = len(data)
    app_blocks: list[bytes] = []
    frame_blocks: list[bytes] = []
    frame_count = 0

    while pos < n:
        b = data[pos]
        if b == 0x3B:
            break
        if b == 0x21:
            if pos + 2 >= n:
                raise ValueError("Truncated GIF extension block.")
            start = pos
            label = data[pos + 1]
            p = pos + 2
            while p < n and data[p] != 0:
                p += 1 + data[p]
            if p >= n:
                raise ValueError("Unterminated GIF extension sub-block.")
            p += 1
            blk = data[start:p]
            if label in (0xFF, 0xFE):
                app_blocks.append(blk)
            else:
                frame_blocks.append(blk)
            pos = p
        elif b == 0x2C:
            if pos + 10 >= n:
                raise ValueError("Truncated GIF image descriptor.")
            start = pos
            lct_packed = data[pos + 9]
            lct_size = (3 * (1 << ((lct_packed & 7) + 1))) if (lct_packed & 0x80) else 0
            p = pos + 10 + lct_size + 1
            while p < n and data[p] != 0:
                p += 1 + data[p]
            if p >= n:
                raise ValueError("Unterminated GIF image data sub-block.")
            p += 1
            frame_blocks.append(data[start:p])
            frame_count += 1
            pos = p
        else:
            raise ValueError(f"Unexpected GIF block sentinel 0x{b:02X} at offset {pos}.")

    return header, app_blocks, frame_blocks, frame_count


def merge_gif_chunks(chunk_paths: list[Path], out_path: Path) -> int:
    """Losslessly splice parallel GIF chunk files sharing one Global Color Table into out_path."""
    if not chunk_paths:
        raise ValueError("No GIF chunks supplied to merge.")
    h0, apps0, blks0, total_frames = _parse_gif89a_blocks(chunk_paths[0].read_bytes())
    if total_frames <= 0:
        raise ValueError(f"First GIF chunk has zero frames: {chunk_paths[0].name}")

    all_blocks: list[bytes] = list(blks0)
    last_idx = len(chunk_paths) - 1
    for idx, ch_path in enumerate(chunk_paths[1:], start=1):
        hi, _appsi, blksi, fc = _parse_gif89a_blocks(ch_path.read_bytes())
        if fc == 0:
            if idx == last_idx:
                continue
            raise ValueError(f"Intermediate GIF chunk has zero frames: {ch_path.name}")
        if hi != h0:
            raise ValueError(f"Chunk GIF header/GCT mismatch in {ch_path.name}.")
        all_blocks.extend(blksi)
        total_frames += fc

    tmp_out = out_path.with_suffix(".merge.tmp.gif")
    try:
        with open(tmp_out, "wb") as fh:
            fh.write(h0)
            for ab in apps0:
                fh.write(ab)
            for fb in all_blocks:
                fh.write(fb)
            fh.write(b"\x3B")
        os.replace(tmp_out, out_path)
    finally:
        if tmp_out.is_file():
            tmp_out.unlink(missing_ok=True)
    return total_frames


def _calc_target_dimensions(
    cur_w: int,
    cur_h: int,
    opts: GifOptions,
) -> tuple[str, int, int]:
    """Return (ffmpeg_scale_filter, new_w, new_h). Returns (0, 0) for unknown source size."""
    mode = (opts.resize_mode or "original").lower()
    algo = (opts.scale_algorithm or "lanczos").lower()
    if algo not in ("lanczos", "bicubic", "bilinear", "spline", "neighbor", "area"):
        algo = "lanczos"

    w = max(8, int(opts.resize_width))
    h = max(8, int(opts.resize_height))
    pct = max(5, int(opts.resize_percent))
    need_even = opts.output_format in ("mp4", "webm")

    def _even(val: int) -> int:
        return max(2, (val // 2) * 2) if need_even else max(2, val)

    if mode == "original":
        if need_even and cur_w > 0 and cur_h > 0:
            nw, nh = _even(cur_w), _even(cur_h)
            if nw != cur_w or nh != cur_h:
                return f"scale={nw}:{nh}:flags={algo}", nw, nh
        elif need_even:
            return "scale=trunc(iw/2)*2:trunc(ih/2)*2", 0, 0
        return "", cur_w, cur_h

    if mode == "fit_width":
        nw = _even(w)
        nh = _even(int(round(cur_h * (nw / cur_w)))) if (cur_w > 0 and cur_h > 0) else 0
        h_expr = "-2" if need_even else "-1"
        return f"scale={nw}:{h_expr}:flags={algo}", nw, nh

    if mode == "fit_height":
        nh = _even(h)
        nw = _even(int(round(cur_w * (nh / cur_h)))) if (cur_w > 0 and cur_h > 0) else 0
        w_expr = "-2" if need_even else "-1"
        return f"scale={w_expr}:{nh}:flags={algo}", nw, nh

    if mode == "fit_box":
        nw, nh = _even(w), _even(h)
        out_w, out_h = 0, 0
        if cur_w > 0 and cur_h > 0:
            sc = min(nw / cur_w, nh / cur_h)
            out_w = _even(int(round(cur_w * sc)))
            out_h = _even(int(round(cur_h * sc)))
        flt = f"scale={nw}:{nh}:force_original_aspect_ratio=decrease:flags={algo}"
        if need_even:
            flt += ",scale=trunc(iw/2)*2:trunc(ih/2)*2"
        return flt, out_w, out_h

    if mode == "cover":
        nw, nh = _even(w), _even(h)
        flt = (
            f"scale={nw}:{nh}:force_original_aspect_ratio=increase:flags={algo},"
            f"crop={nw}:{nh}"
        )
        return flt, nw, nh

    if mode == "pad":
        nw, nh = _even(w), _even(h)
        pad_col = "0x000000@0.00" if opts.pad_transparent else to_ffmpeg_color(opts.pad_color)
        prefix = "format=rgba," if opts.pad_transparent else ""
        flt = (
            f"{prefix}scale={nw}:{nh}:force_original_aspect_ratio=decrease:flags={algo},"
            f"pad={nw}:{nh}:(ow-iw)/2:(oh-ih)/2:color={pad_col}"
        )
        return flt, nw, nh

    if mode == "stretch":
        nw, nh = _even(w), _even(h)
        return f"scale={nw}:{nh}:flags={algo}", nw, nh

    if mode == "percent":
        frac = pct / 100.0
        nw = _even(int(round(cur_w * frac))) if cur_w > 0 else 0
        nh = _even(int(round(cur_h * frac))) if cur_h > 0 else 0
        if nw > 0 and nh > 0:
            return f"scale={nw}:{nh}:flags={algo}", nw, nh
        if need_even:
            return f"scale=trunc(iw*{frac:.4f}/2)*2:trunc(ih*{frac:.4f}/2)*2:flags={algo}", 0, 0
        return f"scale=iw*{frac:.4f}:ih*{frac:.4f}:flags={algo}", 0, 0

    return "", cur_w, cur_h


def _pos_expr(pos: str, x_pct: int, y_pct: int, w_var: str, h_var: str, mw_var: str, mh_var: str, margin_expr: str = "max(10\\,min(W\\,H)*0.03)") -> tuple[str, str]:
    """Compute FFmpeg x/y expressions for drawtext (w,h,text_w,text_h) or overlay (W,H,w,h)."""
    p = (pos or "bottom_center").lower()
    if p == "custom":
        fx = max(0.0, min(1.0, x_pct / 100.0))
        fy = max(0.0, min(1.0, y_pct / 100.0))
        return f"max(0\\,({mw_var}-{w_var})*{fx:.3f})", f"max(0\\,({mh_var}-{h_var})*{fy:.3f})"
    x_map = {
        "left": margin_expr,
        "center": f"({mw_var}-{w_var})/2",
        "right": f"{mw_var}-{w_var}-{margin_expr}",
    }
    y_map = {
        "top": margin_expr,
        "middle": f"({mh_var}-{h_var})/2",
        "center": f"({mh_var}-{h_var})/2",
        "bottom": f"{mh_var}-{h_var}-{margin_expr}",
    }
    if p == "center":
        return x_map["center"], y_map["center"]
    parts = p.split("_", 1)
    y_key = parts[0] if parts[0] in y_map else "bottom"
    x_key = parts[1] if len(parts) > 1 and parts[1] in x_map else "center"
    return x_map[x_key], y_map[y_key]


def _color_filter_chain(name: str) -> list[str]:
    flt = (name or "none").lower()
    if flt == "grayscale":
        return ["hue=s=0"]
    if flt == "sepia":
        return ["colorchannelmixer=.393:.769:.189:0:.349:.686:.168:0:.272:.534:.131:0"]
    if flt == "vintage":
        return ["eq=contrast=0.92:saturation=0.72:brightness=0.04", "colorbalance=rs=0.14:gs=0.06:bs=-0.12:rm=0.08:bm=-0.06"]
    if flt == "warm":
        return ["colorbalance=rs=0.18:gs=0.05:bs=-0.14"]
    if flt == "cool":
        return ["colorbalance=rs=-0.12:gs=0.03:bs=0.18"]
    if flt == "contrast_punch":
        return ["eq=contrast=1.28:saturation=1.22"]
    if flt == "vibrant":
        return ["eq=saturation=1.48:contrast=1.08"]
    if flt == "invert":
        return ["negate"]
    if flt == "thermal":
        return ["hue=s=0", "curves=r='0/0 0.35/0.2 0.7/0.95 1/1':g='0/0 0.45/0.05 0.75/0.65 1/1':b='0/0.35 0.35/0.85 0.7/0.15 1/0.1'"]
    if flt == "vaporwave":
        return ["colorbalance=rs=0.18:gs=-0.08:bs=0.28:rh=0.15:bh=0.22", "eq=saturation=1.35:contrast=1.12"]
    if flt == "cyberpunk":
        return ["colorbalance=rm=-0.12:gm=0.10:bm=0.24:rh=0.22:gh=-0.08:bh=0.20", "eq=contrast=1.18:saturation=1.35"]
    if flt == "crt":
        return ["drawgrid=w=iw:h=3:t=1:c=0x000000@0.35", "eq=contrast=1.08:saturation=1.12"]
    if flt == "rgb_shift":
        return ["format=rgba", "rgbashift=rh=-4:bh=4:rv=1:bv=-1"]
    return []


def build_conversion_plan(
    source_path: Path,
    output_path: Path,
    opts: GifOptions,
    info: MediaInfo | None = None,
    temp_dir: Path | None = None,
    ffmpeg_exe: str = "",
    gifsicle_exe: str = "",
) -> ConversionPlan:
    """Assemble full multi-stage FFmpeg conversion plan from GifOptions."""
    ff = ffmpeg_exe or resolve_ffmpeg_executable(opts.ffmpeg_path) or "ffmpeg"
    fmt = (opts.output_format or "gif").lower()
    src_ext = source_path.suffix.lower()
    is_anim_img = src_ext in ANIMATED_IMAGE_EXTENSIONS
    is_static_img = src_ext in STATIC_IMAGE_EXTENSIONS
    is_video = not is_anim_img and not is_static_img

    cur_w = info.width if (info and info.width > 0) else 0
    cur_h = info.height if (info and info.height > 0) else 0
    src_fps = info.fps if (info and info.fps > 0) else 24.0
    src_dur = info.duration_sec if (info and info.duration_sec > 0) else 0.0

    # --- 1. Input arguments & Time Trim ---
    in_args: list[str] = []
    used_hwaccel = False
    if is_video and opts.hwaccel and opts.hwaccel != "none":
        if opts.hwaccel != "auto":
            in_args.extend(["-hwaccel", opts.hwaccel])
            used_hwaccel = True
        elif fmt in ("mp4", "webm"):
            # Skip -hwaccel auto for CPU-bound GIF/image encoders to avoid VRAM->CPU transfer overhead
            in_args.extend(["-hwaccel", "auto"])
            used_hwaccel = True

    start_sec = max(0.0, float(opts.start_sec)) if opts.trim_enabled else 0.0
    end_sec = max(0.0, float(opts.end_sec)) if opts.trim_enabled else 0.0
    if opts.skip_start_frames > 0 and src_fps > 0:
        start_sec += opts.skip_start_frames / src_fps
    if opts.skip_end_frames > 0 and src_dur > 0 and src_fps > 0:
        end_cap = max(0.05, src_dur - (opts.skip_end_frames / src_fps))
        end_sec = min(end_sec, end_cap) if end_sec > 0 else end_cap

    clip_dur = 0.0
    if end_sec > start_sec:
        clip_dur = end_sec - start_sec
    elif src_dur > start_sec:
        clip_dur = src_dur - start_sec
    if opts.max_duration_sec > 0:
        clip_dur = min(clip_dur, float(opts.max_duration_sec)) if clip_dur > 0 else float(opts.max_duration_sec)
        if end_sec > 0:
            end_sec = min(end_sec, start_sec + float(opts.max_duration_sec))
        else:
            end_sec = start_sec + float(opts.max_duration_sec)

    filter_trim = ""
    if is_static_img:
        dur_static = clip_dur if clip_dur > 0 else 2.0
        in_args.extend(["-loop", "1", "-t", f"{dur_static:.3f}"])
        clip_dur = dur_static
    elif is_video:
        if start_sec > 0.0:
            in_args.extend(["-ss", f"{start_sec:.3f}"])
        if clip_dur > 0.0 and (opts.trim_enabled or opts.max_duration_sec > 0 or opts.skip_end_frames > 0):
            in_args.extend(["-t", f"{clip_dur:.3f}"])
    elif is_anim_img:
        if start_sec > 0.0 and end_sec > start_sec:
            filter_trim = f"trim=start={start_sec:.3f}:end={end_sec:.3f},setpts=PTS-STARTPTS"
        elif start_sec > 0.0:
            filter_trim = f"trim=start={start_sec:.3f},setpts=PTS-STARTPTS"
        elif end_sec > 0.0:
            filter_trim = f"trim=end={end_sec:.3f},setpts=PTS-STARTPTS"

    in_args.extend(["-i", str(source_path)])

    fg = FilterGraphBuilder("0:v")
    if filter_trim:
        fg.pipe(filter_trim)

    # --- 2. Crop ---
    if opts.crop_enabled and opts.crop_w > 0 and opts.crop_h > 0:
        cx = max(0, int(opts.crop_x))
        cy = max(0, int(opts.crop_y))
        cw = max(2, int(opts.crop_w))
        ch = max(2, int(opts.crop_h))
        if cur_w > 0 and cur_h > 0:
            cx = min(cx, max(0, cur_w - 2))
            cy = min(cy, max(0, cur_h - 2))
            cw = min(cw, cur_w - cx)
            ch = min(ch, cur_h - cy)
            cur_w, cur_h = cw, ch
        fg.pipe(f"crop={cw}:{ch}:{cx}:{cy}")

    # --- 3. Stabilize, Flip, Rotate ---
    if opts.stabilize and not is_static_img:
        fg.pipe("deshake")

    if opts.flip_h:
        fg.pipe("hflip")
    if opts.flip_v:
        fg.pipe("vflip")

    rot_p = int(opts.rotate_preset) % 360
    if rot_p == 90:
        fg.pipe("transpose=1")
        if cur_w > 0 and cur_h > 0:
            cur_w, cur_h = cur_h, cur_w
    elif rot_p == 180:
        fg.pipe("transpose=1,transpose=1")
    elif rot_p == 270:
        fg.pipe("transpose=2")
        if cur_w > 0 and cur_h > 0:
            cur_w, cur_h = cur_h, cur_w

    if abs(float(opts.rotate_custom_deg)) > 0.05:
        rad = float(opts.rotate_custom_deg) * 3.141592653589793 / 180.0
        fg.pipe(f"format=rgba,rotate={rad:.5f}:ow=rotw({rad:.5f}):oh=roth({rad:.5f}):fillcolor=none")
        # Reset exact dimensions since roted bounding box changes slightly
        cur_w, cur_h = 0, 0

    # --- 4. Resize ---
    scale_flt, new_w, new_h = _calc_target_dimensions(cur_w, cur_h, opts)
    if scale_flt:
        fg.pipe(scale_flt)
        cur_w, cur_h = new_w, new_h

    # --- 5. Speed, FPS / Motion Interpolation, Drop Nth ---
    spd = max(25, min(500, int(opts.speed_percent)))
    if spd != 100:
        fg.pipe(f"setpts=PTS/({spd / 100.0:.3f})")

    eff_dur = (clip_dur if clip_dur > 0 else src_dur) / (spd / 100.0) if (clip_dur > 0 or src_dur > 0) else 0.0
    target_fps = src_fps if opts.fps_mode == "source" else max(1.0, min(60.0, float(opts.fps)))

    if opts.motion_interp in ("blend", "mci") and not is_static_img:
        mi_mode = "blend" if opts.motion_interp == "blend" else "mci"
        fg.pipe(f"minterpolate=fps={target_fps:.3f}:mi_mode={mi_mode}")
    elif opts.fps_mode == "custom" or is_static_img:
        fg.pipe(f"fps={target_fps:.3f}")

    if opts.drop_nth_frame >= 2 and not is_static_img:
        n_val = int(opts.drop_nth_frame)
        if opts.drop_nth_preserve_timing:
            fg.pipe(f"select='mod(n+1\\,{n_val})'")
        else:
            fg.pipe(f"select='mod(n+1\\,{n_val})',setpts=N/({target_fps:.3f}*TB)")

    # --- 6. Playback Mode ---
    pb = (opts.playback_mode or "normal").lower()
    if pb == "reverse":
        fg.pipe("reverse,setpts=PTS-STARTPTS")
    elif pb == "boomerang":
        f1 = fg.next_label("bm")
        f2 = fg.next_label("bm")
        rev = fg.next_label("bm")
        out_bm = fg.next_label("bm")
        fg.add_raw(
            f"[{fg.cur}]split[{f1}][{f2}];[{f2}]reverse,trim=start_frame=1,setpts=PTS-STARTPTS[{rev}];"
            f"[{f1}][{rev}]concat=n=2:v=1:a=0[{out_bm}]",
            out_bm,
        )
        eff_dur = eff_dur * 2.0 if eff_dur > 0 else 0.0
    elif pb == "reverse_boomerang":
        f1 = fg.next_label("rbm")
        f2 = fg.next_label("rbm")
        rev = fg.next_label("rbm")
        out_rbm = fg.next_label("rbm")
        fg.add_raw(
            f"[{fg.cur}]split[{f1}][{f2}];[{f1}]reverse,setpts=PTS-STARTPTS[{rev}];"
            f"[{f2}]trim=start_frame=1,setpts=PTS-STARTPTS[{f2}_t];"
            f"[{rev}][{f2}_t]concat=n=2:v=1:a=0[{out_rbm}]",
            out_rbm,
        )
        eff_dur = eff_dur * 2.0 if eff_dur > 0 else 0.0
    elif pb == "seamless_loop" and eff_dur > 0.45:
        xf = min(float(opts.seamless_crossfade_sec), eff_dur * 0.4)
        if xf >= 0.15:
            half = eff_dur - xf
            s1 = fg.next_label("sl")
            s2 = fg.next_label("sl")
            a = fg.next_label("sl")
            b = fg.next_label("sl")
            out_sl = fg.next_label("sl")
            fg.add_raw(
                f"[{fg.cur}]split[{s1}][{s2}];"
                f"[{s1}]trim=start={xf:.3f},setpts=PTS-STARTPTS[{a}];"
                f"[{s2}]trim=start=0:end={xf:.3f},setpts=PTS-STARTPTS[{b}];"
                f"[{a}][{b}]xfade=transition=fade:duration={xf:.3f}:offset={max(0.05, half - xf):.3f}[{out_sl}]",
                out_sl,
            )
            eff_dur = max(0.2, eff_dur - xf)

    # --- 7. Deduplicate static frames ---
    if opts.dedup_frames and not is_static_img:
        fg.pipe("mpdecimate")

    # --- 8. Color Adjustments & Filter Presets ---
    eq_parts = []
    if abs(opts.brightness) > 0.01:
        eq_parts.append(f"brightness={opts.brightness:.2f}")
    if abs(opts.contrast - 1.0) > 0.01:
        eq_parts.append(f"contrast={opts.contrast:.2f}")
    if abs(opts.saturation - 1.0) > 0.01:
        eq_parts.append(f"saturation={opts.saturation:.2f}")
    if abs(opts.gamma - 1.0) > 0.01:
        eq_parts.append(f"gamma={opts.gamma:.2f}")
    if eq_parts:
        fg.pipe("eq=" + ":".join(eq_parts))
    if int(opts.hue_deg) != 0:
        fg.pipe(f"hue=h={int(opts.hue_deg)}")

    preset_chain = _color_filter_chain(opts.color_filter)
    if preset_chain:
        fg.pipe(preset_chain)

    if opts.denoise > 0.05:
        d = float(opts.denoise)
        fg.pipe(f"hqdn3d={d:.2f}:{d * 0.75:.2f}:{d * 1.2:.2f}:{d:.2f}")
    if opts.sharpen > 0.05:
        fg.pipe(f"unsharp=5:5:{opts.sharpen:.2f}:5:5:0.0")
    if opts.blur > 0.1:
        fg.pipe(f"gblur=sigma={opts.blur:.2f}")
    if opts.pixelate >= 2:
        px = int(opts.pixelate)
        fg.pipe(
            f"crop=trunc(iw/{px})*{px}:trunc(ih/{px})*{px}:0:0,"
            f"scale=iw/{px}:ih/{px}:flags=neighbor,scale=iw*{px}:ih*{px}:flags=neighbor"
        )
        if cur_w > 0 and cur_h > 0:
            cur_w = (cur_w // px) * px
            cur_h = (cur_h // px) * px
    if opts.grain > 0:
        fg.pipe(f"noise=alls={int(opts.grain)}:allf=t+u")
    if opts.vignette > 0.02:
        ang = 0.25 + float(opts.vignette) * 0.95
        fg.pipe(f"vignette=angle={ang:.2f}")

    # --- 9. Chroma Key & Solid Matte Background ---
    has_alpha_effect = bool(opts.colorkey_enabled or opts.round_corners_px > 0 or opts.round_corners_circle or opts.fading_reflection or opts.pad_transparent)
    if opts.colorkey_enabled:
        ck_col = to_ffmpeg_color(opts.colorkey_color)
        fg.pipe(f"format=rgba,colorkey={ck_col}:{opts.colorkey_similarity:.3f}:{opts.colorkey_blend:.3f}")

    if opts.bg_matte_enabled:
        matte_col = to_ffmpeg_color(opts.bg_matte_color)
        m_ref = fg.next_label("mref")
        m_fg = fg.next_label("mfg")
        m_bg = fg.next_label("mbg")
        m_out = fg.next_label("mout")
        fg.add_raw(
            f"[{fg.cur}]split[{m_ref}][{m_fg}];"
            f"[{m_ref}]format=rgb24,drawbox=x=0:y=0:w=iw:h=ih:color={matte_col}:t=fill[{m_bg}];"
            f"[{m_bg}][{m_fg}]overlay=0:0:shortest=1:format=auto[{m_out}]",
            m_out,
        )

    # --- 10. Censor / Privacy Region ---
    if opts.censor_enabled:
        cx_f = max(0.0, min(0.98, opts.censor_x_pct / 100.0))
        cy_f = max(0.0, min(0.98, opts.censor_y_pct / 100.0))
        cw_f = max(0.02, min(1.0 - cx_f, opts.censor_w_pct / 100.0))
        ch_f = max(0.02, min(1.0 - cy_f, opts.censor_h_pct / 100.0))
        en_expr = ""
        if opts.censor_end_sec > opts.censor_start_sec:
            en_expr = f":enable='between(t,{opts.censor_start_sec:.2f},{opts.censor_end_sec:.2f})'"
        cmode = (opts.censor_mode or "pixelate").lower()
        if cmode in ("black_bar", "solid_color"):
            c_col = "0x000000" if cmode == "black_bar" else to_ffmpeg_color(opts.censor_color)
            fg.pipe(f"drawbox=x=iw*{cx_f:.3f}:y=ih*{cy_f:.3f}:w=iw*{cw_f:.3f}:h=ih*{ch_f:.3f}:color={c_col}:t=fill{en_expr}")
        else:
            b1 = fg.next_label("cm")
            b2 = fg.next_label("cp")
            cp_out = fg.next_label("cpo")
            ov_out = fg.next_label("cvo")
            if cmode == "blur":
                sig = max(2.0, float(opts.censor_strength) * 1.2)
                proc = f"crop=max(4\\,trunc(iw*{cw_f:.3f})):max(4\\,trunc(ih*{ch_f:.3f})):trunc(iw*{cx_f:.3f}):trunc(ih*{cy_f:.3f}),gblur=sigma={sig:.1f}"
            else:
                pix = max(4, int(opts.censor_strength))
                proc = (
                    f"crop=max({pix}\\,trunc(iw*{cw_f:.3f}/{pix})*{pix}):max({pix}\\,trunc(ih*{ch_f:.3f}/{pix})*{pix}):"
                    f"trunc(iw*{cx_f:.3f}):trunc(ih*{cy_f:.3f}),"
                    f"scale=iw/{pix}:ih/{pix}:flags=neighbor,scale=iw*{pix}:ih*{pix}:flags=neighbor"
                )
            fg.add_raw(
                f"[{fg.cur}]split[{b1}][{b2}];[{b2}]{proc}[{cp_out}];"
                f"[{b1}][{cp_out}]overlay=x=W*{cx_f:.3f}:y=H*{cy_f:.3f}{en_expr}[{ov_out}]",
                ov_out,
            )

    # --- 11. Image / GIF Overlay ---
    extra_inputs: list[str] = []
    next_in_idx = 1
    if opts.overlay_enabled and opts.overlay_path and Path(opts.overlay_path).is_file():
        ov_p = Path(opts.overlay_path)
        ov_idx = next_in_idx
        next_in_idx += 1
        ov_is_anim = ov_p.suffix.lower() in ANIMATED_IMAGE_EXTENSIONS
        if ov_is_anim:
            extra_inputs.extend(["-ignore_loop", "0", "-i", str(ov_p)])
        else:
            extra_inputs.extend(["-i", str(ov_p)])

        ov_lbl = fg.next_label("ov")
        if cur_w > 0:
            ov_w = max(8, int(round(cur_w * max(2, min(200, opts.overlay_scale_pct)) / 100.0)))
            ov_chain = f"[{ov_idx}:v]scale={ov_w}:-1:flags=lanczos,format=rgba"
        else:
            ov_frac = max(0.05, min(2.0, opts.overlay_scale_pct / 100.0))
            ov_chain = f"[{ov_idx}:v]scale=iw*{ov_frac:.2f}:-1:flags=lanczos,format=rgba"
        if opts.overlay_opacity < 100:
            op = max(0.0, min(1.0, opts.overlay_opacity / 100.0))
            ov_chain += f",colorchannelmixer=aa={op:.2f}"
        ov_chain += f"[{ov_lbl}]"
        ox, oy = _pos_expr(opts.overlay_pos, opts.overlay_x_pct, opts.overlay_y_pct, "w", "h", "W", "H")
        en_ov = ""
        if opts.overlay_end_sec > opts.overlay_start_sec:
            en_ov = f":enable='between(t,{opts.overlay_start_sec:.2f},{opts.overlay_end_sec:.2f})'"
        tail = ":shortest=1" if ov_is_anim else ":eof_action=repeat"
        ov_out = fg.next_label("ovm")
        fg.add_raw(f"{ov_chain};[{fg.cur}][{ov_lbl}]overlay=x={ox}:y={oy}{tail}{en_ov}:format=auto[{ov_out}]", ov_out)

    # --- 12. Subtitles Burn-in ---
    if opts.subtitle_file and Path(opts.subtitle_file).is_file():
        sub_esc = escape_ffmpeg_filter_path(opts.subtitle_file)
        fg.pipe(f"subtitles='{sub_esc}'")

    # --- 13. Text / Meme Top & Bottom / Custom Free Text ---
    font_path = resolve_font_path(opts.text_font, opts.text_custom_font_path)
    font_arg = f"fontfile='{escape_ffmpeg_filter_path(font_path)}':" if font_path else ""
    base_fs = max(10, int(opts.text_size))
    if cur_w > 0:
        scaled_fs = max(12, int(round(base_fs * max(0.45, min(2.0, cur_w / 640.0)))))
    else:
        scaled_fs = base_fs
    txt_col = to_ffmpeg_color(opts.text_color)
    brd_col = to_ffmpeg_color(opts.text_stroke_color)
    brd_w = max(0, int(opts.text_stroke_width))
    box_args = ""
    if opts.text_box_enabled:
        box_col = to_ffmpeg_color(opts.text_box_color, max(0.05, opts.text_box_opacity / 100.0))
        box_args = f":box=1:boxcolor={box_col}:boxborderw=8"

    def _add_drawtext(raw_text: str, fname: str, x_expr: str, y_expr: str, fsize: int, enable_window: bool = False) -> None:
        txt = raw_text.strip()
        if not txt:
            return
        max_chars = max(12, int((cur_w or 640) / max(8, fsize * 0.56)))
        wrapped = "\n".join(textwrap.wrap(txt, width=max_chars) or [txt])
        if temp_dir is not None:
            tfile = temp_dir / fname
            tfile.write_text(wrapped, encoding="utf-8")
            content_arg = f"textfile='{escape_ffmpeg_filter_path(tfile)}'"
        else:
            content_arg = f"text='{escape_drawtext_literal(wrapped)}'"
        en = ""
        if enable_window and opts.text_end_sec > opts.text_start_sec:
            en = f":enable='between(t,{opts.text_start_sec:.2f},{opts.text_end_sec:.2f})'"
        fg.pipe(
            f"drawtext={font_arg}{content_arg}:fontsize={fsize}:fontcolor={txt_col}"
            f":borderw={brd_w}:bordercolor={brd_col}{box_args}:x={x_expr}:y={y_expr}{en}"
        )

    top_txt = opts.meme_top_text.upper() if opts.meme_all_caps else opts.meme_top_text
    bot_txt = opts.meme_bottom_text.upper() if opts.meme_all_caps else opts.meme_bottom_text
    _add_drawtext(top_txt, "meme_top.txt", "(w-text_w)/2", "max(8\\,h*0.04)", scaled_fs, enable_window=False)
    _add_drawtext(bot_txt, "meme_bottom.txt", "(w-text_w)/2", "h-text_h-max(8\\,h*0.04)", scaled_fs, enable_window=False)
    if opts.custom_text.strip():
        tx, ty = _pos_expr(opts.custom_text_pos, opts.custom_text_x_pct, opts.custom_text_y_pct, "text_w", "text_h", "w", "h", "max(8\\,min(w\\,h)*0.04)")
        _add_drawtext(opts.custom_text, "custom_text.txt", tx, ty, scaled_fs, enable_window=True)

    # --- 14. Border ---
    if opts.border_px > 0:
        b = int(opts.border_px)
        bcol = to_ffmpeg_color(opts.border_color)
        fg.pipe(f"pad=iw+{2 * b}:ih+{2 * b}:{b}:{b}:color={bcol}")
        if cur_w > 0 and cur_h > 0:
            cur_w += 2 * b
            cur_h += 2 * b

    # --- 15. Rounded Corners / Circle Mask ---
    if (opts.round_corners_px > 0 or opts.round_corners_circle) and temp_dir is not None and cur_w > 0 and cur_h > 0:
        mask_path = temp_dir / "round_mask.png"
        create_rounded_mask_png(cur_w, cur_h, opts.round_corners_px, opts.round_corners_circle, mask_path)
        m_idx = next_in_idx
        next_in_idx += 1
        extra_inputs.extend(["-i", str(mask_path)])
        rm_in = fg.next_label("rm")
        rm_out = fg.next_label("rmo")
        fg.pipe("format=rgba")
        fg.add_raw(
            f"[{m_idx}:v]format=gray[{rm_in}];[{fg.cur}][{rm_in}]alphamerge[{rm_out}]",
            rm_out,
        )

    # --- 16. Fading Reflection ---
    if opts.fading_reflection and cur_w > 0 and cur_h > 0:
        rh = max(8, int(round(cur_h * max(10, min(60, opts.reflection_height_pct)) / 100.0)))
        if temp_dir is not None:
            grad_path = temp_dir / "reflect_grad.png"
            create_reflection_gradient_png(cur_w, rh, grad_path)
            g_idx = next_in_idx
            next_in_idx += 1
            extra_inputs.extend(["-i", str(grad_path)])
            rt = fg.next_label("rt")
            rs = fg.next_label("rs")
            rf = fg.next_label("rf")
            rm = fg.next_label("rgm")
            rb = fg.next_label("rb")
            ro = fg.next_label("ro")
            fg.pipe("format=rgba")
            fg.add_raw(
                f"[{fg.cur}]split[{rt}][{rs}];"
                f"[{rs}]crop=iw:{rh}:0:ih-{rh},vflip,format=rgba[{rf}];"
                f"[{g_idx}:v]format=gray[{rm}];"
                f"[{rf}][{rm}]alphamerge[{rb}];"
                f"[{rt}][{rb}]vstack=inputs=2[{ro}]",
                ro,
            )
            cur_h += rh

    # --- 17. Fade In / Fade Out ---
    fcol = to_ffmpeg_color(opts.fade_color)
    if opts.fade_in_sec > 0.01:
        fg.pipe(f"fade=t=in:st=0:d={opts.fade_in_sec:.2f}:color={fcol}")
    if opts.fade_out_sec > 0.01 and eff_dur > opts.fade_out_sec:
        st_out = max(0.0, eff_dur - float(opts.fade_out_sec))
        fg.pipe(f"fade=t=out:st={st_out:.2f}:d={opts.fade_out_sec:.2f}:color={fcol}")

    # --- 18. User Extra -vf ---
    if opts.extra_vf.strip():
        fg.pipe(opts.extra_vf.strip())

    # --- 19. Output Format Encoding ---
    commands: list[list[str]] = []
    parallel_gif_chunks: list[tuple[list[str], Path, float]] = []
    is_seq = fmt.startswith("frames_")
    is_sprite = fmt == "spritesheet"
    common_flags = ["-y", "-hide_banner", "-loglevel", "info" if opts.verbose else "error"]
    if opts.strip_metadata:
        meta_flags = ["-map_metadata", "-1"]
    else:
        meta_flags = []
    extra_cli = parse_extra_args(opts.extra_args)

    if is_seq:
        ext_map = {"frames_png": "png", "frames_jpg": "jpg", "frames_webp": "webp"}
        seq_ext = ext_map.get(fmt, "png")
        pattern = str(output_path / f"frame_%05d.{seq_ext}")
        fg.pipe("format=rgb24" if seq_ext == "jpg" else "format=rgba")
        cmd = [ff, *common_flags, *in_args, *extra_inputs, "-filter_complex", fg.render(), "-map", f"[{fg.cur}]", *meta_flags, *extra_cli, pattern]
        commands.append(cmd)
    elif fmt == "webp":
        fg.pipe("format=yuva420p" if has_alpha_effect else "format=yuv420p")
        cmd = [
            ff, *common_flags, *in_args, *extra_inputs,
            "-filter_complex", fg.render(), "-map", f"[{fg.cur}]",
            "-c:v", "libwebp_anim",
            "-loop", str(max(0, int(opts.loop_count))),
            "-lossless", "1" if opts.webp_lossless else "0",
            "-quality", str(max(1, min(100, int(opts.webp_quality)))),
            "-compression_level", str(max(0, min(6, int(opts.webp_compression)))),
            "-preset", opts.webp_preset or "default",
            *meta_flags, *extra_cli, str(output_path),
        ]
        commands.append(cmd)
    elif fmt == "apng":
        fg.pipe("format=rgba")
        cmd = [
            ff, *common_flags, *in_args, *extra_inputs,
            "-filter_complex", fg.render(), "-map", f"[{fg.cur}]",
            "-f", "apng",
            "-plays", str(max(0, int(opts.loop_count))),
            "-pred", opts.apng_pred or "mixed",
            *meta_flags, *extra_cli, str(output_path),
        ]
        commands.append(cmd)
    elif fmt == "avif":
        fg.pipe("scale=trunc(iw/2)*2:trunc(ih/2)*2,format=yuv420p")
        cmd = [
            ff, *common_flags, *in_args, *extra_inputs,
            "-filter_complex", fg.render(), "-map", f"[{fg.cur}]",
            "-c:v", "libaom-av1",
            "-crf", str(max(0, min(63, int(opts.avif_crf)))),
            "-cpu-used", str(max(0, min(8, int(opts.avif_speed)))),
            "-still-picture", "0",
            "-f", "avif",
            *meta_flags, *extra_cli, str(output_path),
        ]
        commands.append(cmd)
    elif fmt in ("mp4", "webm"):
        fg.pipe("scale=trunc(iw/2)*2:trunc(ih/2)*2,format=yuv420p")
        vcodec = opts.video_codec if fmt == "mp4" else "libvpx-vp9"
        cmd = [
            ff, *common_flags, *in_args, *extra_inputs,
            "-filter_complex", fg.render(), "-map", f"[{fg.cur}]",
        ]
        if not opts.video_mute and is_video and info and info.has_audio:
            cmd.extend(["-map", "0:a?", "-c:a", "aac" if fmt == "mp4" else "libopus"])
        else:
            cmd.append("-an")
        cmd.extend(["-c:v", vcodec, "-crf", str(max(0, min(51, int(opts.video_crf))))])
        if fmt == "webm":
            cmd.extend(["-b:v", "0"])
        else:
            cmd.extend(["-movflags", "+faststart"])
        cmd.extend([*meta_flags, *extra_cli, str(output_path)])
        commands.append(cmd)
    elif is_sprite:
        # Sprite sheet uses intermediate frame extraction dir inside temp_dir, handled by ConvertWorker
        pattern = str((temp_dir or output_path.parent) / "sp_frame_%05d.png")
        fg.pipe("format=rgba")
        cmd = [ff, *common_flags, *in_args, *extra_inputs, "-filter_complex", fg.render(), "-map", f"[{fg.cur}]", pattern]
        commands.append(cmd)
    else:
        # GIF encoding
        loop_val = int(opts.loop_count)
        ffmpeg_loop = "0" if loop_val == 0 else ("-1" if loop_val == 1 else str(loop_val - 1))
        pmode = (opts.palette_mode or "two_pass_full").lower()
        max_col = max(2, min(256, int(opts.max_colors)))
        needs_alpha = has_alpha_effect or (opts.reserve_transparent and (info is None or info.has_alpha))
        res_trans = "1" if needs_alpha else "0"
        pix_fmt_pal = "rgba" if needs_alpha else "rgb24"
        dither = (opts.dither or "bayer").lower()
        pu_opts = [f"dither={dither}"]
        if dither == "bayer":
            pu_opts.append(f"bayer_scale={max(0, min(5, int(opts.bayer_scale)))}")
        if opts.diff_mode == "rectangle":
            pu_opts.append("diff_mode=rectangle")
        if res_trans == "1":
            pu_opts.append(f"alpha_threshold={max(0, min(255, int(opts.alpha_threshold)))}")

        heavy_temporal = (opts.motion_interp != "none") or opts.stabilize

        if pmode == "single_fast":
            fg.pipe("format=rgb24")
            cmd = [
                ff, *common_flags, *in_args, *extra_inputs,
                "-filter_complex", fg.render(), "-map", f"[{fg.cur}]",
                "-loop", ffmpeg_loop, *meta_flags, *extra_cli, str(output_path),
            ]
            commands.append(cmd)
        elif pmode in ("two_pass_full", "two_pass_diff", "two_pass_disk") and temp_dir is not None and not heavy_temporal:
            stats_mode = "diff" if pmode == "two_pass_diff" else "full"
            pal_file = temp_dir / "palette.png"
            fg_pass1 = FilterGraphBuilder("0:v")
            if fg.chains:
                fg_pass1.chains = list(fg.chains)
                fg_pass1.cur = fg.cur
            if (
                stats_mode == "full"
                and (is_video or (info is not None and info.frame_count > 30))
                and src_fps > 15
                and opts.drop_nth_frame == 0
                and opts.playback_mode == "normal"
            ):
                fg_pass1.pipe("fps=12")
            fg_pass1.pipe(
                f"scale='min(480,iw)':-1:flags=fast_bilinear,format={pix_fmt_pal},"
                f"palettegen=max_colors={max_col}:reserve_transparent={res_trans}:stats_mode={stats_mode}"
            )
            cmd1 = [
                ff, *common_flags, *in_args, *extra_inputs,
                "-filter_complex", fg_pass1.render(), "-map", f"[{fg_pass1.cur}]", str(pal_file),
            ]
            commands.append(cmd1)

            pal_in_idx = next_in_idx
            fg.pipe(pix_fmt_pal if pix_fmt_pal.startswith("format=") else f"format={pix_fmt_pal}")
            pout = fg.next_label("gout")
            fg.add_raw(f"[{fg.cur}][{pal_in_idx}:v]paletteuse={':'.join(pu_opts)}[{pout}]", pout)
            rendered_fg = fg.render()
            cmd2 = [
                ff, *common_flags, *in_args, *extra_inputs, "-i", str(pal_file),
                "-filter_complex", rendered_fg, "-map", f"[{fg.cur}]",
                "-loop", ffmpeg_loop, *meta_flags, *extra_cli, str(output_path),
            ]
            commands.append(cmd2)

            input_span = clip_dur if clip_dur > 0.0 else max(0.0, src_dur - start_sec)
            can_parallel = (
                is_video
                and eff_dur >= 2.5
                and input_span >= 2.5
                and (os.cpu_count() or 1) >= 4
                and pb == "normal"
                and opts.motion_interp == "none"
                and not opts.stabilize
                and not opts.dedup_frames
                and opts.drop_nth_frame < 2
                and opts.fade_in_sec <= 0.0
                and opts.fade_out_sec <= 0.0
                and not opts.overlay_enabled
                and not opts.subtitle_file
                and opts.text_end_sec <= opts.text_start_sec
                and opts.censor_end_sec <= opts.censor_start_sec
                and not (opts.extra_vf or "").strip()
                and not (opts.extra_args or "").strip()
            )
            if can_parallel:
                n_chunks = min(max(2, (os.cpu_count() or 4) // 2), 8, max(2, int(input_span // 2.0)))
                if n_chunks >= 2:
                    seg_in_dur = input_span / n_chunks
                    has_end_trim = bool(
                        clip_dur > 0.0
                        and (opts.trim_enabled or opts.max_duration_sec > 0 or opts.skip_end_frames > 0)
                    )
                    for i in range(n_chunks):
                        seg_start = start_sec + i * seg_in_dur
                        c_in: list[str] = []
                        if used_hwaccel and opts.hwaccel and opts.hwaccel != "none":
                            c_in.extend(["-hwaccel", opts.hwaccel])
                        if seg_start > 0.0:
                            c_in.extend(["-ss", f"{seg_start:.6f}"])
                        if i < n_chunks - 1 or has_end_trim:
                            c_in.extend(["-t", f"{seg_in_dur:.6f}"])
                        c_in.extend(["-i", str(source_path)])
                        chunk_out = temp_dir / f"chunk_{i:02d}.gif"
                        chunk_cmd = [
                            ff, *common_flags, *c_in, *extra_inputs, "-i", str(pal_file),
                            "-filter_complex", rendered_fg, "-map", f"[{fg.cur}]",
                            "-loop", ffmpeg_loop, *meta_flags, *extra_cli, str(chunk_out),
                        ]
                        chunk_dur = max(0.1, seg_in_dur / (spd / 100.0))
                        parallel_gif_chunks.append((chunk_cmd, chunk_out, chunk_dur))
        else:
            stats_mode = "diff" if pmode == "two_pass_diff" else ("single" if pmode == "per_frame" else "full")
            if pmode == "per_frame":
                pu_opts.append("new=1")
            fg.pipe(f"format={pix_fmt_pal}")
            s0 = fg.next_label("s")
            s1 = fg.next_label("s")
            pal = fg.next_label("pal")
            gout = fg.next_label("gout")
            pal_scale = "scale='min(480,iw)':-1:flags=fast_bilinear," if pmode != "per_frame" else ""
            fg.add_raw(
                f"[{fg.cur}]split[{s0}][{s1}];"
                f"[{s0}]{pal_scale}palettegen=max_colors={max_col}:reserve_transparent={res_trans}:stats_mode={stats_mode}[{pal}];"
                f"[{s1}][{pal}]paletteuse={':'.join(pu_opts)}[{gout}]",
                gout,
            )
            cmd = [
                ff, *common_flags, *in_args, *extra_inputs,
                "-filter_complex", fg.render(), "-map", f"[{fg.cur}]",
                "-loop", ffmpeg_loop, *meta_flags, *extra_cli, str(output_path),
            ]
            commands.append(cmd)

    has_gifsicle = bool(gifsicle_exe or resolve_gifsicle_executable(opts.gifsicle_path))
    needs_gifsicle = fmt == "gif" and has_gifsicle and (opts.lossy_level > 0 or opts.gifsicle_opt_level > 0)
    needs_pillow_post = fmt == "gif" and (opts.end_pause_ms > 0 or (opts.lossy_level > 0 and not has_gifsicle))
    preview_str = "\n".join(format_command_preview(c) for c in commands)

    return ConversionPlan(
        commands=commands,
        expected_duration_sec=max(0.1, eff_dur),
        temp_dir=temp_dir,
        output_path=output_path,
        preview_command=preview_str,
        needs_pillow_post=needs_pillow_post,
        needs_gifsicle=needs_gifsicle,
        is_image_sequence=is_seq,
        is_spritesheet=is_sprite,
        used_hwaccel=used_hwaccel,
        parallel_gif_chunks=parallel_gif_chunks,
    )


def parse_ffmpeg_progress(line: str, expected_duration: float) -> tuple[float | None, str]:
    """Parse key=value lines from `ffmpeg -progress pipe:1`. Returns (pct_0_100, speed)."""
    s = line.strip()
    if "=" not in s:
        return None, ""
    k, v = s.split("=", 1)
    k = k.strip()
    v = v.strip()
    if k == "out_time_us":
        try:
            sec = int(v) / 1_000_000.0
            if expected_duration > 0:
                pct = max(0.0, min(99.5, (sec / expected_duration) * 100.0))
                return pct, ""
        except ValueError:
            pass
    elif k == "speed":
        return None, v
    elif k == "progress" and v == "end":
        return 100.0, ""
    return None, ""
