"""Urban Form 互動後端 (Flask) — 可移動工作窗版.

啟動時載入全市圖資、融合全市可建街廓一次並快取；工作窗可動態移動：
  GET  /              → web/index.html
  GET  /api/overview  → 台北行政區輪廓 + 全市範圍（小地圖用）
  GET  /api/blocks    → 目前工作窗內街廓
  GET  /api/context   → 目前工作窗底圖（道路/河川/公園）
  GET  /api/location  → 目前工作窗定位（行政區/經緯度/路名標籤）
  GET  /api/defaults  → 預設參數
  POST /api/window    → {x,y} 或 {lon,lat} 移動工作窗中心，重建上述資料
  POST /api/generate  → {block_ids, params} 即時算量體
  POST /api/export    → {buildings, center} 匯出 CityJSON

    py server.py            # http://localhost:8000
"""

from __future__ import annotations

import sys
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from flask import Flask, jsonify, request, send_from_directory  # noqa: E402
from shapely.geometry import box, Polygon, Point  # noqa: E402
from pyproj import Transformer  # noqa: E402
import geopandas as gpd  # noqa: E402

from urbanform import ZoningTable, load_blocks, buildings_to_cityjson  # noqa: E402
from urbanform.blocks import blocks_from_zones, principal_angle  # noqa: E402
from urbanform.setback import buildable_envelope  # noqa: E402
from urbanform.massing import generate_footprints  # noqa: E402
from urbanform.height import compute_height  # noqa: E402

def _pick(*paths):
    """回傳第一個存在的路徑；都不存在則回最後一個."""
    for p in paths:
        if p.exists():
            return p
    return paths[-1]


# 部署用精簡圖資放 gisdata/；本機開發沿用原始下載資料夾（gisdata 不存在時 fallback）
SHP = _pick(ROOT / "gisdata" / "細計-面.shp", ROOT / "1150409細部計畫圖" / "細計-面.shp")
EMAP_DIR = _pick(ROOT / "gisdata" / "emap", ROOT / "2+3+4_1140506-臺灣通用電子地圖_1140506" / "TWD97_121" / "臺北市")
WINDOW_R = 1000.0  # 工作窗半徑 (m)

app = Flask(__name__, static_folder=None)

# ========== 啟動時載入全市資料一次 ==========
print("載入圖資、融合全市可建街廓中…", flush=True)
zoning = ZoningTable.load()
buildable = set(zoning.codes())
_gdf = load_blocks(str(SHP), zone_field="分區代碼", assume_crs="EPSG:3826", encoding="big5")
ALL_BLOCKS = blocks_from_zones(_gdf, keep_zones=buildable, min_area=300.0)
print(f"全市可建街廓：{len(ALL_BLOCKS)}", flush=True)

_TR = Transformer.from_crs("EPSG:3826", "EPSG:4326", always_xy=True)
_TR_INV = Transformer.from_crs("EPSG:4326", "EPSG:3826", always_xy=True)

# 行政區（point-in-polygon 查區名 + 小地圖輪廓）
_TOWN = None
DISTRICTS = []
OVERVIEW_BOUNDS = [float(v) for v in ALL_BLOCKS.total_bounds]
_townp = EMAP_DIR / "A_TOWN.shp"
if _townp.exists():
    try:
        _TOWN = gpd.read_file(str(_townp))
        if _TOWN.crs and _TOWN.crs.to_epsg() != 3826:
            _TOWN = _TOWN.to_crs(3826)
        for r in _TOWN.itertuples():
            g = r.geometry.simplify(50)
            parts = [g] if g.geom_type == "Polygon" else list(g.geoms)
            rings = [[[round(x, 1), round(y, 1)] for x, y in p.exterior.coords] for p in parts if p.area > 80000]
            if rings:
                DISTRICTS.append({"name": str(getattr(r, "TOWNNAME", "")), "rings": rings})
        OVERVIEW_BOUNDS = [float(v) for v in _TOWN.total_bounds]
    except Exception as e:
        print(f"  讀 A_TOWN 失敗：{e}", flush=True)

# ========== 目前工作窗狀態（由 set_window 設定）==========
CX = CY = 0.0
WIN = None
GEOM: dict = {}
ZONE: dict = {}
CONTEXT = {"road": [], "water": [], "green": []}
LOCATION: dict = {}


def _poly_parts(geom):
    if geom is None or geom.is_empty:
        return []
    t = geom.geom_type
    if t == "Polygon":
        return [geom]
    if t == "MultiPolygon":
        return list(geom.geoms)
    if t == "GeometryCollection":
        out = []
        for g in geom.geoms:
            out.extend(_poly_parts(g))
        return out
    return []


def _rings_local(geom):
    return [[[round(x - CX, 3), round(y - CY, 3)] for x, y in p.exterior.coords[:-1]] for p in _poly_parts(geom)]


