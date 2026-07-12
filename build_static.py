"""預先計算 GitHub Pages 靜態版所需的圖資，輸出到 docs/data/.

把後端啟動時做的事（融合街廓、算主軸角度、整理底圖）一次算好存成精簡 JSON，
瀏覽器端只需讀這些檔＋用 JS 做即時 massing。座標保留 EPSG:3826（投影公尺），
前端以 ClipperLib 做平面幾何。

    py build_static.py
"""

from __future__ import annotations

import json
import sys
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import geopandas as gpd  # noqa: E402
from shapely.geometry import mapping  # noqa: E402

from urbanform import ZoningTable, load_blocks  # noqa: E402
from urbanform.blocks import blocks_from_zones, principal_angle  # noqa: E402

OUT = ROOT / "docs" / "data"
OUT.mkdir(parents=True, exist_ok=True)

SHP = ROOT / "gisdata" / "細計-面.shp"
EMAP = ROOT / "gisdata" / "emap"


def _q(v, prec):
    """量化座標：prec=0 回整數（JSON 不帶 .0，最省），否則四捨五入到 prec 位."""
    return int(round(v)) if prec == 0 else round(v, prec)


def rings_of(geom, prec=0):
    """(Multi)Polygon → 外環+內環座標陣列（座標量化到 prec）."""
    def one(poly):
        out = [[[_q(x, prec), _q(y, prec)] for x, y in poly.exterior.coords]]
        for it in poly.interiors:
            out.append([[_q(x, prec), _q(y, prec)] for x, y in it.coords])
        return out
    if geom.geom_type == "Polygon":
        return [one(geom)]
    return [one(p) for p in geom.geoms]


def line_coords(geom, prec=0):
    """(Multi)Polygon 邊界 或 (Multi)LineString → 線段座標陣列."""
    lines = []
    gt = geom.geom_type
    if gt in ("Polygon", "MultiPolygon"):
        polys = [geom] if gt == "Polygon" else list(geom.geoms)
        for p in polys:
            lines.append([[_q(x, prec), _q(y, prec)] for x, y in p.exterior.coords])
            for it in p.interiors:
                lines.append([[_q(x, prec), _q(y, prec)] for x, y in it.coords])
    elif gt in ("LineString", "MultiLineString"):
        ls = [geom] if gt == "LineString" else list(geom.geoms)
        for l in ls:
            lines.append([[_q(x, prec), _q(y, prec)] for x, y in l.coords])
    return lines


def dump(obj, name):
    p = OUT / name
    p.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    kb = p.stat().st_size / 1024
    print(f"  {name}: {kb:,.0f} KB")
    return kb


def main():
    zoning = ZoningTable.load()
    buildable = set(zoning.codes())
    print("載入細計-面、融合全市街廓…", flush=True)
    gdf = load_blocks(str(SHP), zone_field="分區代碼", assume_crs="EPSG:3826", encoding="big5")
    blocks = blocks_from_zones(gdf, keep_zones=buildable, min_area=300.0)
    blocks["geometry"] = blocks.geometry.simplify(2.5)  # 簡化降大小
    blocks = blocks[~blocks.geometry.is_empty]
    total = 0

    # 1) 街廓（含分區參數與主軸角度）
    feats = []
    for r in blocks.itertuples():
        zp = zoning.get(r.zone)
        if zp is None:
            continue
        feats.append({
            "z": zp.code, "zn": zp.name, "bcr": zp.bcr, "far": zp.far,
            "a": round(r.geometry.area, 1),
            "ang": round(principal_angle(r.geometry), 1),
            "r": rings_of(r.geometry),
        })
    total += dump({"blocks": feats}, "blocks.json")
    print(f"    街廓數 {len(feats)}")

    # 2) 底圖：公園綠地（細計 PE）
    green = []
    for r in gdf.itertuples():
        if str(r.zone).startswith("PE") and r.geometry.geom_type in ("Polygon", "MultiPolygon"):
            green.append(rings_of(r.geometry.simplify(4)))
    # 水域（e-map）
    water = []
    for fn in ("A_RIVERA.shp", "A_WATERA.shp"):
        g = gpd.read_file(str(EMAP / fn))
        for geom in g.geometry:
            if geom and geom.geom_type in ("Polygon", "MultiPolygon"):
                water.append(rings_of(geom.simplify(4)))
    # 道路（e-map A_ROADA 面的邊界線，含內環＝雙邊街緣）
    roads = []
    gr = gpd.read_file(str(EMAP / "A_ROADA.shp"))
    for geom in gr.geometry:
        if geom:
            for ln in line_coords(geom.simplify(6)):
                if len(ln) > 1:
                    roads.append(ln)
    total += dump({"green": green, "water": water}, "context.json")
    total += dump({"roads": roads}, "roads.json")
    print(f"    綠地 {len(green)}、水域 {len(water)}、道路線 {len(roads)}")

    # 3) 行政區輪廓（小地圖）
    districts = []
    bounds = None
    tp = EMAP / "A_TOWN.shp"
    if tp.exists():
        t = gpd.read_file(str(tp))
        if t.crs and t.crs.to_epsg() != 3826:
            t = t.to_crs(3826)
        for r in t.itertuples():
            g = r.geometry.simplify(30)
            parts = [g] if g.geom_type == "Polygon" else list(g.geoms)
            rings = [[[round(x, 1), round(y, 1)] for x, y in p.exterior.coords] for p in parts if p.area > 80000]
            if rings:
                districts.append({"name": str(getattr(r, "TOWNNAME", "")), "rings": rings})
        bounds = [round(v, 1) for v in t.total_bounds]
    total += dump({"districts": districts, "bounds": bounds}, "districts.json")

    # 4) 主要路名標籤（依總長取前 N）
    labels = []
    rp = EMAP / "A_ROAD.shp"
    if rp.exists():
        rl = gpd.read_file(str(rp))
        if "ROADNAME" in rl.columns:
            rl = rl[~rl["ROADNAME"].astype(str).str.strip().isin(["", "無名"])]
            rl["_L"] = rl.geometry.length
            top = rl.groupby("ROADNAME")["_L"].sum().sort_values(ascending=False).head(120)
            for name in top.index:
                seg = rl[rl["ROADNAME"] == name].geometry.union_all()
                p = seg.representative_point()
                labels.append({"name": str(name), "x": round(p.x, 1), "y": round(p.y, 1)})
    total += dump({"labels": labels}, "roadlabels.json")

    # 5) 分區表（前端算高度用）
    zt = json.loads((ROOT / "data" / "taipei_zoning.json").read_text(encoding="utf-8"))
    total += dump(zt, "zoning.json")

    print(f"\n總計 docs/data/ ≈ {total/1024:,.1f} MB")


if __name__ == "__main__":
    main()
