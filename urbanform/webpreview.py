"""輸出：網頁 3D 檢視器用的輕量量體資料 (preview.json).

CityJSON 是正式 GIS 交換格式；此檔則是給 web/index.html (three.js) 直接吃的
精簡結構：每棟只存外環座標(已減去中心點，降低 WebGL 精度誤差)、高度與分區屬性。
"""

from __future__ import annotations

import json
from pathlib import Path


def buildings_to_preview(buildings: list[dict], crs: str = "EPSG:3826") -> dict:
    """把 simulate() 的 buildings 轉為網頁預覽 JSON.

    座標平移到局部原點（減去所有量體的中心），單位公尺，x 東 y 北。
    """
    rings_all = []
    xs, ys = [], []
    for b in buildings:
        g = b["geometry"]
        if g.is_empty:
            continue
        polys = [g] if g.geom_type == "Polygon" else list(g.geoms)
        for p in polys:
            ext = list(p.exterior.coords)
            rings_all.append((b, ext))
            for x, y in ext:
                xs.append(x)
                ys.append(y)

    if xs:
        cx = (min(xs) + max(xs)) / 2.0
        cy = (min(ys) + max(ys)) / 2.0
    else:
        cx = cy = 0.0

    out = []
    for b, ext in rings_all:
        a = b.get("attributes", {})
        ring = [[round(x - cx, 3), round(y - cy, 3)] for x, y in ext[:-1]]  # 去封閉重複點
        out.append({
            "id": b["id"],
            "zone": a.get("zone"),
            "zone_name": a.get("zone_name"),
            "far": a.get("far"),
            "bcr": a.get("bcr"),
            "floors": a.get("floors"),
            "height": round(float(b["height"]), 2),
            "ring": ring,
        })

    return {"crs": crs, "center": [cx, cy], "count": len(out), "buildings": out}


def write_preview(data: dict, path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return path
