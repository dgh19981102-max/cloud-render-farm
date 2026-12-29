"""Cross-platform multi-core Playwright + CDP + FFmpeg sharded renderer."""

from __future__ import annotations

import base64
from concurrent.futures import ProcessPoolExecutor, as_completed
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Any

from .config import RenderConfig, RenderMetrics, compute_cost_per_video
from .sharding import FrameShard, build_shards


def resolve_ffmpeg() -> str:
    """Find system ffmpeg first, falling back to imageio_ffmpeg."""
    found = shutil.which("ffmpeg")
    if found:
        return found
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def detect_cpu_info() -> tuple[str, int]:
    """Return (cpu_model, logical_vcpus) across Linux and Windows."""
    vcpus = os.cpu_count() or 1
    if sys.platform.startswith("linux"):
        try:
            for line in Path("/proc/cpuinfo").read_text(encoding="utf-8", errors="ignore").splitlines():
                if line.lower().startswith("model name"):
                    return line.split(":", 1)[1].strip(), vcpus
        except OSError:
            pass
    elif sys.platform == "win32":
        try:
            out = subprocess.check_output(
                ["powershell", "-NoProfile", "-Command", "(Get-CimInstance Win32_Processor | Select-Object -First 1 -ExpandProperty Name)"],
                text=True,
                stderr=subprocess.DEVNULL,
                timeout=8,
            ).strip()
            if out:
                return out, vcpus
        except Exception:
            pass
    return platform.processor() or platform.machine(), vcpus


def _render_shard(job: dict[str, Any]) -> tuple[int, str, float]:
    """Worker process: render a contiguous frame shard into an MP4 segment."""
    from playwright.sync_api import sync_playwright

    shard_id: int = job["shard_id"]
    start_frame: int = job["start_frame"]
    end_frame: int = job["end_frame"]
    total_frames: int = job["total_frames"]
    fps: int = job["fps"]
    width: int = job["width"]
    height: int = job["height"]
    stage_url: str = job["stage_url"]
    out_mp4: str = job["out_mp4"]
    log_path: str = job["log_path"]
    ffmpeg_exe: str = job["ffmpeg_exe"]
    crf: int = job["crf"]
    preset: str = job["preset"]
    jpeg_quality: int = job["jpeg_quality"]

    t0 = time.perf_counter()
    cmd = [
        ffmpeg_exe, "-y", "-loglevel", "error",
        "-f", "image2pipe", "-vcodec", "mjpeg", "-framerate", str(fps), "-i", "-",
        "-c:v", "libx264", "-preset", preset, "-crf", str(crf),
        "-pix_fmt", "yuv420p", "-r", str(fps),
        "-threads", "2",
        out_mp4,
    ]

    launch_kwargs: dict[str, Any] = {"headless": True}
    if sys.platform == "win32":
        launch_kwargs["channel"] = "msedge"
    else:
        launch_kwargs["args"] = [
            "--no-sandbox",
            "--disable-dev-shm-usage",
            "--disable-gpu-sandbox",
        ]

    with open(log_path, "wb") as logf:
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=logf)
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(**launch_kwargs)
                ctx = browser.new_context(viewport={"width": width, "height": height}, device_scale_factor=1)
                page = ctx.new_page()
                page.goto(stage_url, wait_until="load")
                page.wait_for_timeout(150)
                cdp = ctx.new_cdp_session(page)
                total_dur = total_frames / float(fps)

                for fidx in range(start_frame, end_frame):
                    t_sec = fidx / float(fps)
                    page.evaluate(
                        "([f, tf, t, dur]) => window.renderBenchFrame(f, tf, t, dur)",
                        [fidx, total_frames, t_sec, total_dur],
                    )
                    shot = cdp.send("Page.captureScreenshot", {"format": "jpeg", "quality": jpeg_quality})
                    assert proc.stdin is not None
                    proc.stdin.write(base64.b64decode(shot["data"]))
                browser.close()
        except Exception as exc:
            if proc.stdin:
                try:
                    proc.stdin.close()
                except Exception:
                    pass
            proc.wait()
            logf.flush()
            err_txt = Path(log_path).read_text(encoding="utf-8", errors="ignore")
            raise RuntimeError(f"Shard {shard_id} failed: {exc} | ffmpeg_log={err_txt}") from exc
        else:
            if proc.stdin:
                proc.stdin.close()
            rc = proc.wait()

    if rc != 0:
        err_txt = Path(log_path).read_text(encoding="utf-8", errors="ignore")
        raise RuntimeError(f"FFmpeg failed on shard {shard_id} (rc={rc}): {err_txt}")
    return shard_id, out_mp4, time.perf_counter() - t0


