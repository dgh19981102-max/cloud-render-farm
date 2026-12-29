# CloudRenderFarm 🚀

**Zero-dependency, multi-core cloud HTML5 + Playwright + FFmpeg video render farm.**

Stop melting your laptop or crashing `libx264` with OOM errors. Spin up an hourly 16-core dedicated CPU Linux box (Vultr / Hetzner / AWS), shard any deterministic HTML5/Canvas/WebGL animation across all 16 cores via native SSH/SCP, encode at **100+ FPS (1080p)**, pull back the finished MP4, and pay **less than \$0.01 per 5-minute 1080p video**.

## Real Measured Benchmark (Local PC vs 16-Core Cloud Node)

Workload: **720 frames** (30s @ 24fps, `1920×1080` Canvas 160-particle mesh + glass HUD) via `python -m cloud_render_farm bench-vs-cloud`:

| Metric | Local Windows PC (2 workers*) | Vultr 16-Core AMD EPYC-Rome (16 workers) |
|---|---:|---:|
| **720-Frame Render Time** | `47.34 s` | **`7.18 s`** (**`6.6x` faster**) |
| **Effective Throughput** | `15.21 fps` | **`100.34 fps`** (4.18× real-time) |
| **Projected 5-Min 1080p Video** | `473.4 s` (~7m 53s) | **`71.8 s`** (~1m 12s) |
| **Hourly Cloud Rate** | — | `$0.48 / hr` |
| **Cost per 5-Min 1080p Video** | — | **`$0.0096`** (**`104.5` videos / $1**) |

*\*Running 4 concurrent Edge + x264 workers on the local machine triggered `x264 [error]: malloc of size 6572903 failed` OOM; capping local to 2 workers succeeded cleanly, while the 32 GB RAM cloud node sustained all 16 parallel Chromium + FFmpeg shards effortlessly.*

## Quick Start

```bash
pip install -e .
pytest -v

# Probe remote cloud node specs over SSH
python -m cloud_render_farm probe --host <YOUR_SERVER_IP> --key ~/.ssh/id_ed25519

# Run identical 1080p benchmark locally vs 16-core cloud node
python -m cloud_render_farm bench-vs-cloud \
  --host <YOUR_SERVER_IP> \
  --local-workers 2 \
  --cloud-workers 16 \
  --duration 30 \
  --hourly-rate 0.48
```

## License

MIT — Built by **Petter AI Lab**.
