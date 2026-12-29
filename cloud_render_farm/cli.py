"""CLI for CloudRenderFarm: local render, cloud probe, and local-vs-cloud benchmark."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .config import FarmNode, RenderConfig
from .renderer import render_sharded_video
from .ssh_farm import probe_node, run_ssh, upload_path


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="cloud-render-farm",
        description="Zero-dependency multi-core cloud HTML5 + Playwright + FFmpeg render farm.",
    )
    sub = p.add_subparsers(dest="cmd", required=True)

    p_loc = sub.add_parser("bench-local", help="Run standardized 1080p stress render locally.")
    p_loc.add_argument("--workers", type=int, default=4)
    p_loc.add_argument("--duration", type=float, default=30.0)
    p_loc.add_argument("--fps", type=int, default=24)
    p_loc.add_argument("--label", default="local")
    p_loc.add_argument("--hourly-rate", type=float, default=0.0)
    p_loc.add_argument("-o", "--output", default="bench_output.mp4")
    p_loc.add_argument("--json-out", default=None)

    p_probe = sub.add_parser("probe", help="Inspect a remote SSH cloud render node.")
    p_probe.add_argument("--host", required=True)
    p_probe.add_argument("--user", default="root")
    p_probe.add_argument("--key", default="~/.ssh/id_ed25519")

    p_vs = sub.add_parser("bench-vs-cloud", help="Run identical 1080p benchmark locally vs remote Vultr/cloud node.")
    p_vs.add_argument("--host", required=True)
    p_vs.add_argument("--user", default="root")
    p_vs.add_argument("--key", default="~/.ssh/id_ed25519")
    p_vs.add_argument("--local-workers", type=int, default=4)
    p_vs.add_argument("--cloud-workers", type=int, default=16)
    p_vs.add_argument("--duration", type=float, default=30.0)
    p_vs.add_argument("--hourly-rate", type=float, default=0.48)
    p_vs.add_argument("--report", default="benchmark_results.json")

    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    stage_html = str(Path(__file__).with_name("benchmark_stage.html"))

    if args.cmd == "bench-local":
        cfg = RenderConfig(
            stage_html=stage_html,
            output_mp4=args.output,
            duration_sec=args.duration,
            fps=args.fps,
            workers=args.workers,
        )
        m = render_sharded_video(cfg, label=args.label, hourly_rate_usd=args.hourly_rate)
        payload = m.to_dict()
        if args.json_out:
            Path(args.json_out).write_text(json.dumps(payload, indent=2), encoding="utf-8")
        print(json.dumps(payload, indent=2))
        return 0

    if args.cmd == "probe":
        node = FarmNode(host=args.host, user=args.user, identity_file=args.key)
        print(json.dumps(probe_node(node), indent=2))
        return 0

    if args.cmd == "bench-vs-cloud":
        node = FarmNode(
            host=args.host,
            user=args.user,
            identity_file=args.key,
            hourly_rate_usd=args.hourly_rate,
        )
        print("=== 1/3 Running Local 1080p Stress Benchmark ===", flush=True)
        local_cfg = RenderConfig(
            stage_html=stage_html,
            output_mp4="bench_local_1080p.mp4",
            duration_sec=args.duration,
            fps=24,
            workers=args.local_workers,
        )
        local_m = render_sharded_video(local_cfg, label="local_pc", hourly_rate_usd=0.0)
        print(f"[LOCAL] {local_m.total_frames} frames in {local_m.wall_time_sec}s ({local_m.effective_fps} fps)", flush=True)

        print("=== 2/3 Syncing Package to Cloud Node & Running Cloud Benchmark ===", flush=True)
        run_ssh(node, "mkdir -p /root/render_farm/cloud-render-farm")
        pkg_root = Path(__file__).resolve().parent.parent
        upload_path(node, pkg_root / "cloud_render_farm", "/root/render_farm/cloud-render-farm/", recursive=True)

        remote_cmd = (
            f"cd /root/render_farm/cloud-render-farm && "
            f"{node.remote_python} -m cloud_render_farm bench-local "
            f"--workers {args.cloud_workers} --duration {args.duration} --fps 24 "
            f"--label cloud_vultr_{args.cloud_workers}c --hourly-rate {args.hourly_rate} "
            f"-o /tmp/bench_cloud_1080p.mp4"
        )
        cloud_json = run_ssh(node, remote_cmd, timeout=300).strip()
        cloud_m = json.loads(cloud_json)
        print(f"[CLOUD] {cloud_m['total_frames']} frames in {cloud_m['wall_time_sec']}s ({cloud_m['effective_fps']} fps)", flush=True)

        speedup = round(local_m.wall_time_sec / max(cloud_m["wall_time_sec"], 0.001), 2)
        report = {
            "summary": {
                "workload": f"{local_m.total_frames} frames ({args.duration:.0f}s @ 24fps, 1920x1080)",
                "speedup_factor": speedup,
                "local_wall_sec": local_m.wall_time_sec,
                "cloud_wall_sec": cloud_m["wall_time_sec"],
                "local_projected_5min_sec": local_m.projected_5min_sec,
                "cloud_projected_5min_sec": cloud_m["projected_5min_sec"],
                "time_saved_per_5min_video_sec": round(local_m.projected_5min_sec - cloud_m["projected_5min_sec"], 2),
                "cloud_hourly_rate_usd": args.hourly_rate,
                "cost_per_5min_video_usd": cloud_m["cost_per_5min_video_usd"],
                "videos_per_dollar": round(1.0 / max(cloud_m["cost_per_5min_video_usd"], 1e-6), 1),
            },
            "local": local_m.to_dict(),
            "cloud": cloud_m,
        }
        Path(args.report).write_text(json.dumps(report, indent=2), encoding="utf-8")
        print("=== 3/3 Benchmark Saved ===", flush=True)
        print(json.dumps(report["summary"], indent=2))
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