def _emap_rings(fname, bbox, holes=False):
    p = EMAP_DIR / fname
    if not p.exists():
        return []
    try:
        g = gpd.read_file(str(p), bbox=bbox)
    except Exception:
        return []
    if g.crs and g.crs.to_epsg() != 3826:
        g = g.to_crs(3826)
    out = []
    for geom in g.geometry:
        for part in _poly_parts(geom.intersection(WIN) if geom is not None else None):
            out.append([[round(x - CX, 3), round(y - CY, 3)] for x, y in part.exterior.coords[:-1]])
            if holes:
                for ring in part.interiors:
                    out.append([[round(x - CX, 3), round(y - CY, 3)] for x, y in ring.coords[:-1]])
    return out


def set_window(cx: float, cy: float) -> None:
    """把工作窗移到 (cx,cy)（EPSG:3826），重建街廓/底圖/定位快取."""
    global CX, CY, WIN, GEOM, ZONE, CONTEXT, LOCATION
    CX, CY = float(cx), float(cy)
    WIN = box(cx - WINDOW_R, cy - WINDOW_R, cx + WINDOW_R, cy + WINDOW_R)
    bbox = (cx - WINDOW_R, cy - WINDOW_R, cx + WINDOW_R, cy + WINDOW_R)

    # 街廓（自全市快取裁窗）
    bl = ALL_BLOCKS[ALL_BLOCKS.geometry.intersects(WIN)].copy()
    bl["geometry"] = bl.geometry.intersection(WIN)
    bl = bl[~bl.geometry.is_empty]
    bl = bl[bl.geometry.geom_type.isin(["Polygon", "MultiPolygon"])]
    GEOM = {r.block_id: r.geometry for r in bl.itertuples()}
    ZONE = {r.block_id: r.zone for r in bl.itertuples()}

    # 底圖：公園綠地（都計圖 PE）
    ctx = _gdf[_gdf.geometry.intersects(WIN)].copy()
    ctx["geometry"] = ctx.geometry.intersection(WIN)
    ctx = ctx[~ctx.geometry.is_empty]
    green = []
    for r in ctx.itertuples():
        if str(r.zone).startswith("PE") and r.geometry.geom_type in ("Polygon", "MultiPolygon"):
            green.extend(_rings_local(r.geometry))
    # 道路/水域：臺灣通用電子地圖
    road = _emap_rings("A_ROADA.shp", bbox, holes=True)
    water = _emap_rings("A_RIVERA.shp", bbox) + _emap_rings("A_WATERA.shp", bbox)
    if not road and not water:
        for r in ctx.itertuples():
            c = str(r.zone)
            if r.geometry.geom_type not in ("Polygon", "MultiPolygon"):
                continue
            if c.startswith("PT"):
                road.extend(_rings_local(r.geometry))
            elif c.startswith("PW") or c.startswith("PF") or c == "W":
                water.extend(_rings_local(r.geometry))
    CONTEXT = {"road": road, "water": water, "green": green}

    # 定位
    lon, lat = _TR.transform(cx, cy)
    district = ""
    if _TOWN is not None:
        hit = _TOWN[_TOWN.contains(Point(cx, cy))]
        if len(hit):
            district = str(hit.iloc[0].get("TOWNNAME", ""))
    labels = []
    rp = EMAP_DIR / "A_ROAD.shp"
    if rp.exists():
        try:
            rl = gpd.read_file(str(rp), bbox=bbox)
            if "ROADNAME" in rl.columns:
                rl = rl[~rl["ROADNAME"].astype(str).str.strip().isin(["", "無名"])]
                rl["_len"] = rl.geometry.length
                top = rl.groupby("ROADNAME")["_len"].sum().sort_values(ascending=False).head(18)
                for name in top.index:
                    seg = rl[rl["ROADNAME"] == name].geometry.union_all().intersection(WIN)
                    if seg.is_empty:
                        continue
                    p = seg.representative_point()
                    labels.append({"name": str(name), "x": round(p.x - CX, 2), "y": round(p.y - CY, 2)})
        except Exception:
            pass
    LOCATION = {
        "district": district, "county": "臺北市",
        "lonlat": [round(lon, 5), round(lat, 5)],
        "center_3826": [round(cx, 1), round(cy, 1)],
        "window_m": WINDOW_R * 2, "road_labels": labels,
    }
    print(f"視窗 → {district} ({lat:.4f},{lon:.4f})，街廓 {len(GEOM)}", flush=True)


# 初始中心：全市可建街廓中位
_cen = ALL_BLOCKS.geometry.centroid
set_window(float(_cen.x.median()), float(_cen.y.median()))


# ========== 路由 ==========
@app.get("/")
def index():
    return send_from_directory(ROOT / "web", "index.html")


@app.get("/web/<path:p>")
def web(p):
    return send_from_directory(ROOT / "web", p)


@app.get("/api/defaults")
def defaults():
    return jsonify(zoning.defaults)


@app.get("/api/overview")
def overview():
    return jsonify({"districts": DISTRICTS, "bounds": OVERVIEW_BOUNDS, "center": [CX, CY], "window_r": WINDOW_R})


@app.get("/api/context")
def context():
    return jsonify({"center": [CX, CY], "layers": CONTEXT})


@app.get("/api/location")
def location():
    return jsonify(LOCATION)