def render_sharded_video(
    cfg: RenderConfig,
    *,
    label: str = "local",
    hourly_rate_usd: float = 0.0,
) -> RenderMetrics:
    """Render full HTML5 animation across `cfg.workers` parallel workers and concat losslessly."""
    ffmpeg_exe = resolve_ffmpeg()
    cpu_model, vcpus = detect_cpu_info()
    stage_uri = Path(cfg.stage_html).resolve().as_uri()
    out_path = Path(cfg.output_mp4).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    shards: list[FrameShard] = build_shards(cfg.total_frames, cfg.workers)
    t_start = time.perf_counter()

    with tempfile.TemporaryDirectory(prefix="crf_shards_") as tmpdir:
        jobs = [
            {
                "shard_id": sh.shard_id,
                "start_frame": sh.start_frame,
                "end_frame": sh.end_frame,
                "total_frames": cfg.total_frames,
                "fps": cfg.fps,
                "width": cfg.width,
                "height": cfg.height,
                "stage_url": stage_uri,
                "out_mp4": os.path.join(tmpdir, f"shard_{sh.shard_id:03d}.mp4"),
                "log_path": os.path.join(tmpdir, f"shard_{sh.shard_id:03d}.log"),
                "ffmpeg_exe": ffmpeg_exe,
                "crf": cfg.crf,
                "preset": cfg.preset,
                "jpeg_quality": cfg.jpeg_quality,
            }
            for sh in shards
        ]

        results: dict[int, str] = {}
        with ProcessPoolExecutor(max_workers=len(shards)) as pool:
            futs = [pool.submit(_render_shard, j) for j in jobs]
            for fut in as_completed(futs):
                sid, seg_path, _ = fut.result()
                results[sid] = seg_path

        concat_file = os.path.join(tmpdir, "concat.txt")
        with open(concat_file, "w", encoding="utf-8") as cf:
            for sid in range(len(shards)):
                norm = results[sid].replace("\\", "/")
                cf.write(f"file '{norm}'\n")

        merge_log = os.path.join(tmpdir, "merge.log")
        with open(merge_log, "wb") as lf:
            subprocess.run(
                [
                    ffmpeg_exe, "-y", "-loglevel", "error",
                    "-f", "concat", "-safe", "0", "-i", concat_file,
                    "-c", "copy", "-movflags", "+faststart",
                    str(out_path),
                ],
                stderr=lf,
                check=True,
            )

    wall_time = time.perf_counter() - t_start
    eff_fps = cfg.total_frames / max(wall_time, 1e-6)
    projected_5min = (300.0 * cfg.fps) / max(eff_fps, 1e-6)
    cost_5min = compute_cost_per_video(projected_5min, hourly_rate_usd)
    size_mb = out_path.stat().st_size / (1024 * 1024)

    return RenderMetrics(
        label=label,
        cpu_model=cpu_model,
        vcpus=vcpus,
        workers=len(shards),
        width=cfg.width,
        height=cfg.height,
        fps=cfg.fps,
        total_frames=cfg.total_frames,
        duration_sec=cfg.duration_sec,
        wall_time_sec=round(wall_time, 3),
        effective_fps=round(eff_fps, 2),
        projected_5min_sec=round(projected_5min, 2),
        hourly_rate_usd=hourly_rate_usd,
        cost_per_5min_video_usd=cost_5min,
        output_size_mb=round(size_mb, 3),
    )
