"""Comprehensive unit, FFmpeg/Pillow integration, and offscreen GUI tests for Ilaria Gif Maker."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from PIL import Image, ImageDraw

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
APP_DIR = Path(__file__).resolve().parents[1]
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from frame_engine import (
    build_animation_from_frames,
    build_sprite_sheet,
    combine_media_files,
    cut_sprite_sheet,
    export_frames,
    extract_all_frames,
)
from gif_engine import (
    build_conversion_plan,
    detect_crop_rect,
    extract_frame_at,
    format_output_path,
    probe_media,
    resolve_collision_path,
    resolve_ffmpeg_executable,
    resolve_ffprobe_executable,
    resolve_gifsicle_executable,
)
from models import MediaInfo
from options_model import BUILTIN_PRESETS, GifOptions, apply_preset_patch


def _make_sample_video(out_mp4: Path, ffmpeg_exe: str, duration: float = 1.6, size: str = "320x240") -> None:
    cmd = [
        ffmpeg_exe, "-y", "-hide_banner", "-loglevel", "error",
        "-f", "lavfi", "-i", f"testsrc2=s={size}:r=24:d={duration}",
        "-c:v", "libx264", "-pix_fmt", "yuv420p",
        str(out_mp4),
    ]
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"Failed creating test video: {res.stderr}")


def _run_plan(plan) -> None:
    for cmd in plan.commands:
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=60)
        if res.returncode != 0:
            raise RuntimeError(f"FFmpeg command failed:\n{' '.join(cmd)}\n\n{res.stderr}")


class OptionsAndEngineUnitTests(unittest.TestCase):
    def test_options_roundtrip_and_presets(self):
        opts = GifOptions(fps=24.0, resize_width=720, meme_top_text="TOP", target_size_enabled=True, target_size_mb=5.5)
        raw = opts.to_dict()
        restored = GifOptions.from_dict(raw)
        self.assertEqual(restored.fps, 24.0)
        self.assertEqual(restored.resize_width, 720)
        self.assertEqual(restored.meme_top_text, "TOP")
        self.assertTrue(restored.target_size_enabled)

        self.assertFalse(GifOptions().auto_convert_on_drop)
        self.assertEqual(GifOptions().fps_mode, "source")
        self.assertEqual(GifOptions().resize_mode, "original")
        self.assertEqual(GifOptions().fps, 30.0)
        self.assertEqual(GifOptions().dither, "bayer")
        self.assertEqual(GifOptions().bayer_scale, 3)
        self.assertEqual(GifOptions().gifsicle_opt_level, 0)
        first_preset_name = next(iter(BUILTIN_PRESETS))
        self.assertEqual(first_preset_name, "Original Quality (Keep Resolution · Source FPS)")
        self.assertEqual(BUILTIN_PRESETS[first_preset_name]["resize_mode"], "original")
        self.assertEqual(BUILTIN_PRESETS[first_preset_name]["fps_mode"], "source")
        root_dir = APP_DIR.parent
        self.assertFalse((root_dir / "LICENSE").exists())
        self.assertTrue((root_dir / "LICENSE.md").is_file())
        self.assertIn("Ilaria's Non-Commercial Use License (INCU)", (root_dir / "LICENSE.md").read_text(encoding="utf-8"))
        self.assertIn("INCU", (root_dir / "THIRD_PARTY_LICENSES.txt").read_text(encoding="utf-8"))
        base = GifOptions(output_dir=r"C:\CustomOut", auto_convert_on_drop=True)
        for name, patch in BUILTIN_PRESETS.items():
            patched = apply_preset_patch(base, patch)
            self.assertEqual(patched.output_dir, r"C:\CustomOut", f"Preset {name} clobbered output_dir")
            self.assertTrue(patched.auto_convert_on_drop, f"Preset {name} clobbered auto_convert_on_drop")

    def test_output_path_and_collision(self):
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            src = td_p / "bad:clip*name?.mp4"
            opts = GifOptions(
                output_dir=str(td_p / "out"),
                output_template="{name}_{width}px_{fps}fps",
                resize_width=480,
                fps=15.0,
                windows_filenames=True,
            )
            out = format_output_path(src, opts)
            self.assertEqual(out.suffix, ".gif")
            self.assertNotIn(":", out.name)
            self.assertNotIn("*", out.name)
            self.assertIn("480px_15fps", out.stem)

            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(b"GIF89a")
            renamed = resolve_collision_path(out, "rename")
            self.assertIsNotNone(renamed)
            self.assertIn("(1)", renamed.name)
            self.assertIsNone(resolve_collision_path(out, "skip"))
            self.assertEqual(resolve_collision_path(out, "overwrite"), out)

    def test_filtergraph_variants(self):
        info = MediaInfo(path="in.mp4", filename="in.mp4", width=640, height=360, duration_sec=4.0, fps=30.0)
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            for fmt in ("gif", "webp", "apng", "avif", "mp4", "webm", "frames_png", "spritesheet"):
                opts = GifOptions(
                    output_format=fmt,
                    trim_enabled=True,
                    start_sec=0.5,
                    end_sec=2.5,
                    crop_enabled=True,
                    crop_x=10,
                    crop_y=10,
                    crop_w=300,
                    crop_h=200,
                    resize_mode="pad",
                    resize_width=320,
                    resize_height=240,
                    pad_transparent=True,
                    playback_mode="boomerang",
                    color_filter="cyberpunk",
                    colorkey_enabled=True,
                    bg_matte_enabled=True,
                    meme_top_text="HELLO",
                    meme_bottom_text="WORLD",
                    censor_enabled=True,
                    round_corners_px=24,
                    fading_reflection=True,
                )
                out_p = td_p / f"out.{fmt if not fmt.startswith('frames_') else 'dir'}"
                plan = build_conversion_plan(Path("in.mp4"), out_p, opts, info=info, temp_dir=td_p)
                self.assertTrue(plan.commands)
                self.assertTrue(plan.preview_command)
                if fmt == "gif":
                    self.assertIn("format=rgba", plan.preview_command)
                    self.assertIn("reserve_transparent=1", plan.preview_command)

            # Fast 2-pass opaque MP4 -> GIF plan check (rgb24, reserve_transparent=0, downsampled palette, no hwaccel, parallel)
            opaque_info = MediaInfo(path="in.mp4", filename="in.mp4", width=1920, height=1080, duration_sec=4.0, fps=30.0, has_alpha=False)
            fast_plan = build_conversion_plan(Path("in.mp4"), td_p / "fast.gif", GifOptions(), info=opaque_info, temp_dir=td_p)
            self.assertEqual(len(fast_plan.commands), 2)
            self.assertIn("min(480,iw)", fast_plan.preview_command)
            self.assertIn("format=rgb24", fast_plan.preview_command)
            self.assertIn("reserve_transparent=0", fast_plan.preview_command)
            self.assertNotIn("-hwaccel", fast_plan.preview_command)
            if (os.cpu_count() or 1) >= 4:
                self.assertGreaterEqual(len(fast_plan.parallel_gif_chunks), 2)
            self.assertFalse(fast_plan.needs_gifsicle)


class FFmpegAndPillowIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ffmpeg = resolve_ffmpeg_executable()
        cls.ffprobe = resolve_ffprobe_executable("", cls.ffmpeg)
        if not cls.ffmpeg:
            raise unittest.SkipTest("FFmpeg executable not found")
        cls.tmp = Path(tempfile.mkdtemp(prefix="ilaria_gif_test_"))
        cls.sample_mp4 = cls.tmp / "sample.mp4"
        _make_sample_video(cls.sample_mp4, cls.ffmpeg, duration=1.5, size="320x240")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_probe_seek_and_autocrop(self):
        info = probe_media(self.sample_mp4, ffprobe_exe=self.ffprobe, ffmpeg_exe=self.ffmpeg)
        self.assertEqual(info.width, 320)
        self.assertEqual(info.height, 240)
        self.assertGreater(info.duration_sec, 1.0)
        self.assertTrue(info.thumb_bytes)

        frame_png = extract_frame_at(self.sample_mp4, 0.5, ffmpeg_exe=self.ffmpeg, max_width=320)
        self.assertTrue(frame_png.startswith(b"\x89PNG"))

        # Video with black letterbox bars -> auto crop should detect inner frame
        lb_mp4 = self.tmp / "letterbox.mp4"
        subprocess.run(
            [
                self.ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
                "-f", "lavfi", "-i", "testsrc2=s=320x160:r=24:d=0.6",
                "-vf", "pad=320:240:0:40:color=black",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", str(lb_mp4),
            ],
            check=True,
        )
        rect = detect_crop_rect(lb_mp4, ffmpeg_exe=self.ffmpeg)
        self.assertIsNotNone(rect)
        _cx, cy, cw, ch = rect
        self.assertGreaterEqual(cw, 300)
        self.assertLessEqual(ch, 170)
        self.assertGreaterEqual(cy, 30)

    def test_end_to_end_gif_effects_and_formats(self):
        info = probe_media(self.sample_mp4, ffprobe_exe=self.ffprobe, ffmpeg_exe=self.ffmpeg)
        td = self.tmp / "fx_work"
        td.mkdir(exist_ok=True)

        # Complex GIF: trim + crop + boomerang + meme text + rounded corners + censor + reflection
        gif_out = self.tmp / "fancy.gif"
        opts = GifOptions(
            output_format="gif",
            trim_enabled=True,
            start_sec=0.1,
            end_sec=0.9,
            crop_enabled=True,
            crop_x=16,
            crop_y=12,
            crop_w=280,
            crop_h=200,
            resize_mode="fit_width",
            resize_width=240,
            fps=12.0,
            playback_mode="boomerang",
            color_filter="vibrant",
            meme_top_text="ILARIA",
            meme_bottom_text="GIF MAKER",
            censor_enabled=True,
            censor_mode="pixelate",
            round_corners_px=20,
            fading_reflection=True,
            reflection_height_pct=25,
            palette_mode="two_pass_diff",
            dither="bayer",
        )
        plan = build_conversion_plan(self.sample_mp4, gif_out, opts, info=info, temp_dir=td, ffmpeg_exe=self.ffmpeg)
        _run_plan(plan)
        self.assertTrue(gif_out.is_file())
        with Image.open(gif_out) as im:
            self.assertEqual(im.format, "GIF")
            self.assertGreater(getattr(im, "n_frames", 1), 4)
            self.assertEqual(im.width, 240)

        # Animated WebP
        webp_out = self.tmp / "anim.webp"
        plan_w = build_conversion_plan(
            self.sample_mp4,
            webp_out,
            GifOptions(output_format="webp", resize_width=200, fps=12.0, trim_enabled=True, end_sec=0.6),
            info=info,
            temp_dir=td,
            ffmpeg_exe=self.ffmpeg,
        )
        _run_plan(plan_w)
        self.assertTrue(webp_out.is_file())
        self.assertGreater(webp_out.stat().st_size, 500)

        # APNG
        apng_out = self.tmp / "anim.png"
        plan_a = build_conversion_plan(
            self.sample_mp4,
            apng_out,
            GifOptions(output_format="apng", resize_width=160, fps=10.0, trim_enabled=True, end_sec=0.5),
            info=info,
            temp_dir=td,
            ffmpeg_exe=self.ffmpeg,
        )
        _run_plan(plan_a)
        self.assertTrue(apng_out.is_file())
        with Image.open(apng_out) as im:
            self.assertGreater(getattr(im, "n_frames", 1), 1)

        # GIF -> MP4
        mp4_out = self.tmp / "back_to_video.mp4"
        gif_info = probe_media(gif_out, ffprobe_exe=self.ffprobe, ffmpeg_exe=self.ffmpeg)
        plan_m = build_conversion_plan(
            gif_out,
            mp4_out,
            GifOptions(output_format="mp4", resize_mode="original", fps_mode="source"),
            info=gif_info,
            temp_dir=td,
            ffmpeg_exe=self.ffmpeg,
        )
        _run_plan(plan_m)
        self.assertTrue(mp4_out.is_file())
        self.assertGreater(mp4_out.stat().st_size, 1000)

        # Seamless Crossfade Loop + CRT + Overlay GIF + Custom Text Box + Per-Frame Palette
        ov_png = self.tmp / "wm.png"
        wm = Image.new("RGBA", (64, 64), (182, 165, 255, 210))
        wm.save(ov_png)
        seam_gif = self.tmp / "seamless_overlay.gif"
        plan_s = build_conversion_plan(
            self.sample_mp4,
            seam_gif,
            GifOptions(
                output_format="gif",
                resize_mode="pad",
                resize_width=220,
                resize_height=180,
                pad_transparent=True,
                fps=12.0,
                playback_mode="seamless_loop",
                seamless_crossfade_sec=0.3,
                color_filter="crt",
                colorkey_enabled=True,
                colorkey_color="#000000",
                bg_matte_enabled=True,
                bg_matte_color="#11131d",
                overlay_enabled=True,
                overlay_path=str(ov_png),
                overlay_scale_pct=20,
                overlay_opacity=80,
                custom_text="Timed Label",
                text_box_enabled=True,
                text_start_sec=0.1,
                text_end_sec=0.9,
                palette_mode="per_frame",
            ),
            info=info,
            temp_dir=td,
            ffmpeg_exe=self.ffmpeg,
        )
        _run_plan(plan_s)
        self.assertTrue(seam_gif.is_file())

        # Two-pass disk palette + WebM + AVIF + Frames PNG sequence
        disk_gif = self.tmp / "disk_pal.gif"
        _run_plan(
            build_conversion_plan(
                self.sample_mp4,
                disk_gif,
                GifOptions(output_format="gif", palette_mode="two_pass_disk", resize_width=160, fps=10.0, trim_enabled=True, end_sec=0.5),
                info=info,
                temp_dir=td,
                ffmpeg_exe=self.ffmpeg,
            )
        )
        self.assertTrue(disk_gif.is_file())

        webm_out = self.tmp / "out.webm"
        _run_plan(
            build_conversion_plan(
                self.sample_mp4,
                webm_out,
                GifOptions(output_format="webm", resize_width=160, fps=10.0, trim_enabled=True, end_sec=0.5),
                info=info,
                temp_dir=td,
                ffmpeg_exe=self.ffmpeg,
            )
        )
        self.assertTrue(webm_out.is_file())

        avif_out = self.tmp / "out.avif"
        _run_plan(
            build_conversion_plan(
                self.sample_mp4,
                avif_out,
                GifOptions(output_format="avif", resize_width=128, fps=8.0, avif_speed=8, trim_enabled=True, end_sec=0.4),
                info=info,
                temp_dir=td,
                ffmpeg_exe=self.ffmpeg,
            )
        )
        self.assertTrue(avif_out.is_file())

        seq_dir = self.tmp / "seq_out"
        seq_dir.mkdir(exist_ok=True)
        _run_plan(
            build_conversion_plan(
                self.sample_mp4,
                seq_dir,
                GifOptions(output_format="frames_png", resize_width=160, fps=10.0, trim_enabled=True, end_sec=0.5),
                info=info,
                temp_dir=td,
                ffmpeg_exe=self.ffmpeg,
            )
        )
        self.assertGreaterEqual(len(list(seq_dir.glob("frame_*.png"))), 4)

    def test_frame_studio_spritesheet_and_combiner(self):
        # First create a small GIF
        small_gif = self.tmp / "small.gif"
        info = probe_media(self.sample_mp4, ffprobe_exe=self.ffprobe, ffmpeg_exe=self.ffmpeg)
        plan = build_conversion_plan(
            self.sample_mp4,
            small_gif,
            GifOptions(output_format="gif", resize_width=160, fps=10.0, trim_enabled=True, end_sec=0.7),
            info=info,
            temp_dir=self.tmp,
            ffmpeg_exe=self.ffmpeg,
        )
        _run_plan(plan)

        # Extract frames
        ext_dir = self.tmp / "extracted"
        frames = extract_all_frames(small_gif, ext_dir, ffmpeg_exe=self.ffmpeg)
        self.assertGreaterEqual(len(frames), 5)

        # Modify delays, assemble with crossfade & don't stack
        for f in frames:
            f.delay_ms = 80
        built_gif = self.tmp / "rebuilt.gif"
        res = build_animation_from_frames(
            frames,
            built_gif,
            output_format="gif",
            dont_stack=True,
            crossfade_frames=1,
            drop_nth=2,
            playback_mode="boomerang",
            ffmpeg_exe=self.ffmpeg,
        )
        self.assertTrue(res.success, res.error)
        self.assertTrue(built_gif.is_file())

        # Export ZIP
        zip_path = export_frames(frames, self.tmp / "frames.zip", as_zip=True)
        self.assertTrue(zip_path.is_file())

        # Build sprite sheet + JSON, then cut back into tiles
        sp_png, sp_json = build_sprite_sheet(frames[:4], self.tmp / "sheet.png", cols=2, padding=4, export_json=True)
        self.assertTrue(sp_png.is_file())
        self.assertIsNotNone(sp_json)
        self.assertTrue(sp_json.is_file())
        meta = json.loads(sp_json.read_text(encoding="utf-8"))
        self.assertEqual(meta["columns"], 2)
        self.assertEqual(meta["frame_count"], 4)

        cut_tiles = cut_sprite_sheet(
            sp_png,
            self.tmp / "cut_out",
            mode="grid",
            cols=2,
            rows=2,
            spacing=4,
        )
        self.assertEqual(len(cut_tiles), 4)

        # Combine two clips side-by-side
        combined_gif = self.tmp / "combined.gif"
        comb_res = combine_media_files(
            [small_gif, small_gif],
            combined_gif,
            layout="hstack",
            target_width=160,
            target_fps=10.0,
            output_format="gif",
            ffmpeg_exe=self.ffmpeg,
        )
        self.assertTrue(comb_res.success, comb_res.error)
        with Image.open(combined_gif) as im:
            self.assertEqual(im.width, 320)

    def test_convert_worker_target_size_optimizer(self):
        from PySide6.QtWidgets import QApplication
        from workers import ConvertWorker

        app = QApplication.instance() or QApplication(sys.argv)
        _ = app
        opts = GifOptions(
            output_dir=str(self.tmp / "opt_out"),
            output_format="gif",
            resize_mode="fit_width",
            resize_width=320,
            fps=24.0,
            target_size_enabled=True,
            target_size_mb=0.12,  # Tight target (~122 KB) to force multi-pass optimization
        )
        worker = ConvertWorker([(1, self.sample_mp4, None)], opts)
        results = []
        worker.file_completed.connect(lambda _rid, r: results.append(r))
        worker.run()  # Synchronous invocation for deterministic test
        self.assertEqual(len(results), 1)
        res = results[0]
        self.assertTrue(res.success, res.error)
        self.assertTrue(Path(res.output_path).is_file())
        self.assertGreater(res.attempts, 1)
        self.assertLessEqual(res.output_bytes, 140 * 1024)

    def test_gifsicle_lossy_worker_pass(self):
        from PySide6.QtWidgets import QApplication
        from workers import ConvertWorker

        gs = resolve_gifsicle_executable()
        self.assertTrue(gs and Path(gs).is_file(), "Gifsicle executable should be installed in App/bin")
        app = QApplication.instance() or QApplication(sys.argv)
        _ = app
        opts = GifOptions(
            output_dir=str(self.tmp / "gs_out"),
            output_format="gif",
            resize_width=160,
            fps=12.0,
            trim_enabled=True,
            end_sec=0.6,
            lossy_level=80,
            gifsicle_opt_level=0,
        )
        worker = ConvertWorker([(1, self.sample_mp4, None)], opts)
        results = []
        worker.file_completed.connect(lambda _rid, r: results.append(r))
        worker.run()
        self.assertEqual(len(results), 1)
        self.assertTrue(results[0].success, results[0].error)
        self.assertTrue(Path(results[0].output_path).is_file())

    def test_parallel_chunked_gif_encoding_and_merge(self):
        from PIL import ImageSequence
        from PySide6.QtWidgets import QApplication
        from workers import ConvertWorker

        app = QApplication.instance() or QApplication(sys.argv)
        _ = app

        long_mp4 = self.tmp / "long_parallel.mp4"
        subprocess.run(
            [
                self.ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
                "-f", "lavfi", "-i", "testsrc2=s=320x240:r=15:d=4.0",
                "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
                str(long_mp4),
            ],
            check=True,
        )
        info = probe_media(long_mp4, ffprobe_exe=self.ffprobe, ffmpeg_exe=self.ffmpeg)
        opts = GifOptions(output_dir=str(self.tmp / "par_out"), output_format="gif")
        plan = build_conversion_plan(
            long_mp4,
            self.tmp / "par_out" / "long_parallel.gif",
            opts,
            info=info,
            temp_dir=self.tmp / "par_tmp",
            ffmpeg_exe=self.ffmpeg,
        )
        if (os.cpu_count() or 1) >= 4:
            self.assertGreaterEqual(len(plan.parallel_gif_chunks), 2)

        worker = ConvertWorker([(1, long_mp4, info)], opts)
        results = []
        worker.file_completed.connect(lambda _rid, r: results.append(r))
        worker.run()
        self.assertEqual(len(results), 1)
        res = results[0]
        self.assertTrue(res.success, res.error)
        out_gif = Path(res.output_path)
        self.assertTrue(out_gif.is_file())
        self.assertEqual(res.output_width, 320)
        self.assertEqual(res.output_height, 240)
        self.assertGreaterEqual(res.output_frames, 58)
        self.assertLessEqual(res.output_frames, 62)

        with Image.open(out_gif) as im:
            decoded_frames = sum(1 for _ in ImageSequence.Iterator(im))
            self.assertEqual(decoded_frames, res.output_frames)

    def test_compress_worker_lossless_and_hd_presets(self):
        from PySide6.QtWidgets import QApplication
        from tabs.tab_compress import COMPRESS_PRESETS
        from workers import CompressWorker, ConvertWorker

        app = QApplication.instance() or QApplication(sys.argv)
        _ = app

        base_opts = GifOptions(
            output_dir=str(self.tmp / "cmp_src"),
            output_format="gif",
            resize_mode="fit_width",
            resize_width=240,
            fps_mode="custom",
            fps=15.0,
            trim_enabled=True,
            end_sec=0.6,
            lossy_level=0,
        )
        src_worker = ConvertWorker([(1, self.sample_mp4, None)], base_opts)
        src_results = []
        src_worker.file_completed.connect(lambda _rid, r: src_results.append(r))
        src_worker.run()
        self.assertEqual(len(src_results), 1)
        self.assertTrue(src_results[0].success, src_results[0].error)
        orig_gif = Path(src_results[0].output_path)
        self.assertTrue(orig_gif.is_file())
        orig_w = src_results[0].output_width
        orig_h = src_results[0].output_height
        orig_bytes = orig_gif.stat().st_size

        # 1. Lossless preset (direct Gifsicle -O3, lossless=0, never changes dimensions or grows bytes)
        lossless_cfg = dict(COMPRESS_PRESETS[0])
        w_lossless = CompressWorker(
            [(1, orig_gif, None)],
            GifOptions(output_dir=str(self.tmp / "cmp_lossless")),
            lossless_cfg,
        )
        res_lossless = []
        w_lossless.file_completed.connect(lambda _rid, r: res_lossless.append(r))
        w_lossless.run()
        self.assertEqual(len(res_lossless), 1)
        self.assertTrue(res_lossless[0].success, res_lossless[0].error)
        self.assertEqual(res_lossless[0].output_width, orig_w)
        self.assertEqual(res_lossless[0].output_height, orig_h)
        self.assertLessEqual(res_lossless[0].output_bytes, orig_bytes)

        # 2. Visually Lossless HD (720p / 30fps cap) must NOT upscale 240p input
        hd_cfg = dict(COMPRESS_PRESETS[1])
        w_hd = CompressWorker(
            [(1, orig_gif, None)],
            GifOptions(output_dir=str(self.tmp / "cmp_hd")),
            hd_cfg,
        )
        res_hd = []
        w_hd.file_completed.connect(lambda _rid, r: res_hd.append(r))
        w_hd.run()
        self.assertEqual(len(res_hd), 1)
        self.assertTrue(res_hd[0].success, res_hd[0].error)
        self.assertEqual(res_hd[0].output_width, orig_w)
        self.assertEqual(res_hd[0].output_height, orig_h)

        # 3. Re-encode with downscale cap (160px) and FPS cap
        down_cfg = dict(COMPRESS_PRESETS[2])
        down_cfg.update({"engine_mode": "reencode", "max_width": 160, "max_fps": 10.0, "lossy_level": 45})
        w_down = CompressWorker(
            [(1, orig_gif, None)],
            GifOptions(output_dir=str(self.tmp / "cmp_down")),
            down_cfg,
        )
        res_down = []
        w_down.file_completed.connect(lambda _rid, r: res_down.append(r))
        w_down.run()
        self.assertEqual(len(res_down), 1)
        self.assertTrue(res_down[0].success, res_down[0].error)
        self.assertEqual(res_down[0].output_width, 160)


class OffscreenGuiSmokeTests(unittest.TestCase):
    def test_studio_construct_and_tabs_roundtrip(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtCore import QAbstractAnimation, QPoint
        from PySide6.QtWidgets import QApplication
        from studio import Studio
        from theme import Switch, install_no_wheel_guard, load_stylesheet

        app = QApplication.instance() or QApplication(sys.argv)
        install_no_wheel_guard(app)
        app.setStyleSheet(load_stylesheet())

        # Verify fluid animated Switch behavior
        sw = Switch(checked=False)
        sw.show()
        self.assertEqual(sw.anim_progress, 0.0)
        self.assertTrue(sw.hitButton(QPoint(30, 12)))
        sw.setChecked(True)
        self.assertEqual(sw._slide_anim.state(), QAbstractAnimation.State.Running)
        pix = sw.grab()
        self.assertFalse(pix.isNull())
        sw.close()

        win = Studio()
        self.assertEqual(win.tabs.count(), 6)
        self.assertEqual(win.tabs.tabText(1), "Compress GIF")
        self.assertEqual(win.tab_advanced_hub.nav_list.count(), 6)
        self.assertFalse(win.options.auto_convert_on_drop)
        self.assertFalse(win.queue_panel.is_instant_drop())
        self.assertEqual(win.tab_quick.quick_preset_combo.currentData(), "Original Quality (Keep Resolution · Source FPS)")
        self.assertEqual(win.tab_transform.resize_mode.currentData(), "original")
        self.assertEqual(win.tab_quick.fps_mode.currentData(), "source")
        self.assertFalse(win.tab_quick.fps.isEnabled())
        self.assertEqual(win.tab_quick.fps.value(), 30.0)
        self.assertEqual(win.tab_quick._fps_chips[30].property("active"), "false")
        self.assertEqual(win.tab_quick._fps_chips[15].property("active"), "false")

        # Verify Quick FPS chip highlighting (clicking 30 switches to custom, enables FPS, highlights 30)
        win.tab_quick._fps_chips[30].click()
        self.assertEqual(win.tab_quick.fps_mode.currentData(), "custom")
        self.assertTrue(win.tab_quick.fps.isEnabled())
        self.assertEqual(win.tab_quick.fps.value(), 30.0)
        self.assertEqual(win.tab_quick._fps_chips[30].property("active"), "true")
        self.assertEqual(win.tab_quick._fps_chips[15].property("active"), "false")
        win.tab_quick.fps_mode.setCurrentIndex(win.tab_quick.fps_mode.findData("source"))
        self.assertEqual(win.tab_quick._fps_chips[30].property("active"), "false")
        win.tab_quick.fps_mode.setCurrentIndex(win.tab_quick.fps_mode.findData("custom"))
        win.tab_quick._fps_chips[15].click()
        self.assertEqual(win.tab_quick._fps_chips[15].property("active"), "true")

        # Verify environment Download & Update buttons for all 4 tools
        hub = win.tab_advanced_hub
        for key in ("ffmpeg", "ffprobe", "pillow", "gifsicle"):
            self.assertIn(key, hub._dl_buttons)
            self.assertIn(key, hub._upd_buttons)
        hub.update_tools_state({"ffmpeg_path": "", "ffprobe_path": "", "pillow_version": "", "gifsicle_path": ""})
        self.assertEqual(hub.btn_dl_ffmpeg.objectName(), "primary")
        self.assertEqual(hub.btn_dl_gifsicle.objectName(), "primary")
        self.assertEqual(hub.btn_tool_download_missing.objectName(), "primary")
        hub.update_tools_state({"ffmpeg_path": "x", "ffprobe_path": "x", "pillow_version": "13.0", "gifsicle_path": "x"})
        self.assertEqual(hub.btn_dl_ffmpeg.objectName(), "")
        self.assertEqual(hub.btn_tool_update_all.objectName(), "primary")

        # Switch through every tab and advanced page
        for i in range(win.tabs.count()):
            win.tabs.setCurrentIndex(i)
        for j in range(win.tab_advanced_hub.nav_list.count()):
            win.tab_advanced_hub.select_section(j)

        # Verify Compress GIF tab presets, table, Advanced Options dropdown, and sync-to-quick
        self.assertEqual(win.tab_compress.preset_table.rowCount(), 7)
        self.assertFalse(hasattr(win.tab_compress, "preset_buttons"))
        self.assertIn("Advanced Options", win.tab_compress.advanced_toggle_btn.text())
        self.assertFalse(win.tab_compress.advanced_toggle_btn.isChecked())
        self.assertTrue(win.tab_compress.advanced_content.isHidden())
        win.tab_compress.advanced_toggle_btn.click()
        self.assertTrue(win.tab_compress.advanced_toggle_btn.isChecked())
        self.assertFalse(win.tab_compress.advanced_content.isHidden())
        win.tab_compress.advanced_toggle_btn.click()
        self.assertFalse(win.tab_compress.advanced_toggle_btn.isChecked())
        self.assertTrue(win.tab_compress.advanced_content.isHidden())
        self.assertEqual(
            win.tab_compress.current_config()["preset_name"],
            "Visually Lossless HD (720p · 30 fps · Crisp)",
        )
        self.assertEqual(win.tab_compress.current_config()["opt_level"], 2)
        win.tab_compress.preset_table.cellClicked.emit(0, 0)
        lossless_cfg = win.tab_compress.current_config()
        self.assertEqual(lossless_cfg["engine_mode"], "direct")
        self.assertEqual(lossless_cfg["lossy_level"], 0)
        self.assertEqual(lossless_cfg["opt_level"], 2)
        self.assertEqual(lossless_cfg["max_width"], 0)
        self.assertEqual(lossless_cfg["max_fps"], 0.0)
        win.tab_compress.select_preset("Visually Lossless HD (720p · 30 fps · Crisp)")
        win.tab_compress.sync_quick_btn.click()
        self.assertEqual(win.options.lossy_level, 12)
        self.assertEqual(win.options.resize_mode, "fit_width")
        self.assertEqual(win.options.resize_width, 720)
        self.assertEqual(win.options.fps_mode, "custom")
        self.assertEqual(win.options.fps, 30.0)
        win._apply_builtin_preset_by_name("Original Quality (Keep Resolution · Source FPS)")

        # Round-trip options through all UI tabs
        win.tab_quick.fps.setValue(24.0)
        win.tab_transform.resize_width.setValue(512)
        win.tab_effects.meme_top_text.setText("TEST MEME")
        win._collect_all_tabs()
        self.assertEqual(win.options.fps, 24.0)
        self.assertEqual(win.options.resize_width, 512)
        self.assertEqual(win.options.meme_top_text, "TEST MEME")
        self.assertIn("TEST MEME", win.tab_cli.command_preview.toPlainText())

        # Create dummy image and add to queue (with instant drop temporarily off)
        win.queue_panel.set_instant_drop(False)
        win.show()
        win.resize(1280, 800)
        app.processEvents()
        with tempfile.TemporaryDirectory() as td:
            try:
                img_p = Path(td) / "frame.png"
                im = Image.new("RGBA", (128, 128), (182, 165, 255, 255))
                ImageDraw.Draw(im).rectangle((16, 16, 112, 112), fill=(25, 28, 41, 255))
                im.save(img_p)
                ids = win.queue_panel.add_paths([img_p])
                self.assertEqual(len(ids), 1)
                win.tab_frames.import_paths([img_p])
                self.assertEqual(len(win.tab_frames.ordered_frames()), 1)

                # Verify QueuePanel buttons and Media Preview savings badge never clip
                from models import ConversionResult
                from preview_dialog import PreviewDialog
                gif_p = Path(td) / "test_preview.gif"
                im2 = Image.new("RGBA", (128, 128), (126, 226, 184, 255))
                im.save(gif_p, format="GIF", save_all=True, append_images=[im2], duration=100, loop=0)

                fake_res = ConversionResult(
                    source_path=str(img_p),
                    output_path=str(gif_p),
                    success=True,
                    input_bytes=1_363_149,
                    output_bytes=32_757_514,
                    output_width=128,
                    output_height=128,
                )
                win.queue_panel.set_item_result(ids[0], fake_res)
                app.processEvents()
                for btn in (
                    win.queue_panel.add_files_btn,
                    win.queue_panel.add_folder_btn,
                    win.queue_panel.inspect_btn,
                    win.queue_panel.split_btn,
                    win.queue_panel.open_out_btn,
                ):
                    self.assertGreaterEqual(btn.width(), btn.sizeHint().width(), f"{btn.text()} clipped")
                badge_lbl = win.queue_panel.media_size_badge
                self.assertIn("31.24 MB", badge_lbl.text())
                self.assertGreaterEqual(badge_lbl.width(), badge_lbl.sizeHint().width(), "Media size badge clipped")

                # Verify PreviewDialog loads GIF strictly in RAM without locking file on disk
                dlg = PreviewDialog(gif_p, parent=win)
                self.assertTrue(dlg.preview.is_animated())
                os.remove(gif_p)  # Must succeed on Windows while preview is open!
                self.assertFalse(gif_p.exists())
                dlg.close()
            finally:
                if win.seek_worker and win.seek_worker.isRunning():
                    win.seek_worker.wait(3000)
                if win.probe_worker and win.probe_worker.isRunning():
                    win.probe_worker.wait(3000)

        if win.tool_worker and win.tool_worker.isRunning():
            win.tool_worker.wait(3000)
        win.tab_frames.cleanup()
        win.close()
        cfg = APP_DIR / "config.json"
        if cfg.exists():
            cfg.unlink()


if __name__ == "__main__":
    unittest.main()