@app.get("/api/blocks")
def blocks():
    feats = []
    for bid, geom in GEOM.items():
        zp = zoning.get(ZONE[bid])
        feats.append({
            "block_id": bid, "zone": ZONE[bid],
            "zone_name": zp.name if zp else None,
            "far": zp.far if zp else None, "bcr": zp.bcr if zp else None,
            "area": round(geom.area, 1), "rings": _rings_local(geom),
        })
    return jsonify({"center": [CX, CY], "count": len(feats), "blocks": feats})


@app.post("/api/window")
def move_window():
    d = request.get_json(force=True)
    if "lon" in d and "lat" in d:
        x, y = _TR_INV.transform(float(d["lon"]), float(d["lat"]))
    else:
        x, y = float(d["x"]), float(d["y"])
    set_window(x, y)
    return jsonify({"ok": True, "location": LOCATION, "n_blocks": len(GEOM), "center": [CX, CY]})


@app.post("/api/generate")
def generate():
    d = request.get_json(force=True)
    ids = d.get("block_ids") or list(GEOM.keys())
    p = d.get("params", {})
    setback = float(p.get("setback", 4.0))
    spacing = float(p.get("spacing", 6.0))
    unit = float(p.get("unit_area", 400.0))
    fh = float(p.get("floor_height", 3.3))
    aspect = float(p.get("aspect", 1.0))
    whole_only = bool(p.get("whole_only", False))
    angle = float(p.get("angle", 0.0))
    auto_align = bool(p.get("auto_align", False))  # 各街廓自動對齊主軸（主要道路）
    mh = p.get("max_height")
    mh = float(mh) if mh else None

    out = []
    skipped = 0
    total_allowable = 0.0   # 可開發樓板 = Σ 容積率×基地面積
    total_massing = 0.0     # 量體樓地板 = Σ footprint×樓層
    total_site = 0.0        # 已開發基地面積
    built_blocks = 0
    for bid in ids:
        geom = GEOM.get(bid)
        zp = zoning.get(ZONE.get(bid, ""))
        if geom is None or zp is None:
            continue
        area = geom.area
        env = buildable_envelope(geom, setback)
        if env.is_empty:
            skipped += 1
            continue
        blk_angle = (principal_angle(geom) + angle) if auto_align else angle
        foots = generate_footprints(env, unit, spacing, area, zp.bcr, aspect=aspect, whole_only=whole_only, angle=blk_angle)
        if not foots:
            skipped += 1
            continue
        fa = sum(f.area for f in foots)
        h = compute_height(area, zp.far, fa, len(foots), floor_height=fh, max_height=mh)
        b_allow = zp.far * area          # 此街廓可開發樓板
        b_massing = fa * h.floors        # 此街廓量體樓地板
        total_allowable += b_allow
        total_massing += b_massing
        total_site += area
        built_blocks += 1
        for k, f in enumerate(foots):
            for j, pp in enumerate(_poly_parts(f)):
                out.append({
                    "id": f"{bid}_b{k}_{j}", "block_id": bid,
                    "zone": zp.code, "zone_name": zp.name, "far": zp.far, "bcr": zp.bcr,
                    "floors": h.floors, "height": round(h.height_m, 2), "units": len(foots),
                    "block_area": round(area, 1), "b_allow": round(b_allow), "b_massing": round(b_massing),
                    "ring": [[round(x - CX, 3), round(y - CY, 3)] for x, y in pp.exterior.coords[:-1]],
                })
    summary = {
        "allowable_floor_area": round(total_allowable),   # 可開發（法定容積）樓板 m^2
        "massing_floor_area": round(total_massing),       # 量體（實際生成）樓地板 m^2
        "realized_ratio": round(total_massing / total_allowable, 3) if total_allowable else 0,
        "site_area": round(total_site),                   # 已開發基地面積 m^2
        "built_blocks": built_blocks,
    }
    return jsonify({"center": [CX, CY], "count": len(out), "skipped": skipped, "summary": summary, "buildings": out})


@app.post("/api/export")
def export_cityjson():
    d = request.get_json(force=True)
    items = d.get("buildings", [])
    cx, cy = d.get("center", [CX, CY])
    buildings = []
    for b in items:
        ring = b.get("ring") or []
        if len(ring) < 3:
            continue
        poly = Polygon([(x + cx, y + cy) for x, y in ring])
        if poly.is_empty:
            continue
        buildings.append({
            "id": b.get("id", f"b{len(buildings)}"), "geometry": poly, "base_z": 0.0,
            "height": float(b.get("height", 0)),
            "attributes": {
                "block_id": b.get("block_id"), "zone": b.get("zone"), "zone_name": b.get("zone_name"),
                "bcr": b.get("bcr"), "far": b.get("far"), "floors": b.get("floors"), "height_m": b.get("height"),
            },
        })
    cj = buildings_to_cityjson(buildings, crs="EPSG:3826")
    resp = jsonify(cj)
    resp.headers["Content-Disposition"] = "attachment; filename=urbanform_export.city.json"
    return resp


if __name__ == "__main__":
    import os
    port = int(os.environ.get("PORT", 8000))
    app.run(host="0.0.0.0", port=port, debug=False)
