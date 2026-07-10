"""輸出：LoD1 量體 → CityJSON 1.1.

每個建築 footprint 依高度垂直擠出 (extrude) 為一個 Solid，寫成 CityJSON 的
Building CityObject。座標以 transform 量化為整數（CityJSON 1.1 建議做法）。
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from shapely.geometry.polygon import orient
from shapely.geometry.base import BaseGeometry


class _VertexPool:
    """收集去重後的頂點，回傳索引."""

    def __init__(self) -> None:
        self.verts: list[tuple[float, float, float]] = []
        self._map: dict[tuple[float, float, float], int] = {}

    def add(self, x: float, y: float, z: float) -> int:
        key = (round(x, 3), round(y, 3), round(z, 3))
        i = self._map.get(key)
        if i is None:
            i = len(self.verts)
            self._map[key] = i
            self.verts.append(key)
        return i


def _extrude_solid(poly: BaseGeometry, base_z: float, height: float, pool: _VertexPool):
    """把單一 polygon footprint 擠出為 CityJSON Solid 的 boundaries.

    回傳 shell = [面, 面, ...]，每個面 = [ring]，ring = [頂點索引].
    面朝向：底面法向朝下、頂面朝上、側面朝外。
    """
    poly = orient(poly, sign=1.0)  # 外環逆時針 (CCW，自上方看)
    ring = list(poly.exterior.coords)[:-1]  # 去掉重複的封閉點
    n = len(ring)
    top_z = base_z + height

    bottom = [pool.add(x, y, base_z) for x, y in ring]
    top = [pool.add(x, y, top_z) for x, y in ring]

    shell = []
    shell.append([list(reversed(bottom))])  # 底面：法向朝下
    shell.append([list(top)])               # 頂面：法向朝上
    for i in range(n):                      # 側牆
        j = (i + 1) % n
        shell.append([[bottom[i], bottom[j], top[j], top[i]]])
    return shell


def _crs_url(crs: str) -> str:
    m = re.search(r"(\d+)", str(crs))
    code = m.group(1) if m else "3826"
    return f"https://www.opengis.net/def/crs/EPSG/0/{code}"


def buildings_to_cityjson(buildings: list[dict], crs: str = "EPSG:3826") -> dict:
    """把建築清單轉為 CityJSON dict.

    buildings : list of {"id", "geometry"(Polygon), "base_z", "height", "attributes"}
    """
    pool = _VertexPool()
    city_objects: dict[str, dict] = {}

    for b in buildings:
        if b["height"] <= 0 or b["geometry"].is_empty:
            continue
        shell = _extrude_solid(b["geometry"], b.get("base_z", 0.0), b["height"], pool)
        city_objects[b["id"]] = {
            "type": "Building",
            "attributes": b.get("attributes", {}),
            "geometry": [{
                "type": "Solid",
                "lod": "1",
                "boundaries": [shell],  # Solid = [外殼, 內殼...]，此處僅外殼
            }],
        }

    # 頂點量化：transform + 整數座標
    scale = [0.001, 0.001, 0.001]
    if pool.verts:
        minx = min(v[0] for v in pool.verts)
        miny = min(v[1] for v in pool.verts)
        minz = min(v[2] for v in pool.verts)
    else:
        minx = miny = minz = 0.0
    translate = [minx, miny, minz]
    vertices = [
        [round((v[0] - minx) / scale[0]), round((v[1] - miny) / scale[1]), round((v[2] - minz) / scale[2])]
        for v in pool.verts
    ]

    return {
        "type": "CityJSON",
        "version": "1.1",
        "transform": {"scale": scale, "translate": translate},
        "metadata": {"referenceSystem": _crs_url(crs)},
        "CityObjects": city_objects,
        "vertices": vertices,
    }


def write_cityjson(cj: dict, path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(cj, ensure_ascii=False), encoding="utf-8")
    return path
