"""Urban Form — 都市型態程序化模擬工具.

法規驅動的程序化都市量體生成器：街廓 + 使用分區 → LoD1 3D 量體 → CityJSON。
"""

from .zoning import ZoningTable
from .blocks import synthetic_blocks, load_blocks
from .setback import buildable_envelope
from .massing import generate_footprints
from .height import compute_height
from .cityjson import buildings_to_cityjson, write_cityjson
from .webpreview import buildings_to_preview, write_preview
from .pipeline import simulate

__all__ = [
    "ZoningTable",
    "synthetic_blocks",
    "load_blocks",
    "buildable_envelope",
    "generate_footprints",
    "compute_height",
    "buildings_to_cityjson",
    "write_cityjson",
    "buildings_to_preview",
    "write_preview",
    "simulate",
]

__version__ = "0.1.0"
