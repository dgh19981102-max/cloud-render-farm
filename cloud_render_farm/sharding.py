"""Deterministic frame-range sharding for zero-gap, zero-overlap parallel rendering."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class FrameShard:
    shard_id: int
    start_frame: int  # inclusive
    end_frame: int    # exclusive

    @property
    def frame_count(self) -> int:
        return self.end_frame - self.start_frame


def build_shards(total_frames: int, workers: int) -> list[FrameShard]:
    """Split [0, total_frames) evenly across up to `workers` contiguous shards."""
    if total_frames <= 0:
        raise ValueError("total_frames must be positive")
    if workers <= 0:
        raise ValueError("workers must be positive")

    actual_workers = min(total_frames, workers)
    base = total_frames // actual_workers
    rem = total_frames % actual_workers

    shards: list[FrameShard] = []
    cursor = 0
    for idx in range(actual_workers):
        size = base + (1 if idx < rem else 0)
        shards.append(FrameShard(shard_id=idx, start_frame=cursor, end_frame=cursor + size))
        cursor += size
    return shards
