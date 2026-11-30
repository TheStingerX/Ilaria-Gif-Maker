"""Background QThread workers for tool checking, probing, converting, frame studio, and utilities."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import threading
import time
from typing import Callable

import PIL
from PIL import Image
from PySide6.QtCore import QThread, Signal

from frame_engine import (
    apply_pillow_gif_postprocess,
    build_animation_from_frames,
    build_sprite_sheet,
    combine_media_files,
    cut_sprite_sheet,
    export_frames,
    extract_all_frames,
)
from gif_engine import (
    APP_ROOT,
    ConversionPlan,
    build_conversion_plan,
    build_tool_manage_command,
    detect_crop_rect,
    download_and_install_ffmpeg_portable,
    download_and_install_gifsicle,
    extract_frame_at,
    format_output_path,
    merge_gif_chunks,
    parse_ffmpeg_progress,
    probe_media,
    resolve_collision_path,
    resolve_ffmpeg_executable,
    resolve_ffprobe_executable,
    resolve_gifsicle_executable,
    resolve_winget_executable,
)
from models import ConversionResult, FrameItem, MediaInfo, format_bytes
from options_model import GifOptions

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _utf8_env() -> dict[str, str]:
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    env["NO_COLOR"] = "1"
    bin_dir = APP_ROOT / "bin"
    if bin_dir.is_dir():
        cur = env.get("PATH", "")
        env["PATH"] = f"{bin_dir}{os.pathsep}{cur}" if cur else str(bin_dir)
    return env


def kill_process_tree(pid: int | None) -> None:
    if not pid:
        return
    try:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/PID", str(pid), "/T", "/F"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=_NO_WINDOW,
                timeout=5,
            )
    except Exception:
        pass


class ToolCheckWorker(QThread):
    checked = Signal(dict)

    def __init__(self, ffmpeg_override: str = "", ffprobe_override: str = "", gifsicle_override: str = "", parent=None):
        super().__init__(parent)
        self.ffmpeg_override = ffmpeg_override
        self.ffprobe_override = ffprobe_override
        self.gifsicle_override = gifsicle_override

    def run(self):
        ffmpeg = resolve_ffmpeg_executable(self.ffmpeg_override)
        ffprobe = resolve_ffprobe_executable(self.ffprobe_override, self.ffmpeg_override)
        gifsicle = resolve_gifsicle_executable(self.gifsicle_override)
        ffmpeg_ver = ""
        if ffmpeg:
            try:
                res = subprocess.run(
                    [ffmpeg, "-version"],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    env=_utf8_env(),
                    creationflags=_NO_WINDOW,
                    timeout=6,
                )
                if res.returncode == 0 and res.stdout:
                    m = re.search(r"ffmpeg version\s+(\S+)", res.stdout.splitlines()[0], re.IGNORECASE)
                    ffmpeg_ver = m.group(1) if m else "OK"
            except Exception:
                ffmpeg_ver = "OK"

        gifsicle_ver = ""
        if gifsicle:
            try:
                res = subprocess.run(
                    [gifsicle, "--version"],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    env=_utf8_env(),
                    creationflags=_NO_WINDOW,
                    timeout=4,
                )
                if res.returncode == 0 and res.stdout:
                    m = re.search(r"(\d+\.\d+(?:\.\d+)*)", res.stdout.splitlines()[0])
                    gifsicle_ver = m.group(1) if m else "OK"
            except Exception:
                gifsicle_ver = "OK"

        self.checked.emit({
            "ffmpeg_path": ffmpeg,
            "ffmpeg_version": ffmpeg_ver,
            "ffprobe_path": ffprobe,
            "gifsicle_path": gifsicle,
            "gifsicle_version": gifsicle_ver,
            "pillow_version": getattr(PIL, "__version__", "OK"),
        })


class ProbeWorker(QThread):
    probed = Signal(int, object)
    failed = Signal(int, str)

    def __init__(self, items: list[tuple[int, str]], opts: GifOptions, parent=None):
        super().__init__(parent)
        self.items = list(items)
        self.opts = opts.copy()

    def run(self):
        ffprobe = resolve_ffprobe_executable(self.opts.ffprobe_path, self.opts.ffmpeg_path)
        ffmpeg = resolve_ffmpeg_executable(self.opts.ffmpeg_path)
        for row_id, path in self.items:
            if self.isInterruptionRequested():
                return
            try:
                info = probe_media(path, ffprobe_exe=ffprobe, ffmpeg_exe=ffmpeg)
                if not self.isInterruptionRequested():
                    self.probed.emit(row_id, info)
            except Exception as exc:
                if not self.isInterruptionRequested():
                    self.failed.emit(row_id, str(exc))


class FrameSeekWorker(QThread):
    frame_ready = Signal(str, float, bytes)

    def __init__(self, path: str, timestamp_sec: float, ffmpeg_override: str = "", max_width: int = 720, parent=None):
        super().__init__(parent)
        self.path = path
        self.timestamp_sec = timestamp_sec
        self.ffmpeg_override = ffmpeg_override
        self.max_width = max_width

    def run(self):
        if self.isInterruptionRequested():
            return
        ff = resolve_ffmpeg_executable(self.ffmpeg_override)
        raw = extract_frame_at(self.path, self.timestamp_sec, ffmpeg_exe=ff, max_width=self.max_width)
        if not self.isInterruptionRequested() and raw:
            self.frame_ready.emit(self.path, self.timestamp_sec, raw)


class AutoCropWorker(QThread):
    crop_detected = Signal(str, int, int, int, int)
    failed = Signal(str)

    def __init__(self, path: str, ffmpeg_override: str = "", parent=None):
        super().__init__(parent)
        self.path = path
        self.ffmpeg_override = ffmpeg_override

    def run(self):
        ff = resolve_ffmpeg_executable(self.ffmpeg_override)
        rect = detect_crop_rect(self.path, ffmpeg_exe=ff)
        if self.isInterruptionRequested():
            return
        if rect:
            x, y, w, h = rect
            self.crop_detected.emit(self.path, x, y, w, h)
        else:
            self.failed.emit("Could not auto-detect black bars on this file.")


class ConvertWorker(QThread):
    item_started = Signal(int, str)
    progress_updated = Signal(int, float, str, str, str)
    file_completed = Signal(int, object)
    item_finished = Signal(int, bool, str)
    log_line = Signal(str, str)
    batch_finished = Signal(int, int, bool)

    def __init__(self, items: list[tuple[int, Path, MediaInfo | None]], opts: GifOptions, parent=None):
        super().__init__(parent)
        self.items = list(items)
        self.opts = opts.copy()
        self._proc_lock = threading.Lock()
        self._active_pids: set[int] = set()

    def _register_pid(self, pid: int) -> None:
        with self._proc_lock:
            self._active_pids.add(pid)

    def _unregister_pid(self, pid: int) -> None:
        with self._proc_lock:
            self._active_pids.discard(pid)

    def _kill_all_active(self) -> None:
        with self._proc_lock:
            pids = list(self._active_pids)
        for pid in pids:
            kill_process_tree(pid)

    def _run_ffmpeg_cmd(
        self,
        row_id: int,
        cmd: list[str],
        expected_dur: float,
        pass_idx: int,
        pass_total: int,
        detail_prefix: str,
        *,
        end_pct: float = 99.0,
        progress_cb: Callable[[float, str], None] | None = None,
    ) -> tuple[bool, str]:
        # Inject -progress pipe:1 -nostats right after binary
        run_cmd = [cmd[0], "-progress", "pipe:1", "-nostats", *cmd[1:]]
        proc = subprocess.Popen(
            run_cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=_utf8_env(),
            creationflags=_NO_WINDOW,
        )
        self._register_pid(proc.pid)
        stderr_lines: list[str] = []

        def _drain_stderr() -> None:
            if proc.stderr is None:
                return
            for ln in proc.stderr:
                s = ln.rstrip("\r\n")
                if s:
                    stderr_lines.append(s)
                    if self.opts.verbose:
                        self.log_line.emit(s, "info")

        t_err = threading.Thread(target=_drain_stderr, daemon=True)
        t_err.start()

        last_speed = "—"
        try:
            if proc.stdout is not None:
                for line in proc.stdout:
                    if self.isInterruptionRequested():
                        kill_process_tree(proc.pid)
                        return False, "Cancelled"
                    pct, spd = parse_ffmpeg_progress(line, expected_dur)
                    if spd:
                        last_speed = spd
                    if pct is not None:
                        if progress_cb is not None:
                            progress_cb(pct, last_speed)
                        else:
                            if pass_total == 2:
                                pal_cap = end_pct * 0.15
                                scaled_pct = (
                                    (pct / 100.0) * pal_cap
                                    if pass_idx == 0
                                    else pal_cap + (pct / 100.0) * (end_pct - pal_cap)
                                )
                            else:
                                scaled_pct = ((pass_idx + pct / 100.0) / max(1, pass_total)) * end_pct
                            self.progress_updated.emit(
                                row_id,
                                min(end_pct, scaled_pct),
                                last_speed,
                                "—",
                                detail_prefix,
                            )
            rc = proc.wait()
            if proc.stdout is not None:
                try:
                    proc.stdout.close()
                except Exception:
                    pass
            t_err.join(timeout=2.0)
            if self.isInterruptionRequested():
                return False, "Cancelled"
            if rc != 0:
                err_txt = "\n".join(stderr_lines[-8:]) or f"FFmpeg exited with code {rc}"
                return False, err_txt
            if progress_cb is not None:
                progress_cb(100.0, last_speed)
            return True, ""
        finally:
            self._unregister_pid(proc.pid)
            for pipe in (proc.stdout, proc.stderr):
                if pipe is not None:
                    try:
                        pipe.close()
                    except Exception:
                        pass

    def _run_gifsicle_process(
        self,
        cmd: list[str],
        tmp_out: Path,
        out_path: Path,
        *,
        row_id: int,
        start_pct: float,
        detail_prefix: str,
    ) -> tuple[bool, str]:
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=_utf8_env(),
            creationflags=_NO_WINDOW,
        )
        self._register_pid(proc.pid)
        stderr_lines: list[str] = []

        def _drain_stderr() -> None:
            if proc.stderr is None:
                return
            for ln in proc.stderr:
                s = ln.rstrip("\r\n")
                if s:
                    stderr_lines.append(s)

        t_err = threading.Thread(target=_drain_stderr, daemon=True)
        t_err.start()
        t_start = time.monotonic()
        last_emit = 0.0
        if row_id >= 0:
            self.progress_updated.emit(row_id, start_pct, "—", "—", f"{detail_prefix}…")
        try:
            while proc.poll() is None:
                if self.isInterruptionRequested():
                    kill_process_tree(proc.pid)
                    tmp_out.unlink(missing_ok=True)
                    return False, "Cancelled"
                try:
                    proc.wait(timeout=0.15)
                except subprocess.TimeoutExpired:
                    pass
                now = time.monotonic()
                if row_id >= 0 and proc.poll() is None and (now - last_emit) >= 0.30:
                    elapsed = now - t_start
                    pct = min(98.5, start_pct + (98.5 - start_pct) * (1.0 - math.exp(-elapsed / 4.0)))
                    self.progress_updated.emit(
                        row_id,
                        pct,
                        "—",
                        "—",
                        f"{detail_prefix}… {elapsed:.1f}s",
                    )
                    last_emit = now
            t_err.join(timeout=2.0)
            if self.isInterruptionRequested():
                tmp_out.unlink(missing_ok=True)
                return False, "Cancelled"
            if proc.returncode != 0 or not tmp_out.is_file() or tmp_out.stat().st_size == 0:
                tmp_out.unlink(missing_ok=True)
                err_txt = "\n".join(stderr_lines[-6:]) or f"Gifsicle exited with code {proc.returncode}"
                return False, err_txt
            os.replace(tmp_out, out_path)
            return True, ""
        finally:
            self._unregister_pid(proc.pid)
            for pipe in (proc.stdout, proc.stderr):
                if pipe is not None:
                    try:
                        pipe.close()
                    except Exception:
                        pass
            if tmp_out.is_file():
                tmp_out.unlink(missing_ok=True)

    def _run_gifsicle(
        self,
        row_id: int,
        gif_path: Path,
        gifsicle_exe: str,
        opt_level: int,
        lossy_level: int,
        *,
        start_pct: float = 70.0,
        label_name: str = "",
    ) -> tuple[bool, str]:
        eff_opt = max(0, min(3, int(opt_level)))
        eff_lossy = max(0, int(lossy_level))
        if not gifsicle_exe or not gif_path.is_file() or (eff_opt <= 0 and eff_lossy <= 0):
            return True, ""
        tmp_out = gif_path.with_suffix(".gopt.gif")
        cmd = [gifsicle_exe]
        tags: list[str] = []
        if eff_opt > 0:
            cmd.append(f"-O{eff_opt}")
            tags.append(f"-O{eff_opt}")
        if eff_lossy > 0:
            cmd.append(f"--lossy={eff_lossy}")
            tags.append(f"lossy={eff_lossy}")
        cmd.extend([str(gif_path), "-o", str(tmp_out)])
        disp_name = label_name or gif_path.name
        tag_str = " ".join(tags)
        return self._run_gifsicle_process(
            cmd,
            tmp_out,
            gif_path,
            row_id=row_id,
            start_pct=start_pct,
            detail_prefix=f"Optimizing {disp_name} with Gifsicle ({tag_str})",
        )

    def _run_parallel_gif_plan(
        self,
        row_id: int,
        plan: ConversionPlan,
        out_path: Path,
        label: str,
        *,
        end_pct: float,
    ) -> tuple[bool, str]:
        pal_cap = end_pct * 0.15
        ok, err = self._run_ffmpeg_cmd(
            row_id,
            plan.commands[0],
            plan.expected_duration_sec,
            0,
            2,
            f"{label} (palette)",
            end_pct=end_pct,
        )
        if not ok:
            return False, err

        chunks = plan.parallel_gif_chunks
        n = len(chunks)
        chunk_pcts = [0.0] * n
        chunk_speeds = [0.0] * n
        state_lock = threading.Lock()
        detail_msg = f"{label} ({n}x parallel)"

        def _make_cb(idx: int) -> Callable[[float, str], None]:
            def _cb(pct: float, spd: str) -> None:
                spd_val = 0.0
                if spd and spd != "—":
                    try:
                        spd_val = max(0.0, float(spd.strip().rstrip("xX")))
                    except ValueError:
                        spd_val = 0.0
                with state_lock:
                    chunk_pcts[idx] = max(0.0, min(100.0, pct))
                    if spd_val > 0.0:
                        chunk_speeds[idx] = spd_val
                    avg_pct = sum(chunk_pcts) / n
                    tot_spd = sum(s for s in chunk_speeds if s > 0.0)
                mapped = pal_cap + (avg_pct / 100.0) * (end_pct - pal_cap)
                spd_str = f"{tot_spd:.2f}x" if tot_spd > 0.0 else "—"
                self.progress_updated.emit(row_id, min(end_pct, mapped), spd_str, "—", detail_msg)

            return _cb

        first_err = ""
        all_ok = True
        with ThreadPoolExecutor(max_workers=n) as pool:
            futs = [
                pool.submit(
                    self._run_ffmpeg_cmd,
                    row_id,
                    cmd,
                    dur,
                    1,
                    2,
                    detail_msg,
                    end_pct=end_pct,
                    progress_cb=_make_cb(i),
                )
                for i, (cmd, _cpath, dur) in enumerate(chunks)
            ]
            for fut in as_completed(futs):
                try:
                    c_ok, c_err = fut.result()
                except Exception as exc:
                    c_ok, c_err = False, str(exc)
                if not c_ok:
                    all_ok = False
                    if not first_err:
                        first_err = c_err
                    self._kill_all_active()

        if self.isInterruptionRequested():
            return False, "Cancelled"
        if not all_ok:
            return False, first_err or "Parallel chunk encoding failed."

        try:
            self.progress_updated.emit(row_id, max(pal_cap, end_pct - 1.0), "—", "—", f"{label} (merging chunks…)")
            merge_gif_chunks([cpath for _cmd, cpath, _dur in chunks], out_path)
        except Exception as exc:
            return False, f"Merge GIF chunks failed: {exc}"
        return True, ""

    def _execute_plan_once(
        self,
        row_id: int,
        src: Path,
        out_path: Path,
        run_opts: GifOptions,
        info: MediaInfo | None,
        temp_dir: Path,
        ff_exe: str,
        gs_exe: str,
        label: str,
    ) -> tuple[bool, str]:
        plan = build_conversion_plan(
            src,
            out_path,
            run_opts,
            info=info,
            temp_dir=temp_dir,
            ffmpeg_exe=ff_exe,
            gifsicle_exe=gs_exe,
        )
        if self.opts.verbose:
            self.log_line.emit(f"Command:\n{plan.preview_command}", "accent")

        if plan.is_image_sequence:
            out_path.mkdir(parents=True, exist_ok=True)
        else:
            out_path.parent.mkdir(parents=True, exist_ok=True)

        ff_end_pct = 70.0 if (plan.needs_gifsicle and gs_exe) else 99.0
        ok = False
        err = ""
        if plan.parallel_gif_chunks and len(plan.commands) >= 2:
            self.log_line.emit(
                f"⚡ Parallel multi-core encode enabled ({len(plan.parallel_gif_chunks)} chunks) for {src.name}",
                "info",
            )
            ok, err = self._run_parallel_gif_plan(row_id, plan, out_path, label, end_pct=ff_end_pct)
            if not ok and self.isInterruptionRequested():
                return False, "Cancelled"
            if not ok:
                self.log_line.emit("Parallel GIF pass failed — falling back to single-stream encode…", "warning")

        if not ok:
            ok = True
            err = ""
            for idx, cmd in enumerate(plan.commands):
                ok, err = self._run_ffmpeg_cmd(
                    row_id, cmd, plan.expected_duration_sec, idx, len(plan.commands), label, end_pct=ff_end_pct
                )
                if not ok:
                    break

            # Automatic CPU fallback if hwaccel failed
            if not ok and plan.used_hwaccel and not self.isInterruptionRequested():
                self.log_line.emit(f"Hardware decode fallback to CPU for {src.name}…", "warning")
                cpu_opts = run_opts.copy()
                cpu_opts.hwaccel = "none"
                plan = build_conversion_plan(
                    src, out_path, cpu_opts, info=info, temp_dir=temp_dir, ffmpeg_exe=ff_exe, gifsicle_exe=gs_exe
                )
                ff_end_pct = 70.0 if (plan.needs_gifsicle and gs_exe) else 99.0
                ok = True
                err = ""
                for idx, cmd in enumerate(plan.commands):
                    ok, err = self._run_ffmpeg_cmd(
                        row_id, cmd, plan.expected_duration_sec, idx, len(plan.commands), label, end_pct=ff_end_pct
                    )
                    if not ok:
                        break

        if not ok:
            return False, err

        if plan.is_spritesheet:
            sp_files = sorted(temp_dir.glob("sp_frame_*.png"))
            if not sp_files:
                return False, "No frames extracted for sprite sheet."
            sp_items = [
                FrameItem(uid=i + 1, path=str(p), source_name=p.name, delay_ms=int(round(1000 / max(1.0, run_opts.fps))))
                for i, p in enumerate(sp_files)
            ]
            build_sprite_sheet(
                sp_items,
                out_path,
                cols=run_opts.sprite_columns,
                padding=run_opts.sprite_padding,
                bg_color=run_opts.sprite_bg_color,
                transparent=run_opts.sprite_transparent,
                export_json=run_opts.sprite_export_json,
            )
            return True, ""

        if plan.needs_gifsicle and gs_exe:
            ok, err = self._run_gifsicle(
                row_id,
                out_path,
                gs_exe,
                run_opts.gifsicle_opt_level,
                run_opts.lossy_level,
                start_pct=70.0,
                label_name=src.name,
            )
            if not ok:
                return False, err
        if plan.needs_pillow_post:
            apply_pillow_gif_postprocess(
                out_path,
                end_pause_ms=run_opts.end_pause_ms,
                loop_count=run_opts.loop_count,
                lossy_level=0 if gs_exe else run_opts.lossy_level,
                max_colors=run_opts.max_colors,
            )
        return True, ""

    def _process_item(self, row_id: int, src: Path, info: MediaInfo | None) -> tuple[bool, str]:
        if self.isInterruptionRequested():
            return False, "Cancelled"
        self.item_started.emit(row_id, src.name)
        t0 = time.monotonic()

        ff_exe = resolve_ffmpeg_executable(self.opts.ffmpeg_path)
        fp_exe = resolve_ffprobe_executable(self.opts.ffprobe_path, self.opts.ffmpeg_path)
        gs_exe = resolve_gifsicle_executable(self.opts.gifsicle_path)
        if not ff_exe:
            return False, "FFmpeg executable not found. Install FFmpeg in Advanced Settings -> Presets & System."

        if info is None or info.width <= 0:
            try:
                info = probe_media(src, ffprobe_exe=fp_exe, ffmpeg_exe=ff_exe)
            except Exception:
                pass

        raw_out = format_output_path(src, self.opts, info=info)
        is_seq = self.opts.output_format.startswith("frames_")
        final_out = resolve_collision_path(raw_out, self.opts.overwrite_mode, is_dir=is_seq)
        if final_out is None:
            self.log_line.emit(f"Skipped existing output: {raw_out.name}", "warning")
            return True, "Skipped"

        self.log_line.emit(f"▶ Converting {src.name} → {final_out.name}", "accent")
        temp_dir = Path(tempfile.mkdtemp(prefix="ilaria_gif_"))
        attempts = 1

        try:
            ok, err = self._execute_plan_once(
                row_id, src, final_out, self.opts, info, temp_dir, ff_exe, gs_exe, f"Converting {src.name}"
            )
            if not ok:
                return False, err

            # Target File Size Auto-Optimizer (GIF only)
            if self.opts.target_size_enabled and self.opts.output_format == "gif" and final_out.is_file():
                target_bytes = max(32 * 1024, int(self.opts.target_size_mb * 1024 * 1024))
                actual_bytes = final_out.stat().st_size
                if actual_bytes > target_bytes:
                    cur_opts = self.opts.copy()
                    base_fps = info.fps if (cur_opts.fps_mode == "source" and info and info.fps > 0) else cur_opts.fps
                    base_w = info.width if (cur_opts.resize_mode == "original" and info and info.width > 0) else cur_opts.resize_width
                    for step in range(1, 5):
                        if actual_bytes <= target_bytes or self.isInterruptionRequested():
                            break
                        attempts += 1
                        self.log_line.emit(
                            f"Target size auto-fit pass {step}: {format_bytes(actual_bytes)} > {format_bytes(target_bytes)}",
                            "warning",
                        )
                        if step == 1:
                            cur_opts.dedup_frames = True
                            cur_opts.palette_mode = "two_pass_diff"
                            cur_opts.diff_mode = "rectangle"
                            cur_opts.max_colors = min(cur_opts.max_colors, 128)
                            cur_opts.lossy_level = max(cur_opts.lossy_level, 65)
                            if cur_opts.dither not in ("none", "bayer"):
                                cur_opts.dither = "bayer"
                        elif step == 2:
                            cur_opts.max_colors = min(cur_opts.max_colors, 96)
                            cur_opts.lossy_level = max(cur_opts.lossy_level, 115)
                            cur_opts.fps_mode = "custom"
                            cur_opts.fps = min(float(base_fps), 12.0)
                        elif step == 3:
                            ratio = math.sqrt(target_bytes / max(1, actual_bytes)) * 0.88
                            cur_opts.resize_mode = "fit_width"
                            cur_opts.resize_width = max(160, int((base_w or 480) * ratio))
                            cur_opts.max_colors = 64
                            cur_opts.fps_mode = "custom"
                            cur_opts.fps = min(float(base_fps), 10.0)
                            cur_opts.lossy_level = 135
                        else:
                            cur_opts.resize_mode = "fit_width"
                            cur_opts.resize_width = max(120, int(cur_opts.resize_width * 0.72))
                            cur_opts.max_colors = 48
                            cur_opts.fps_mode = "custom"
                            cur_opts.fps = min(float(base_fps), 8.0)
                            cur_opts.lossy_level = 165

                        ok, err = self._execute_plan_once(
                            row_id, src, final_out, cur_opts, info, temp_dir, ff_exe, gs_exe,
                            f"Optimizing {src.name} (pass {step})",
                        )
                        if not ok:
                            return False, err
                        actual_bytes = final_out.stat().st_size if final_out.is_file() else actual_bytes

            out_bytes = 0
            out_w = 0
            out_h = 0
            out_frames = 0
            if is_seq and final_out.is_dir():
                files = list(final_out.glob("frame_*.*"))
                out_bytes = sum(f.stat().st_size for f in files)
                out_frames = len(files)
                if files:
                    with Image.open(files[0]) as im:
                        out_w, out_h = im.size
            elif final_out.is_file():
                out_bytes = final_out.stat().st_size
                if final_out.suffix.lower() in (".gif", ".webp", ".png"):
                    try:
                        with Image.open(final_out) as im:
                            out_w, out_h = im.size
                            out_frames = int(getattr(im, "n_frames", 1) or 1)
                    except Exception:
                        pass

            in_bytes = src.stat().st_size if src.is_file() else 0
            result = ConversionResult(
                source_path=str(src),
                output_path=str(final_out),
                success=True,
                input_bytes=in_bytes,
                output_bytes=out_bytes,
                elapsed_sec=time.monotonic() - t0,
                output_width=out_w,
                output_height=out_h,
                output_frames=out_frames,
                output_format=self.opts.output_format,
                attempts=attempts,
            )
            self.progress_updated.emit(row_id, 100.0, "—", "0s", f"Completed {final_out.name}")
            self.log_line.emit(f"✓ Saved {final_out.name} ({result.savings_summary()})", "ok")
            self.file_completed.emit(row_id, result)
            return True, "Done"
        except Exception as exc:
            return False, str(exc)
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

    def run(self):
        total = len(self.items)
        completed = 0
        cancelled = False
        workers = max(1, min(4, int(self.opts.max_concurrent_jobs)))

        if workers == 1 or total <= 1:
            for row_id, src, info in self.items:
                if self.isInterruptionRequested():
                    cancelled = True
                    self.item_finished.emit(row_id, False, "Cancelled")
                    continue
                ok, msg = self._process_item(row_id, src, info)
                if msg == "Cancelled":
                    cancelled = True
                if ok:
                    completed += 1
                else:
                    self.log_line.emit(f"✗ {src.name}: {msg}", "error")
                self.item_finished.emit(row_id, ok, msg)
        else:
            with ThreadPoolExecutor(max_workers=workers) as pool:
                fut_map = {
                    pool.submit(self._process_item, row_id, src, info): (row_id, src)
                    for row_id, src, info in self.items
                }
                for fut in as_completed(fut_map):
                    row_id, src = fut_map[fut]
                    try:
                        ok, msg = fut.result()
                    except Exception as exc:
                        ok, msg = False, str(exc)
                    if msg == "Cancelled":
                        cancelled = True
                    if ok:
                        completed += 1
                    else:
                        self.log_line.emit(f"✗ {src.name}: {msg}", "error")
                    self.item_finished.emit(row_id, ok, msg)

        if self.isInterruptionRequested():
            self._kill_all_active()
            cancelled = True
        self.batch_finished.emit(completed, total, cancelled)


class CompressWorker(ConvertWorker):
    """Dedicated worker for compressing GIFs (direct Gifsicle and/or smart non-upscaling FFmpeg)."""

    def __init__(
        self,
        items: list[tuple[int, Path, MediaInfo | None]],
        opts: GifOptions,
        config: dict,
        parent=None,
    ):
        super().__init__(items, opts, parent=parent)
        self.config = dict(config)

    def _run_direct_gifsicle(
        self,
        src: Path,
        out_path: Path,
        gs_exe: str,
        *,
        opt_level: int,
        lossy_level: int,
        colors: int,
        resize_fit_width: int,
        strip_metadata: bool,
        row_id: int = -1,
        label_name: str = "",
    ) -> tuple[bool, str]:
        if not gs_exe or not src.is_file():
            return False, "Gifsicle executable or source file missing."
        eff_opt = max(0, min(3, int(opt_level)))
        eff_lossy = max(0, int(lossy_level))
        cmd = [gs_exe]
        tags: list[str] = []
        if eff_opt > 0:
            cmd.append(f"-O{eff_opt}")
            tags.append(f"-O{eff_opt}")
        if eff_lossy > 0:
            cmd.append(f"--lossy={eff_lossy}")
            tags.append(f"lossy={eff_lossy}")
        if 2 <= colors < 256:
            cmd.extend(["--colors", str(int(colors))])
        if resize_fit_width > 0:
            cmd.extend(["--resize-fit-width", str(int(resize_fit_width))])
        if strip_metadata:
            cmd.extend(["--no-comments", "--no-names"])
        tmp_out = out_path.with_suffix(".cmp.tmp.gif")
        cmd.extend([str(src), "-o", str(tmp_out)])
        disp_name = label_name or src.name
        tag_str = " ".join(tags) or "copy"
        return self._run_gifsicle_process(
            cmd,
            tmp_out,
            out_path,
            row_id=row_id,
            start_pct=15.0,
            detail_prefix=f"Optimizing {disp_name} with Gifsicle ({tag_str})",
        )

    def _build_base_comp_options(self) -> GifOptions:
        comp_opts = GifOptions()
        for fld in (
            "output_dir",
            "save_next_to_source",
            "filename_pattern",
            "filename_template",
            "overwrite_mode",
            "ffmpeg_path",
            "ffprobe_path",
            "gifsicle_path",
            "max_concurrent_jobs",
            "copy_output_to_clipboard",
            "open_folder_after",
            "verbose",
        ):
            if hasattr(self.opts, fld):
                setattr(comp_opts, fld, getattr(self.opts, fld))
        comp_opts.output_format = "gif"
        return comp_opts

    def _process_item(self, row_id: int, src: Path, info: MediaInfo | None) -> tuple[bool, str]:
        if self.isInterruptionRequested():
            return False, "Cancelled"
        self.item_started.emit(row_id, src.name)
        t0 = time.monotonic()

        ff_exe = resolve_ffmpeg_executable(self.opts.ffmpeg_path)
        fp_exe = resolve_ffprobe_executable(self.opts.ffprobe_path, self.opts.ffmpeg_path)
        gs_exe = resolve_gifsicle_executable(self.opts.gifsicle_path)

        if info is None or info.width <= 0:
            try:
                info = probe_media(src, ffprobe_exe=fp_exe, ffmpeg_exe=ff_exe)
            except Exception:
                pass

        comp_opts = self._build_base_comp_options()
        raw_out = format_output_path(src, comp_opts, info=info)
        if src.suffix.lower() == ".gif" and not raw_out.stem.endswith("_compressed"):
            raw_out = raw_out.with_name(f"{raw_out.stem}_compressed.gif")
        final_out = resolve_collision_path(raw_out, comp_opts.overwrite_mode, is_dir=False)
        if final_out is None:
            self.log_line.emit(f"Skipped existing output: {raw_out.name}", "warning")
            return True, "Skipped"
        final_out.parent.mkdir(parents=True, exist_ok=True)

        engine_mode = str(self.config.get("engine_mode", "auto") or "auto").lower()
        lossy_level = max(0, min(200, int(self.config.get("lossy_level", 0) or 0)))
        colors = max(2, min(256, int(self.config.get("colors", 256) or 256)))
        raw_opt = self.config.get("opt_level", 2)
        opt_level = max(0, min(3, int(2 if raw_opt is None else raw_opt)))
        dither = str(self.config.get("dither", "bayer") or "bayer")
        drop_nth = int(self.config.get("drop_nth", 0) or 0)
        if drop_nth < 2:
            drop_nth = 0
        dedup = bool(self.config.get("dedup", False))
        strip_metadata = bool(self.config.get("strip_metadata", True))
        max_width = max(0, int(self.config.get("max_width", 0) or 0))
        max_fps = max(0.0, float(self.config.get("max_fps", 0.0) or 0.0))
        target_mb = max(0.0, float(self.config.get("target_size_mb", 0.0) or 0.0))

        src_w = info.width if (info and info.width > 0) else 0
        src_fps = info.fps if (info and info.fps > 0) else 0.0
        needs_downscale = bool(max_width > 0 and (src_w == 0 or src_w > max_width))
        needs_fps_cap = bool(max_fps > 0.0 and (src_fps == 0.0 or src_fps > max_fps + 0.15))
        needs_ffmpeg_filter = needs_fps_cap or (drop_nth >= 2) or dedup
        is_gif = src.suffix.lower() == ".gif"

        if engine_mode == "direct":
            if not is_gif:
                self.log_line.emit(f"{src.name} is not a GIF — using FFmpeg + Gifsicle re-encode.", "warning")
                use_direct = False
            elif not gs_exe:
                return False, "Gifsicle is not installed. Install it in Advanced Settings -> Presets & System."
            else:
                use_direct = True
        elif engine_mode == "auto":
            use_direct = bool(is_gif and gs_exe and not needs_ffmpeg_filter and not needs_downscale)
        else:
            use_direct = False

        if not use_direct and not ff_exe:
            return False, "FFmpeg executable not found. Install FFmpeg in Advanced Settings -> Presets & System."

        comp_opts.resize_mode = "fit_width" if needs_downscale else "original"
        comp_opts.resize_width = max_width if needs_downscale else 0
        comp_opts.fps_mode = "custom" if needs_fps_cap else "source"
        comp_opts.fps = max_fps if needs_fps_cap else (src_fps if src_fps > 0 else 30.0)
        comp_opts.drop_every_nth = drop_nth
        comp_opts.dedup_frames = dedup
        comp_opts.max_colors = colors
        comp_opts.dither = dither
        comp_opts.bayer_scale = 3
        comp_opts.palette_mode = "two_pass_full"
        comp_opts.gifsicle_opt_level = opt_level
        comp_opts.lossy_level = lossy_level
        comp_opts.strip_metadata = strip_metadata
        comp_opts.target_size_enabled = target_mb > 0.0
        comp_opts.target_size_mb = target_mb if target_mb > 0.0 else 8.0

        temp_dir = Path(tempfile.mkdtemp(prefix="ilaria_cmp_"))
        attempts = 1
        in_bytes = src.stat().st_size if src.is_file() else 0

        try:
            if use_direct:
                self.log_line.emit(f"▶ Compressing (Direct Gifsicle) {src.name} → {final_out.name}", "accent")
                ok, err = self._run_direct_gifsicle(
                    src,
                    final_out,
                    gs_exe,
                    opt_level=opt_level,
                    lossy_level=lossy_level,
                    colors=colors,
                    resize_fit_width=max_width if needs_downscale else 0,
                    strip_metadata=strip_metadata,
                    row_id=row_id,
                    label_name=src.name,
                )
                if not ok:
                    return False, err
                if (
                    lossy_level == 0
                    and colors == 256
                    and not needs_downscale
                    and final_out.is_file()
                    and in_bytes > 0
                    and final_out.stat().st_size > in_bytes
                ):
                    shutil.copy2(src, final_out)
                    self.log_line.emit("Source GIF is already maximally optimized — kept original bytes.", "info")
            else:
                self.log_line.emit(f"▶ Compressing (FFmpeg + Gifsicle) {src.name} → {final_out.name}", "accent")
                ok, err = self._execute_plan_once(
                    row_id, src, final_out, comp_opts, info, temp_dir, ff_exe, gs_exe, f"Compressing {src.name}"
                )
                if not ok:
                    return False, err

            if target_mb > 0.0 and final_out.is_file():
                target_bytes = max(32 * 1024, int(target_mb * 1024 * 1024))
                actual_bytes = final_out.stat().st_size
                if actual_bytes > target_bytes:
                    if use_direct and (engine_mode == "direct" or not ff_exe):
                        for step, (s_lossy, s_colors, s_scale) in enumerate(
                            ((65, min(colors, 160), 0), (115, min(colors, 112), 0), (150, 80, 0.78), (185, 48, 0.62)),
                            start=1,
                        ):
                            if actual_bytes <= target_bytes or self.isInterruptionRequested():
                                break
                            attempts += 1
                            self.log_line.emit(
                                f"Target size auto-fit pass {step}: {format_bytes(actual_bytes)} > {format_bytes(target_bytes)}",
                                "warning",
                            )
                            fit_w = int((src_w or max_width or 480) * s_scale) if s_scale > 0 else (max_width if needs_downscale else 0)
                            if src_w > 0 and fit_w > src_w:
                                fit_w = src_w
                            ok, err = self._run_direct_gifsicle(
                                src,
                                final_out,
                                gs_exe,
                                opt_level=2,
                                lossy_level=max(lossy_level, s_lossy),
                                colors=s_colors,
                                resize_fit_width=max(120, fit_w) if fit_w > 0 else 0,
                                strip_metadata=True,
                                row_id=row_id,
                                label_name=src.name,
                            )
                            if not ok:
                                return False, err
                            actual_bytes = final_out.stat().st_size if final_out.is_file() else actual_bytes
                    elif ff_exe:
                        cur_opts = comp_opts.copy()
                        base_fps = src_fps if (cur_opts.fps_mode == "source" and src_fps > 0) else cur_opts.fps
                        if src_fps > 0:
                            base_fps = min(base_fps, src_fps)
                        base_w = src_w if (cur_opts.resize_mode == "original" and src_w > 0) else (cur_opts.resize_width or src_w)
                        if src_w > 0 and base_w > 0:
                            base_w = min(base_w, src_w)

                        for step in range(1, 5):
                            if actual_bytes <= target_bytes or self.isInterruptionRequested():
                                break
                            attempts += 1
                            self.log_line.emit(
                                f"Target size auto-fit pass {step}: {format_bytes(actual_bytes)} > {format_bytes(target_bytes)}",
                                "warning",
                            )
                            if step == 1:
                                cur_opts.dedup_frames = True
                                cur_opts.palette_mode = "two_pass_diff"
                                cur_opts.diff_mode = "rectangle"
                                cur_opts.max_colors = min(cur_opts.max_colors, 128)
                                cur_opts.lossy_level = max(cur_opts.lossy_level, 65)
                                if cur_opts.dither not in ("none", "bayer"):
                                    cur_opts.dither = "bayer"
                            elif step == 2:
                                cur_opts.max_colors = min(cur_opts.max_colors, 96)
                                cur_opts.lossy_level = max(cur_opts.lossy_level, 115)
                                cap_fps = min(float(base_fps or 12.0), 12.0)
                                if src_fps > 0:
                                    cap_fps = min(cap_fps, src_fps)
                                cur_opts.fps_mode = "custom"
                                cur_opts.fps = cap_fps
                            elif step == 3:
                                ratio = math.sqrt(target_bytes / max(1, actual_bytes)) * 0.88
                                tgt_w = max(160, int((base_w or 480) * ratio))
                                if src_w > 0:
                                    tgt_w = min(src_w, tgt_w)
                                cur_opts.resize_mode = "fit_width"
                                cur_opts.resize_width = tgt_w
                                cur_opts.max_colors = 64
                                cap_fps = min(float(base_fps or 10.0), 10.0)
                                if src_fps > 0:
                                    cap_fps = min(cap_fps, src_fps)
                                cur_opts.fps_mode = "custom"
                                cur_opts.fps = cap_fps
                                cur_opts.lossy_level = 135
                            else:
                                tgt_w = max(120, int((cur_opts.resize_width or base_w or 360) * 0.72))
                                if src_w > 0:
                                    tgt_w = min(src_w, tgt_w)
                                cur_opts.resize_mode = "fit_width"
                                cur_opts.resize_width = tgt_w
                                cur_opts.max_colors = 48
                                cap_fps = min(float(base_fps or 8.0), 8.0)
                                if src_fps > 0:
                                    cap_fps = min(cap_fps, src_fps)
                                cur_opts.fps_mode = "custom"
                                cur_opts.fps = cap_fps
                                cur_opts.lossy_level = 165

                            ok, err = self._execute_plan_once(
                                row_id, src, final_out, cur_opts, info, temp_dir, ff_exe, gs_exe,
                                f"Compressing {src.name} (pass {step})",
                            )
                            if not ok:
                                return False, err
                            actual_bytes = final_out.stat().st_size if final_out.is_file() else actual_bytes

            out_bytes = final_out.stat().st_size if final_out.is_file() else 0
            out_w = 0
            out_h = 0
            out_frames = 0
            if final_out.is_file():
                try:
                    with Image.open(final_out) as im:
                        out_w, out_h = im.size
                        out_frames = int(getattr(im, "n_frames", 1) or 1)
                except Exception:
                    pass

            result = ConversionResult(
                source_path=str(src),
                output_path=str(final_out),
                success=True,
                input_bytes=in_bytes,
                output_bytes=out_bytes,
                elapsed_sec=time.monotonic() - t0,
                output_width=out_w,
                output_height=out_h,
                output_frames=out_frames,
                output_format="gif",
                attempts=attempts,
            )
            self.progress_updated.emit(row_id, 100.0, "—", "0s", f"Compressed {final_out.name}")
            self.log_line.emit(f"✓ Compressed {final_out.name} ({result.savings_summary()})", "ok")
            self.file_completed.emit(row_id, result)
            return True, "Done"
        except Exception as exc:
            return False, str(exc)
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)


class FrameTaskWorker(QThread):
    progress_text = Signal(str)
    frames_ready = Signal(list)
    result_ready = Signal(object)
    failed = Signal(str)

    def __init__(self, task: str, kwargs: dict, parent=None):
        super().__init__(parent)
        self.task = task
        self.kwargs = kwargs

    def run(self):
        try:
            if self.task == "extract":
                self.progress_text.emit("Extracting frames…")
                frames = extract_all_frames(**self.kwargs)
                self.frames_ready.emit(frames)
            elif self.task == "build":
                self.progress_text.emit("Building animation from frames…")
                res = build_animation_from_frames(**self.kwargs)
                if res.success:
                    self.result_ready.emit(res)
                else:
                    self.failed.emit(res.error or "Failed to build animation.")
            elif self.task == "export_frames":
                self.progress_text.emit("Exporting frames…")
                out = export_frames(**self.kwargs)
                self.result_ready.emit(ConversionResult(source_path="Frames", output_path=str(out), success=True))
            elif self.task == "make_sprite":
                self.progress_text.emit("Building sprite sheet…")
                sp_path, json_path = build_sprite_sheet(**self.kwargs)
                out_bytes = sp_path.stat().st_size if sp_path.is_file() else 0
                self.result_ready.emit(
                    ConversionResult(
                        source_path="Sprite Sheet",
                        output_path=str(sp_path),
                        success=True,
                        output_bytes=out_bytes,
                        output_format="spritesheet",
                        error=str(json_path or ""),
                    )
                )
            elif self.task == "cut_sprite":
                self.progress_text.emit("Slicing sprite sheet…")
                frames = cut_sprite_sheet(**self.kwargs)
                self.frames_ready.emit(frames)
            elif self.task == "combine":
                self.progress_text.emit("Combining media files…")
                res = combine_media_files(**self.kwargs)
                if res.success:
                    self.result_ready.emit(res)
                else:
                    self.failed.emit(res.error or "Failed to combine media.")
        except Exception as exc:
            self.failed.emit(str(exc))


_WINGET_UP_TO_DATE_CODES = {-1978335189, 2316632107, -1978335215, 2316632081}


class UtilityWorker(QThread):
    output_line = Signal(str, str)
    finished_report = Signal(bool, str)

    def __init__(self, action: str, mode: str = "upgrade", parent=None):
        super().__init__(parent)
        self.action = (action or "").strip().lower()
        self.mode = (mode or "upgrade").strip().lower()

    def _run_subprocess_step(self, cmd: list[str], title: str) -> tuple[bool, str]:
        self.output_line.emit(f"▶ {title}…", "accent")
        lines: list[str] = []
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=_utf8_env(),
            creationflags=_NO_WINDOW,
        )
        try:
            if proc.stdout is not None:
                for ln in proc.stdout:
                    if self.isInterruptionRequested():
                        kill_process_tree(proc.pid)
                        return False, f"{title} cancelled."
                    s = ln.rstrip("\r\n")
                    if s:
                        lines.append(s)
                        self.output_line.emit(s, "info")
            rc = proc.wait()
        finally:
            if proc.stdout is not None:
                try:
                    proc.stdout.close()
                except Exception:
                    pass

        joined = "\n".join(lines).lower()
        if rc == 0:
            return True, f"{title} completed."
        if rc in _WINGET_UP_TO_DATE_CODES or "no available upgrade found" in joined or "already installed" in joined:
            return True, f"{title}: already up to date."
        return False, f"{title} failed (code {rc})."

    def _run_single_action(self, action: str, mode: str) -> tuple[bool, str]:
        if self.isInterruptionRequested():
            return False, "Cancelled."
        if action == "gifsicle":
            verb = "Downloading" if mode == "install" else "Updating"
            self.output_line.emit(f"▶ {verb} Gifsicle…", "accent")
            try:
                path = download_and_install_gifsicle(log_cb=lambda msg: self.output_line.emit(msg, "info"))
                return True, f"Gifsicle ready at {path}"
            except Exception as exc:
                return False, f"Gifsicle failed: {exc}"

        wg = resolve_winget_executable()
        cmd, title = build_tool_manage_command(action, mode=mode, winget_exe=wg)
        if not cmd:
            if action in ("ffmpeg", "ffprobe"):
                self.output_line.emit("▶ Downloading portable FFmpeg & FFprobe…", "accent")
                try:
                    path = download_and_install_ffmpeg_portable(log_cb=lambda msg: self.output_line.emit(msg, "info"))
                    return True, f"FFmpeg & FFprobe ready at {path.parent}"
                except Exception as exc:
                    return False, f"FFmpeg download failed: {exc}"
            return False, title
        ok, msg = self._run_subprocess_step(cmd, title)
        if not ok and action in ("ffmpeg", "ffprobe") and mode == "install" and not self.isInterruptionRequested():
            self.output_line.emit("WinGet install failed — falling back to portable FFmpeg download…", "warning")
            try:
                path = download_and_install_ffmpeg_portable(log_cb=lambda msg: self.output_line.emit(msg, "info"))
                return True, f"FFmpeg & FFprobe ready at {path.parent}"
            except Exception as exc:
                return False, f"{msg} ({exc})"
        return ok, msg

    def run(self):
        try:
            if self.action == "download_missing":
                missing: list[str] = []
                if not resolve_ffmpeg_executable() or not resolve_ffprobe_executable():
                    missing.append("ffmpeg")
                if not resolve_gifsicle_executable():
                    missing.append("gifsicle")
                try:
                    import PIL  # noqa: F401
                except Exception:
                    missing.append("pillow")
                if not missing:
                    self.finished_report.emit(True, "All environment tools are already installed.")
                    return
                failures: list[str] = []
                for item in missing:
                    ok, msg = self._run_single_action(item, "install")
                    self.output_line.emit(msg, "ok" if ok else "error")
                    if not ok:
                        failures.append(msg)
                if failures:
                    self.finished_report.emit(False, f"Completed with errors: {failures[-1]}")
                else:
                    self.finished_report.emit(True, f"Installed missing environment(s): {', '.join(missing)}.")
                return

            if self.action == "update_all":
                failures = []
                for item in ("ffmpeg", "pillow", "gifsicle"):
                    if self.isInterruptionRequested():
                        self.finished_report.emit(False, "Cancelled.")
                        return
                    ok, msg = self._run_single_action(item, "upgrade")
                    self.output_line.emit(msg, "ok" if ok else "error")
                    if not ok:
                        failures.append(msg)
                if failures:
                    self.finished_report.emit(False, f"Update All finished with errors: {failures[-1]}")
                else:
                    self.finished_report.emit(True, "All tools (FFmpeg, FFprobe, Pillow, Gifsicle) updated.")
                return

            ok, msg = self._run_single_action(self.action, self.mode)
            self.finished_report.emit(ok, msg)
        except Exception as exc:
            self.finished_report.emit(False, f"Utility error: {exc}")
