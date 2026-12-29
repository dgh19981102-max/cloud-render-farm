"""Configuration models and cloud unit-economics calculators."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True)
class FarmNode:
    """SSH-accessible cloud render worker node."""

    host: str
    user: str = "root"
    port: int = 22
    identity_file: str | None = None
    remote_python: str = "/root/render_farm/venv/bin/python"
    remote_workdir: str = "/root/render_farm/jobs"
    hourly_rate_usd: float = 0.48


@dataclass(frozen=True)
class RenderConfig:
    """Deterministic frame-accurate video rendering configuration."""

    stage_html: str
    output_mp4: str
    width: int = 1920
    height: int = 1080
    fps: int = 24
    duration_sec: float = 30.0
    workers: int = 4
    crf: int = 19
    preset: str = "fast"
    jpeg_quality: int = 88

    @property
    def total_frames(self) -> int:
        return max(1, int(round(self.duration_sec * self.fps)))


@dataclass
class RenderMetrics:
    """Measured wall-clock render metrics for local vs cloud comparison."""

    label: str
    cpu_model: str
    vcpus: int
    workers: int
    width: int
    height: int
    fps: int
    total_frames: int
    duration_sec: float
    wall_time_sec: float
    effective_fps: float
    projected_5min_sec: float
    hourly_rate_usd: float
    cost_per_5min_video_usd: float
    output_size_mb: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def compute_cost_per_video(wall_time_sec: float, hourly_rate_usd: float) -> float:
    """Compute exact cloud compute cost in USD for a render duration."""
    if wall_time_sec <= 0 or hourly_rate_usd <= 0:
        return 0.0
    return round((wall_time_sec / 3600.0) * hourly_rate_usd, 5)
