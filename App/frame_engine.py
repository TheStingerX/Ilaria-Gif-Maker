"""Pillow & FFmpeg frame manipulation, GIF Maker, sprite sheets, and media combiner."""
from __future__ import annotations

import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time
import zipfile

from PIL import Image, ImageDraw, ImageSequence

from models import (
    ARCHIVE_EXTENSIONS,
    ConversionResult,
    FrameItem,
    STATIC_IMAGE_EXTENSIONS,
)

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_NATURAL_SPLIT_RE = re.compile(r"(\d+)")


def _natural_key(text: str) -> list[object]:
    parts = _NATURAL_SPLIT_RE.split(text.lower())
    return [int(p) if p.isdigit() else p for p in parts]


def _hex_to_rgba(hex_color: str, alpha: int = 255) -> tuple[int, int, int, int]:
    s = (hex_color or "#000000").strip().lstrip("#")
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    if len(s) != 6:
        return (0, 0, 0, alpha)
    try:
        return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16), alpha)
    except ValueError:
        return (0, 0, 0, alpha)


def _make_thumb_bytes(img: Image.Image, max_dim: int = 128) -> bytes:
    im = img.convert("RGBA")
    im.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return buf.getvalue()


def create_rounded_mask_png(
    w: int,
    h: int,
    radius_px: int,
    circle: bool,
    out_path: Path,
) -> Path:
    """Create an anti-aliased grayscale mask PNG (white=keep, black=transparent)."""
    w = max(2, int(w))
    h = max(2, int(h))
    ss = 4
    sw, sh = w * ss, h * ss
    mask = Image.new("L", (sw, sh), 0)
    draw = ImageDraw.Draw(mask)
    if circle:
        draw.ellipse((0, 0, sw - 1, sh - 1), fill=255)
    else:
        r = max(0, min(int(radius_px) * ss, min(sw, sh) // 2))
        draw.rounded_rectangle((0, 0, sw - 1, sh - 1), radius=r, fill=255)
    final = mask.resize((w, h), Image.Resampling.LANCZOS)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    final.save(out_path, format="PNG")
    return out_path


def create_reflection_gradient_png(w: int, h: int, out_path: Path) -> Path:
    """Create a vertical fade grayscale gradient mask (top ~150 -> bottom 0) for reflections."""
    w = max(2, int(w))
    h = max(2, int(h))
    grad = Image.new("L", (w, h), 0)
    px = grad.load()
    for y in range(h):
        frac = 1.0 - (y / max(1, h - 1))
        val = int(max(0, min(255, round(155.0 * (frac ** 1.35)))))
        for x in range(w):
            px[x, y] = val
    out_path.parent.mkdir(parents=True, exist_ok=True)
    grad.save(out_path, format="PNG")
    return out_path


def apply_pillow_gif_postprocess(
    gif_path: Path,
    *,
    end_pause_ms: int = 0,
    loop_count: int = 0,
    lossy_level: int = 0,
    max_colors: int = 256,
) -> None:
    """Apply final-frame pause, loop override, or Pillow color quantization fallback atomically."""
    if not gif_path.is_file():
        return
    if end_pause_ms <= 0 and lossy_level <= 0:
        return

    with Image.open(gif_path) as im:
        frames: list[Image.Image] = []
        durations: list[int] = []
        disposals: list[int] = []
        for idx, frm in enumerate(ImageSequence.Iterator(im)):
            dur = int(frm.info.get("duration", 100) or 100)
            disp = int(frm.info.get("disposal", 2) or 2)
            rgba = frm.convert("RGBA")
            if lossy_level > 0:
                colors = max(16, min(max_colors, int(max_colors - lossy_level * 0.85)))
                q = rgba.quantize(colors=colors, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.FLOYDSTEINBERG)
                frames.append(q)
            else:
                frames.append(rgba)
            durations.append(max(20, dur))
            disposals.append(disp)

    if not frames:
        return
    if end_pause_ms > 0:
        durations[-1] = durations[-1] + int(end_pause_ms)

    tmp_out = gif_path.with_suffix(".tmp.gif")
    save_kwargs = {
        "save_all": True,
        "append_images": frames[1:],
        "duration": durations,
        "loop": max(0, int(loop_count)),
        "optimize": True,
        "disposal": disposals[0] if len(set(disposals)) == 1 else disposals,
    }
    frames[0].save(tmp_out, format="GIF", **save_kwargs)
    os.replace(tmp_out, gif_path)


def extract_all_frames(
    source_path: Path,
    out_dir: Path,
    ffmpeg_exe: str = "",
    max_frames: int = 400,
    fps: float = 0.0,
) -> list[FrameItem]:
    """Extract individual frames (preserving per-frame delays for animated images)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    ext = source_path.suffix.lower()
    items: list[FrameItem] = []

    if ext in {".gif", ".webp", ".apng"} and fps <= 0.0:
        try:
            with Image.open(source_path) as im:
                for idx, frm in enumerate(ImageSequence.Iterator(im)):
                    if idx >= max_frames:
                        break
                    rgba = frm.convert("RGBA")
                    delay = int(frm.info.get("duration", 100) or 100)
                    delay = max(10, delay)
                    frame_path = out_dir / f"frame_{idx + 1:05d}.png"
                    rgba.save(frame_path, format="PNG")
                    items.append(
                        FrameItem(
                            uid=idx + 1,
                            path=str(frame_path),
                            source_name=f"{source_path.stem} #{idx + 1}",
                            width=rgba.width,
                            height=rgba.height,
                            delay_ms=delay,
                            enabled=True,
                            thumb_bytes=_make_thumb_bytes(rgba),
                        )
                    )
            if items:
                return items
        except Exception:
            items.clear()

    if not ffmpeg_exe:
        raise RuntimeError("FFmpeg is required to extract frames from video files.")

    vf_parts = []
    target_fps = fps if fps > 0.0 else 15.0
    if ext not in STATIC_IMAGE_EXTENSIONS:
        vf_parts.append(f"fps={target_fps:.3f}")
    pattern = out_dir / "frame_%05d.png"
    cmd = [ffmpeg_exe, "-y", "-hide_banner", "-loglevel", "error", "-i", str(source_path)]
    if vf_parts:
        cmd.extend(["-vf", ",".join(vf_parts)])
    cmd.extend(["-frames:v", str(max_frames), str(pattern)])
    res = subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=_NO_WINDOW,
        timeout=120,
    )
    if res.returncode != 0:
        raise RuntimeError(res.stderr.strip() or "FFmpeg frame extraction failed.")

    delay_ms = max(10, int(round(1000.0 / target_fps))) if ext not in STATIC_IMAGE_EXTENSIONS else 100
    extracted = sorted(out_dir.glob("frame_*.png"), key=lambda p: _natural_key(p.name))
    for idx, p in enumerate(extracted):
        with Image.open(p) as fim:
            w, h = fim.size
            thumb = _make_thumb_bytes(fim)
        items.append(
            FrameItem(
                uid=idx + 1,
                path=str(p),
                source_name=p.name,
                width=w,
                height=h,
                delay_ms=delay_ms,
                enabled=True,
                thumb_bytes=thumb,
            )
        )
    return items


def load_images_or_zip_as_frames(
    paths: list[Path],
    work_dir: Path,
    default_delay_ms: int = 100,
    start_uid: int = 1,
) -> list[FrameItem]:
    """Load static images, animated GIF/WebP/APNG files, or .zip archives into FrameItem objects."""
    work_dir.mkdir(parents=True, exist_ok=True)
    items: list[FrameItem] = []
    uid = start_uid

    def _append_image_file(img_path: Path, display_prefix: str = "") -> None:
        nonlocal uid
        ext = img_path.suffix.lower()
        if ext in {".gif", ".webp", ".apng"}:
            with Image.open(img_path) as im:
                n_frames = getattr(im, "n_frames", 1)
                if n_frames > 1:
                    for fidx, frm in enumerate(ImageSequence.Iterator(im)):
                        rgba = frm.convert("RGBA")
                        dur = max(10, int(frm.info.get("duration", default_delay_ms) or default_delay_ms))
                        out_p = work_dir / f"imp_{uid:06d}.png"
                        rgba.save(out_p, format="PNG")
                        items.append(
                            FrameItem(
                                uid=uid,
                                path=str(out_p),
                                source_name=f"{img_path.stem} #{fidx + 1}",
                                width=rgba.width,
                                height=rgba.height,
                                delay_ms=dur,
                                enabled=True,
                                thumb_bytes=_make_thumb_bytes(rgba),
                            )
                        )
                        uid += 1
                    return
        with Image.open(img_path) as im:
            rgba = im.convert("RGBA")
            out_p = work_dir / f"imp_{uid:06d}.png"
            rgba.save(out_p, format="PNG")
            items.append(
                FrameItem(
                    uid=uid,
                    path=str(out_p),
                    source_name=display_prefix or img_path.name,
                    width=rgba.width,
                    height=rgba.height,
                    delay_ms=max(10, int(default_delay_ms)),
                    enabled=True,
                    thumb_bytes=_make_thumb_bytes(rgba),
                )
            )
            uid += 1

    sorted_paths = sorted(paths, key=lambda p: _natural_key(p.name))
    for p in sorted_paths:
        if not p.is_file():
            continue
        ext = p.suffix.lower()
        if ext in ARCHIVE_EXTENSIONS:
            extract_dir = work_dir / f"zip_{uid}"
            extract_dir.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(p, "r") as zf:
                members = sorted(
                    [
                        m
                        for m in zf.namelist()
                        if not m.endswith("/") and Path(m).suffix.lower() in (STATIC_IMAGE_EXTENSIONS | {".gif", ".webp", ".apng"})
                    ],
                    key=_natural_key,
                )
                for member in members:
                    safe_name = Path(member).name
                    if not safe_name:
                        continue
                    target = extract_dir / f"{uid:05d}_{safe_name}"
                    with zf.open(member) as src, open(target, "wb") as dst:
                        shutil.copyfileobj(src, dst)
                    _append_image_file(target, display_prefix=safe_name)
        elif ext in STATIC_IMAGE_EXTENSIONS or ext in {".gif", ".webp", ".apng"}:
            _append_image_file(p)
    return items


def _fit_to_canvas(img: Image.Image, target_w: int, target_h: int, mode: str, bg_rgba: tuple[int, int, int, int]) -> Image.Image:
    if img.width == target_w and img.height == target_h:
        return img
    if mode == "stretch":
        return img.resize((target_w, target_h), Image.Resampling.LANCZOS)
    if mode == "cover":
        scale = max(target_w / img.width, target_h / img.height)
        nw = max(1, int(round(img.width * scale)))
        nh = max(1, int(round(img.height * scale)))
        resized = img.resize((nw, nh), Image.Resampling.LANCZOS)
        left = max(0, (nw - target_w) // 2)
        top = max(0, (nh - target_h) // 2)
        return resized.crop((left, top, left + target_w, top + target_h))
    # Default: pad / center without clipping
    canvas = Image.new("RGBA", (target_w, target_h), bg_rgba)
    scale = min(1.0, min(target_w / img.width, target_h / img.height)) if (img.width > target_w or img.height > target_h) else 1.0
    if scale < 1.0:
        nw = max(1, int(round(img.width * scale)))
        nh = max(1, int(round(img.height * scale)))
        fitted = img.resize((nw, nh), Image.Resampling.LANCZOS)
    else:
        fitted = img
    x = (target_w - fitted.width) // 2
    y = (target_h - fitted.height) // 2
    canvas.paste(fitted, (x, y), fitted)
    return canvas


def build_animation_from_frames(
    frames: list[FrameItem],
    output_path: Path,
    *,
    output_format: str = "gif",
    canvas_mode: str = "largest",
    bg_color: str = "#000000",
    transparent: bool = True,
    loop_count: int = 0,
    dont_stack: bool = False,
    crossfade_frames: int = 0,
    drop_nth: int = 0,
    drop_preserve_timing: bool = True,
    playback_mode: str = "normal",
    max_colors: int = 256,
    dither: bool = True,
    webp_quality: int = 80,
    ffmpeg_exe: str = "",
) -> ConversionResult:
    """Assemble FrameItem sequence into GIF, WebP, APNG, or MP4 with full Ezgif GIF Maker features."""
    t0 = time.monotonic()
    active = [f for f in frames if f.enabled and Path(f.path).is_file()]
    if not active:
        return ConversionResult(
            source_path="",
            output_path=str(output_path),
            success=False,
            error="No enabled frames to build.",
        )

    # Drop every Nth frame (with optional timing preservation)
    if drop_nth >= 2 and len(active) > 1:
        kept: list[tuple[FrameItem, int]] = []
        carried_ms = 0
        for idx, item in enumerate(active):
            dur = max(10, int(item.delay_ms))
            if (idx + 1) % drop_nth == 0:
                if drop_preserve_timing:
                    if kept:
                        prev_item, prev_dur = kept[-1]
                        kept[-1] = (prev_item, prev_dur + dur)
                    else:
                        carried_ms += dur
            else:
                kept.append((item, dur + carried_ms))
                carried_ms = 0
        working = [(it, d) for it, d in kept]
    else:
        working = [(it, max(10, int(it.delay_ms))) for it in active]

    if not working:
        working = [(active[0], max(10, int(active[0].delay_ms)))]

    # Playback modes
    if playback_mode == "reverse":
        working = list(reversed(working))
    elif playback_mode == "boomerang" and len(working) > 1:
        mid = list(reversed(working[:-1]))
        working = working + mid[1:] if len(working) > 2 else working + list(reversed(working))
    elif playback_mode == "reverse_boomerang" and len(working) > 1:
        rev = list(reversed(working))
        working = rev + working[1:]

    loaded_imgs: list[tuple[Image.Image, int]] = []
    max_w, max_h = 0, 0
    first_w, first_h = 0, 0
    for idx, (item, dur) in enumerate(working):
        with Image.open(item.path) as im:
            rgba = im.convert("RGBA")
        if idx == 0:
            first_w, first_h = rgba.size
        max_w = max(max_w, rgba.width)
        max_h = max(max_h, rgba.height)
        loaded_imgs.append((rgba, dur))

    if canvas_mode == "first":
        target_w, target_h = first_w, first_h
        fit_mode = "pad"
    elif canvas_mode in ("stretch", "cover"):
        target_w, target_h = max_w, max_h
        fit_mode = canvas_mode
    else:
        target_w, target_h = max_w, max_h
        fit_mode = "pad"

    bg_rgba = _hex_to_rgba(bg_color, 0 if transparent else 255)
    aligned: list[tuple[Image.Image, int]] = [
        (_fit_to_canvas(im, target_w, target_h, fit_mode, bg_rgba), dur)
        for im, dur in loaded_imgs
    ]

    # Crossfade interpolation between adjacent frames
    if crossfade_frames > 0 and len(aligned) > 1:
        blended: list[tuple[Image.Image, int]] = []
        steps = int(crossfade_frames)
        sub_dur = max(20, int(round(aligned[0][1] / (steps + 1))))
        for idx, (img_a, dur_a) in enumerate(aligned):
            blended.append((img_a, max(20, dur_a // 2 if steps > 0 else dur_a)))
            if idx + 1 < len(aligned):
                img_b = aligned[idx + 1][0]
                for s in range(1, steps + 1):
                    alpha = s / (steps + 1)
                    blended.append((Image.blend(img_a, img_b, alpha), sub_dur))
        aligned = blended

    output_path.parent.mkdir(parents=True, exist_ok=True)
    fmt = (output_format or "gif").lower()

    try:
        if fmt == "mp4":
            if not ffmpeg_exe:
                raise RuntimeError("FFmpeg is required to encode MP4 from frames.")
            even_w = max(2, (target_w // 2) * 2)
            even_h = max(2, (target_h // 2) * 2)
            with tempfile.TemporaryDirectory(prefix="ilaria_mk_") as td:
                td_p = Path(td)
                list_file = td_p / "concat.txt"
                lines: list[str] = []
                last_p: Path | None = None
                for idx, (im, dur) in enumerate(aligned):
                    fp = td_p / f"f_{idx:05d}.png"
                    if not transparent:
                        bg = Image.new("RGBA", im.size, _hex_to_rgba(bg_color, 255))
                        bg.paste(im, (0, 0), im)
                        bg.convert("RGB").save(fp, format="PNG")
                    else:
                        im.save(fp, format="PNG")
                    esc = str(fp).replace("\\", "/").replace("'", "'\\''")
                    lines.append(f"file '{esc}'")
                    lines.append(f"duration {dur / 1000.0:.4f}")
                    last_p = fp
                if last_p is not None:
                    esc = str(last_p).replace("\\", "/").replace("'", "'\\''")
                    lines.append(f"file '{esc}'")
                list_file.write_text("\n".join(lines), encoding="utf-8")
                cmd = [
                    ffmpeg_exe, "-y", "-hide_banner", "-loglevel", "error",
                    "-f", "concat", "-safe", "0", "-i", str(list_file),
                    "-vf", f"scale={even_w}:{even_h}:flags=lanczos,format=yuv420p",
                    "-c:v", "libx264", "-crf", "20", "-movflags", "+faststart",
                    str(output_path),
                ]
                res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, creationflags=_NO_WINDOW, timeout=180)
                if res.returncode != 0:
                    raise RuntimeError(res.stderr.strip() or "FFmpeg MP4 mux failed.")
        elif fmt == "webp":
            pil_frames = [im for im, _ in aligned]
            durations = [d for _, d in aligned]
            pil_frames[0].save(
                output_path,
                format="WEBP",
                save_all=True,
                append_images=pil_frames[1:],
                duration=durations,
                loop=max(0, int(loop_count)),
                quality=max(1, min(100, int(webp_quality))),
                method=4,
            )
        elif fmt == "apng":
            pil_frames = [im for im, _ in aligned]
            durations = [d for _, d in aligned]
            pil_frames[0].save(
                output_path,
                format="PNG",
                save_all=True,
                append_images=pil_frames[1:],
                duration=durations,
                loop=max(0, int(loop_count)),
                disposal=1 if dont_stack else 0,
            )
        else:
            # High-quality GIF via FFmpeg palettegen when ffmpeg is present and no per-frame custom variance is needed,
            # or Pillow directly when per-frame disposal/delays vary (or always Pillow with clean quantization).
            pil_frames: list[Image.Image] = []
            durations = [d for _, d in aligned]
            dither_mode = Image.Dither.FLOYDSTEINBERG if dither else Image.Dither.NONE
            colors = max(2, min(256, int(max_colors)))
            for im, _ in aligned:
                if transparent:
                    # Preserve alpha channel cleanly through Pillow GIF encoder
                    alpha = im.getchannel("A")
                    rgb = im.convert("RGB").quantize(colors=max(2, colors - 1), method=Image.Quantize.MEDIANCUT, dither=dither_mode)
                    # Pillow saves RGBA frames cleanly with disposal & transparency when passed RGBA or P with transparency
                    pil_frames.append(im)
                else:
                    bg = Image.new("RGBA", im.size, _hex_to_rgba(bg_color, 255))
                    bg.paste(im, (0, 0), im)
                    pil_frames.append(bg.convert("RGB").quantize(colors=colors, method=Image.Quantize.MEDIANCUT, dither=dither_mode))

            disposal_val = 2 if dont_stack else 0
            pil_frames[0].save(
                output_path,
                format="GIF",
                save_all=True,
                append_images=pil_frames[1:],
                duration=durations,
                loop=max(0, int(loop_count)),
                optimize=True,
                disposal=disposal_val,
            )
    except Exception as exc:
        return ConversionResult(
            source_path="",
            output_path=str(output_path),
            success=False,
            error=str(exc),
            elapsed_sec=time.monotonic() - t0,
        )

    out_bytes = output_path.stat().st_size if output_path.is_file() else 0
    return ConversionResult(
        source_path="Frame Studio",
        output_path=str(output_path),
        success=True,
        input_bytes=sum(Path(f.path).stat().st_size for f in active if Path(f.path).is_file()),
        output_bytes=out_bytes,
        elapsed_sec=time.monotonic() - t0,
        output_width=target_w,
        output_height=target_h,
        output_frames=len(aligned),
        output_format=fmt,
    )


def export_frames(
    frames: list[FrameItem],
    target: Path,
    *,
    img_format: str = "png",
    as_zip: bool = False,
) -> Path:
    """Export enabled frames to a directory or a ZIP archive."""
    active = [f for f in frames if f.enabled and Path(f.path).is_file()]
    if not active:
        raise ValueError("No enabled frames to export.")
    fmt = img_format.lower().strip(".")
    if fmt == "jpg":
        fmt = "jpeg"

    if as_zip:
        target.parent.mkdir(parents=True, exist_ok=True)
        ext = "jpg" if fmt == "jpeg" else fmt
        with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for idx, item in enumerate(active, start=1):
                with Image.open(item.path) as im:
                    buf = io.BytesIO()
                    out_im = im.convert("RGB") if fmt == "jpeg" else im.convert("RGBA")
                    out_im.save(buf, format=fmt.upper())
                    zf.writestr(f"frame_{idx:04d}.{ext}", buf.getvalue())
        return target

    target.mkdir(parents=True, exist_ok=True)
    ext = "jpg" if fmt == "jpeg" else fmt
    for idx, item in enumerate(active, start=1):
        with Image.open(item.path) as im:
            out_im = im.convert("RGB") if fmt == "jpeg" else im.convert("RGBA")
            out_im.save(target / f"frame_{idx:04d}.{ext}", format=fmt.upper())
    return target


def build_sprite_sheet(
    frames: list[FrameItem],
    output_path: Path,
    *,
    cols: int = 5,
    padding: int = 0,
    bg_color: str = "#000000",
    transparent: bool = True,
    export_json: bool = True,
) -> tuple[Path, Path | None]:
    """Arrange frames into a grid sprite sheet PNG + optional JSON frame map."""
    active = [f for f in frames if f.enabled and Path(f.path).is_file()]
    if not active:
        raise ValueError("No frames available to build sprite sheet.")

    imgs: list[tuple[Image.Image, int]] = []
    cell_w, cell_h = 0, 0
    for f in active:
        with Image.open(f.path) as im:
            rgba = im.convert("RGBA")
        cell_w = max(cell_w, rgba.width)
        cell_h = max(cell_h, rgba.height)
        imgs.append((rgba, f.delay_ms))

    cols = max(1, min(len(imgs), int(cols)))
    rows = (len(imgs) + cols - 1) // cols
    pad = max(0, int(padding))
    sheet_w = cols * cell_w + max(0, cols - 1) * pad
    sheet_h = rows * cell_h + max(0, rows - 1) * pad

    fill = _hex_to_rgba(bg_color, 0 if transparent else 255)
    sheet = Image.new("RGBA", (sheet_w, sheet_h), fill)

    meta_frames = []
    for idx, (im, dur) in enumerate(imgs):
        r, c = divmod(idx, cols)
        x = c * (cell_w + pad) + (cell_w - im.width) // 2
        y = r * (cell_h + pad) + (cell_h - im.height) // 2
        sheet.paste(im, (x, y), im)
        meta_frames.append({
            "index": idx,
            "row": r,
            "col": c,
            "x": c * (cell_w + pad),
            "y": r * (cell_h + pad),
            "w": cell_w,
            "h": cell_h,
            "delay_ms": dur,
        })

    output_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(output_path, format="PNG")

    json_path: Path | None = None
    if export_json:
        json_path = output_path.with_suffix(".json")
        payload = {
            "sheet": output_path.name,
            "width": sheet_w,
            "height": sheet_h,
            "columns": cols,
            "rows": rows,
            "cell_width": cell_w,
            "cell_height": cell_h,
            "padding": pad,
            "frame_count": len(imgs),
            "frames": meta_frames,
        }
        json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return output_path, json_path


def cut_sprite_sheet(
    image_path: Path,
    out_dir: Path,
    *,
    mode: str = "grid",
    cols: int = 4,
    rows: int = 4,
    tile_w: int = 64,
    tile_h: int = 64,
    margin: int = 0,
    spacing: int = 0,
    max_frames: int = 0,
    delay_ms: int = 100,
) -> list[FrameItem]:
    """Slice a sprite sheet into individual FrameItem images."""
    if not image_path.is_file():
        raise FileNotFoundError(f"Sprite sheet not found: {image_path}")
    out_dir.mkdir(parents=True, exist_ok=True)

    with Image.open(image_path) as im:
        sheet = im.convert("RGBA")

    sw, sh = sheet.size
    m = max(0, int(margin))
    sp = max(0, int(spacing))

    if mode == "grid":
        c = max(1, int(cols))
        r = max(1, int(rows))
        tw = max(1, (sw - 2 * m - max(0, c - 1) * sp) // c)
        th = max(1, (sh - 2 * m - max(0, r - 1) * sp) // r)
    else:
        tw = max(1, int(tile_w))
        th = max(1, int(tile_h))
        c = max(1, (sw - 2 * m + sp) // (tw + sp))
        r = max(1, (sh - 2 * m + sp) // (th + sp))

    items: list[FrameItem] = []
    uid = 1
    for row_i in range(r):
        for col_i in range(c):
            if max_frames > 0 and len(items) >= max_frames:
                break
            x = m + col_i * (tw + sp)
            y = m + row_i * (th + sp)
            if x + tw > sw or y + th > sh:
                continue
            tile = sheet.crop((x, y, x + tw, y + th))
            tile_path = out_dir / f"tile_{uid:04d}.png"
            tile.save(tile_path, format="PNG")
            items.append(
                FrameItem(
                    uid=uid,
                    path=str(tile_path),
                    source_name=f"{image_path.stem} [{row_i + 1},{col_i + 1}]",
                    width=tw,
                    height=th,
                    delay_ms=max(10, int(delay_ms)),
                    enabled=True,
                    thumb_bytes=_make_thumb_bytes(tile),
                )
            )
            uid += 1
        if max_frames > 0 and len(items) >= max_frames:
            break
    return items


def combine_media_files(
    paths: list[Path],
    output_path: Path,
    *,
    layout: str = "concat",
    target_width: int = 640,
    target_fps: float = 15.0,
    output_format: str = "gif",
    ffmpeg_exe: str = "",
) -> ConversionResult:
    """Combine multiple videos/GIFs sequentially or side-by-side (hstack, vstack, grid2x2)."""
    t0 = time.monotonic()
    valid = [p for p in paths if p.is_file()]
    if len(valid) < 2:
        return ConversionResult(
            source_path="",
            output_path=str(output_path),
            success=False,
            error="Select at least 2 media files in the queue to combine.",
        )
    if not ffmpeg_exe:
        return ConversionResult(
            source_path="",
            output_path=str(output_path),
            success=False,
            error="FFmpeg executable not found.",
        )

    w = max(64, (int(target_width) // 2) * 2)
    fps = max(1.0, float(target_fps))
    fmt = (output_format or "gif").lower()
    output_path.parent.mkdir(parents=True, exist_ok=True)

    inputs: list[str] = []
    norm_chains: list[str] = []

    if layout == "grid2x2":
        use_paths = valid[:4]
        while len(use_paths) < 4:
            use_paths.append(valid[-1])
    else:
        use_paths = valid

    for idx, p in enumerate(use_paths):
        inputs.extend(["-i", str(p)])
        if layout == "concat":
            norm_chains.append(
                f"[{idx}:v]fps={fps:.3f},scale={w}:{w}:force_original_aspect_ratio=decrease:flags=lanczos,"
                f"pad={w}:{w}:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1,format=rgba[v{idx}]"
            )
        else:
            norm_chains.append(
                f"[{idx}:v]fps={fps:.3f},scale={w}:-2:flags=lanczos,setsar=1,format=rgba[v{idx}]"
            )

    if layout == "concat":
        concat_in = "".join(f"[v{i}]" for i in range(len(use_paths)))
        norm_chains.append(f"{concat_in}concat=n={len(use_paths)}:v=1:a=0[comb]")
    elif layout == "hstack":
        # Normalize height across inputs via scale2ref against first or fixed 16:9 height
        # Using uniform hstack after forcing matching height via pad/scale
        tile_h = max(64, (int(round(w * 9 / 16)) // 2) * 2)
        norm_chains = []
        for idx in range(len(use_paths)):
            norm_chains.append(
                f"[{idx}:v]fps={fps:.3f},scale={w}:{tile_h}:force_original_aspect_ratio=decrease:flags=lanczos,"
                f"pad={w}:{tile_h}:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1,format=rgba[v{idx}]"
            )
        stack_in = "".join(f"[v{i}]" for i in range(len(use_paths)))
        norm_chains.append(f"{stack_in}hstack=inputs={len(use_paths)}:shortest=1[comb]")
    elif layout == "vstack":
        stack_in = "".join(f"[v{i}]" for i in range(len(use_paths)))
        norm_chains.append(f"{stack_in}vstack=inputs={len(use_paths)}:shortest=1[comb]")
    elif layout == "grid2x2":
        tile_h = max(64, (int(round(w * 9 / 16)) // 2) * 2)
        norm_chains = []
        for idx in range(4):
            norm_chains.append(
                f"[{idx}:v]fps={fps:.3f},scale={w}:{tile_h}:force_original_aspect_ratio=decrease:flags=lanczos,"
                f"pad={w}:{tile_h}:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1,format=rgba[v{idx}]"
            )
        norm_chains.append("[v0][v1]hstack=inputs=2:shortest=1[top]")
        norm_chains.append("[v2][v3]hstack=inputs=2:shortest=1[bot]")
        norm_chains.append("[top][bot]vstack=inputs=2:shortest=1[comb]")

    if fmt == "gif":
        norm_chains.append("[comb]split[p0][p1];[p0]palettegen=max_colors=256:stats_mode=full[pal];[p1][pal]paletteuse=dither=sierra2_4a:diff_mode=rectangle[out]")
        out_args = ["-map", "[out]", "-loop", "0", str(output_path)]
    elif fmt == "webp":
        norm_chains.append("[comb]format=yuva420p[out]")
        out_args = ["-map", "[out]", "-c:v", "libwebp_anim", "-loop", "0", "-quality", "82", str(output_path)]
    elif fmt == "apng":
        norm_chains.append("[comb]format=rgba[out]")
        out_args = ["-map", "[out]", "-f", "apng", "-plays", "0", str(output_path)]
    else:
        norm_chains.append("[comb]scale=trunc(iw/2)*2:trunc(ih/2)*2,format=yuv420p[out]")
        out_args = ["-map", "[out]", "-c:v", "libx264", "-crf", "21", "-movflags", "+faststart", "-an", str(output_path)]

    cmd = [
        ffmpeg_exe, "-y", "-hide_banner", "-loglevel", "error",
        *inputs,
        "-filter_complex", ";".join(norm_chains),
        *out_args,
    ]
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", creationflags=_NO_WINDOW, timeout=300)
    if res.returncode != 0:
        return ConversionResult(
            source_path=str(valid[0]),
            output_path=str(output_path),
            success=False,
            error=res.stderr.strip() or "FFmpeg combine failed.",
            elapsed_sec=time.monotonic() - t0,
        )

    return ConversionResult(
        source_path=f"{len(valid)} combined files",
        output_path=str(output_path),
        success=True,
        input_bytes=sum(p.stat().st_size for p in valid),
        output_bytes=output_path.stat().st_size if output_path.is_file() else 0,
        elapsed_sec=time.monotonic() - t0,
        output_format=fmt,
    )
