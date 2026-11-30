# Ilaria Gif Maker

Ilaria Gif Maker is a fast Windows desktop studio for instant drag-and-drop **Video-to-GIF** conversion, dedicated **GIF Compression**, and full animated image editing — built in the **Ilaria AI** dark-lavender UI with every **Ezgif.com** tool and beyond.

---

## Download & Installation

### Option 1 — Portable Windows Runtime (Hugging Face, Ready to Run)
1. Download **`Ilaria-Gif-Maker-Runtime-Windows.zip`** from Hugging Face and extract it anywhere.
2. Double-click **`Ilaria Gif Maker.exe`** (bundled with isolated Python 3.11 runtime, PySide6, Pillow, `ffmpeg.exe`, `ffprobe.exe`, and `gifsicle.exe` — **no separate installation required**).

### Option 2 — Run from Source (GitHub)
1. Install 64-bit Python 3.11, 3.12, or 3.13.
2. Run **`App\Setup.cmd`** to create `App\.venv`, install `PySide6-Essentials` and `Pillow`, and compile `Ilaria Gif Maker.exe`.
3. Ensure `ffmpeg.exe` and `ffprobe.exe` are installed (or click Download inside **Advanced Settings -> Presets & System**).
4. Launch **`Ilaria Gif Maker.exe`** or **`App\Start Ilaria Gif Maker.cmd`**.

---

## Quick Start

1. Open **Ilaria Gif Maker.exe**.
2. Drag & drop videos (`MP4`, `MKV`, `WebM`, `MOV`, `AVI`, `FLV`, `TS`), animated images (`GIF`, `WebP`, `APNG`), or image sequences (`PNG`, `JPG`, `ZIP`) onto the queue.
3. By default, **Original Quality (Keep Resolution · Source FPS)** preserves your exact resolution and frame rate with fast 2-pass **Bayer** palette dithering and multi-core encoding — click **Convert Now**, switch to **Compress GIF** to shrink GIFs, or toggle **Instant Convert on Drop**.

---

## Key Features (Ezgif.com & Beyond)

- **Multi-Core Parallel Chunked GIF Encoding**: Eligible videos are automatically encoded across multiple CPU cores using a shared 2-pass `palette.png` and losslessly spliced via binary GIF89a merging (`merge_gif_chunks`), delivering **2.5×–3.3× faster** conversion with live combined speed telemetry and instant cancellation.
- **Dedicated Compress GIF Tab**: Interactive preset comparison table featuring **Lossless (Zero Loss)** (`-O2`, original resolution & FPS), **Visually Lossless HD** (`≤ 720p · ≤ 30 fps · Crisp`, never upscaling smaller sources), *Balanced High Quality*, *Discord Free (< 8 MB)*, *Discord Nitro (< 10 MB)*, *Compact Web (< 2 MB)*, and *Extreme Shrink*, plus a collapsible **Advanced Options** section for Gifsicle lossy compression (`--lossy`), color limits, dithering, frame dropping, deduplication, and target MB budgets.
- **Multi-Format Studio**: Export **GIF** (2-pass `palettegen`/`paletteuse` full, diff, per-frame, or disk modes), **Animated WebP**, **APNG**, **Animated AVIF**, **MP4 (H.264/H.265)**, **WebM (VP9)**, **Sprite Sheet PNG + JSON**, or **Image Sequences (`PNG`/`JPG`/`WebP`)**.
- **Target File Size Auto-Optimizer**: One-click MB budgets with automatic multi-pass color, frame-rate, and proportional scaling fit.
- **Interactive Crop Canvas & Timeline Trim**: Visual drag-and-drop crop box with aspect ratio locks (`1:1`, `16:9`, `9:16`, `4:3`, `4:5`), `Auto-Crop Black Bars`, dual-handle range slider with live scrubbing, and skip start/end N frames.
- **Playback, Speed & Motion**: Speed (`25%–500%`), `Reverse`, `Boomerang (Ping-Pong)`, `Reverse Boomerang`, `Seamless Crossfade Loop`, Motion Interpolation (`minterpolate`), Loop Count, End-Frame Pause (`ms`), and Drop Every Nth Frame.
- **Effects, Color & Transparency**: Brightness, Contrast, Saturation, Gamma, Hue, 14 color presets, Blur, Pixelate, Sharpen, Denoise, Vignette, Fade In/Out, Fading Reflection, Chroma Key transparency, and Solid Matte background.
- **Text, Meme Captions, Subtitles, Watermarks & Censor**: Top/bottom Impact memes, timed custom overlays, `.srt`/`.ass`/`.vtt` burn-in, image/GIF watermarks, and pixelate/blur/solid privacy censor boxes.
- **Frame Studio, Sprite Sheets & Combiner**: Extract/reorder/duplicate/toggle frames, customize per-frame delays, crossfade transitions, `Don't Stack Frames`, export frames/ZIP, slice or build Sprite Sheets (+ JSON metadata), and combine multiple clips sequentially or side-by-side (`Horizontal`, `Vertical`, `2×2 Grid`).
- **One-Click Clipboard & Non-Locking Preview**: RAM-backed animated preview never locks files on disk, supports frame-by-frame stepping + checkerboard transparency, and copies finished GIFs directly to the Windows clipboard.

---

## Testing

```powershell
cd App
.\.venv\Scripts\python.exe -m unittest -v tests.test_suite
```

---

## License

Licensed under **[Ilaria's Non-Commercial Use License (INCU)](LICENSE.md)** (see [THIRD_PARTY_LICENSES.txt](THIRD_PARTY_LICENSES.txt)).
