"""CloudRenderFarm — Zero-dependency multi-core cloud HTML5 + Playwright + FFmpeg render farm."""

from .config import FarmNode, RenderConfig, RenderMetrics
from .sharding import FrameShard, build_shards

__all__ = [
    "FarmNode",
    "FrameShard",
    "RenderConfig",
    "RenderMetrics",
    "build_shards",
]
__version__ = "0.1.0"
