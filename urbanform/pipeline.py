"""端到端管線：街廓 GeoDataFrame → 建築量體清單 (+ 統計).

把步驟 (1)-(5) 串起來，逐街廓生成量體，最後可交給 cityjson.buildings_to_cityjson。
"""

from __future__ import annotations

from collections import Counter

import geopandas as gpd

from .zoning import ZoningTable
from .setback import buildable_envelope
from .massing import generate_footprints
from .height import compute_height


def simulate(
    blocks: gpd.GeoDataFrame,
    zoning: ZoningTable | None = None,
    setback: float | None = None,
    unit_area: float | None = None,
    spacing: float | None = None,
    floor_height: float | None = None,
    max_height: float | None = None,
) -> tuple[list[dict], dict]:
    """對每個街廓套用五步驟，回傳 (buildings, stats).

    buildings : list of {"id","geometry","base_z","height","attributes"}，供輸出模組使用
    stats     : 彙總統計（街廓數、量體數、跳過的街廓等）

    未指定的參數採 zoning.defaults 的預設值。
    """
    zoning = zoning or ZoningTable.load()
    d = zoning.defaults
    setback = d.get("setback_m", 4.0) if setback is None else setback
    unit_area = d.get("unit_footprint_area_m2", 400.0) if unit_area is None else unit_area
    spacing = d.get("building_spacing_m", 6.0) if spacing is None else spacing
    floor_height = d.get("floor_height_m", 3.3) if floor_height is None else floor_height

    buildings: list[dict] = []
    unknown_zone = Counter()          # 分區代碼 -> 街廓數
    n_no_envelope = 0                 # 退縮後無可建範圍（街廓過小）
    n_no_footprint = 0                # 可建範圍容不下單元量體

    for _, row in blocks.iterrows():
        block_id = row["block_id"]
        zp = zoning.get(row["zone"])
        if zp is None:
            unknown_zone[str(row["zone"])] += 1
            continue

        block_geom = row.geometry
        block_area = block_geom.area

        env = buildable_envelope(block_geom, setback)
        if env.is_empty:
            n_no_envelope += 1
            continue

        foots = generate_footprints(env, unit_area, spacing, block_area, zp.bcr)
        if not foots:
            n_no_footprint += 1
            continue

        footprint_area = sum(f.area for f in foots)
        h = compute_height(
            block_area, zp.far, footprint_area, len(foots),
            floor_height=floor_height, max_height=max_height,
        )

        for k, f in enumerate(foots):
            buildings.append({
                "id": f"{block_id}_b{k}",
                "geometry": f,
                "base_z": 0.0,
                "height": h.height_m,
                "attributes": {
                    "block_id": block_id,
                    "zone": zp.code,
                    "zone_name": zp.name,
                    "bcr": zp.bcr,
                    "far": zp.far,
                    "floors": h.floors,
                    "height_m": round(h.height_m, 2),
                    "footprint_m2": round(f.area, 1),
                    "block_units": len(foots),
                },
            })

    stats = {
        "n_blocks": len(blocks),
        "n_buildings": len(buildings),
        "unknown_zone": dict(unknown_zone.most_common()),
        "n_no_envelope": n_no_envelope,
        "n_no_footprint": n_no_footprint,
        "params": {
            "setback_m": setback, "unit_area_m2": unit_area,
            "spacing_m": spacing, "floor_height_m": floor_height,
            "max_height_m": max_height,
        },
    }
    return buildings, stats
