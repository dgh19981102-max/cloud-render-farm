"""Unit tests for CloudRenderFarm sharding, unit economics, and config."""

from __future__ import annotations

import pytest

from cloud_render_farm.config import FarmNode, RenderConfig, compute_cost_per_video
from cloud_render_farm.sharding import build_shards


def test_build_shards_exact_coverage_no_gaps() -> None:
    shards = build_shards(total_frames=720, workers=16)
    assert len(shards) == 16
    assert shards[0].start_frame == 0
    assert shards[-1].end_frame == 720
    assert sum(s.frame_count for s in shards) == 720
    for a, b in zip(shards, shards[1:]):
        assert a.end_frame == b.start_frame


def test_build_shards_uneven_frames_balanced() -> None:
    shards = build_shards(total_frames=100, workers=16)
    counts = [s.frame_count for s in shards]
    assert sum(counts) == 100
    assert max(counts) - min(counts) <= 1


def test_build_shards_caps_workers_at_total_frames() -> None:
    shards = build_shards(total_frames=5, workers=16)
    assert len(shards) == 5


def test_build_shards_rejects_invalid_inputs() -> None:
    with pytest.raises(ValueError):
        build_shards(0, 4)
    with pytest.raises(ValueError):
        build_shards(100, 0)


def test_unit_economics_cost_per_video() -> None:
    # 75 seconds on a $0.48/hr 16-core server = $0.01 per 5-min 1080p video
    assert compute_cost_per_video(75.0, 0.48) == pytest.approx(0.01, rel=1e-4)
    assert compute_cost_per_video(0.0, 0.48) == 0.0


def test_render_config_total_frames_and_node_defaults() -> None:
    cfg = RenderConfig(stage_html="stage.html", output_mp4="out.mp4", duration_sec=30.0, fps=24, workers=16)
    assert cfg.total_frames == 720
    node = FarmNode(host="144.202.107.221")
    assert node.user == "root"
    assert node.port == 22
