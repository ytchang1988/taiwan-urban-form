"""步驟 (1)：街廓 (blocks) 載入與合成.

真實圖資：load_blocks() 讀 shapefile/GeoJSON → GeoDataFrame，需含分區欄位。
原型測試：synthetic_blocks() 產生一片被計畫道路切開的規則街廓網格。
"""

from __future__ import annotations

import math

import geopandas as gpd
import numpy as np
from shapely.geometry import box
from shapely.geometry.base import BaseGeometry


def principal_angle(geom: BaseGeometry) -> float:
    """回傳街廓主軸角度（度，0-180）.

    以最小外接矩形 (minimum rotated rectangle) 的長邊方向為準。台灣街廓的長邊
    通常平行於臨接的主要道路，故可用來讓量體鋪排自動對齊街道方向。
    """
    try:
        coords = list(geom.minimum_rotated_rectangle.exterior.coords)
    except Exception:
        return 0.0
    if len(coords) < 3:
        return 0.0
    e1 = (coords[1][0] - coords[0][0], coords[1][1] - coords[0][1])
    e2 = (coords[2][0] - coords[1][0], coords[2][1] - coords[1][1])
    edge = e1 if math.hypot(*e1) >= math.hypot(*e2) else e2
    return math.degrees(math.atan2(edge[1], edge[0])) % 180.0

DEFAULT_CRS = "EPSG:3826"  # TWD97 / TM2 121E，台灣都市計畫標準投影


def load_blocks(
    path: str,
    zone_field: str,
    id_field: str | None = None,
    target_crs: str = DEFAULT_CRS,
    assume_crs: str | None = None,
    encoding: str | None = None,
) -> gpd.GeoDataFrame:
    """讀取街廓/分區圖資，正規化欄位為 block_id / zone / geometry.

    Parameters
    ----------
    path : 向量檔路徑 (.shp / .geojson / .gpkg)
    zone_field : 圖資中的使用分區欄位名（例：'分區代碼'、'ZONE'）
    id_field : 街廓/分區編號欄位名；None 則以列序自動編號
    target_crs : 統一投影到此 CRS（面積/退縮需投影座標系，勿用經緯度）
    assume_crs : 當來源無 .prj（crs 為 None）時，指定其原始 CRS（例：'EPSG:3826'）
    encoding : 屬性表編碼（台北都計圖資多為 'big5'）
    """
    gdf = gpd.read_file(path, encoding=encoding) if encoding else gpd.read_file(path)
    if gdf.crs is None:
        if assume_crs is None:
            raise ValueError(f"{path} 無 CRS 資訊，請以 assume_crs 指定來源投影（如 'EPSG:3826'）")
        gdf = gdf.set_crs(assume_crs)
    gdf = gdf.to_crs(target_crs)

    out = gpd.GeoDataFrame(geometry=gdf.geometry, crs=target_crs)
    out["zone"] = gdf[zone_field].astype(str)
    out["block_id"] = gdf[id_field].astype(str) if id_field else [f"blk_{i}" for i in range(len(gdf))]
    # 只保留面狀幾何，修復無效幾何
    out = out[out.geometry.geom_type.isin(["Polygon", "MultiPolygon"])].copy()
    out["geometry"] = out.geometry.buffer(0)
    return out.reset_index(drop=True)


def blocks_from_zones(
    gdf: gpd.GeoDataFrame,
    keep_zones: set | None = None,
    min_area: float = 200.0,
) -> gpd.GeoDataFrame:
    """把分區碎面依『同分區相鄰』融合成街廓，供退縮/量體計算.

    細部計畫圖的一個街廓常被切成多個同分區小面；直接逐面退縮會失真。
    這裡以分區(zone)分組聯集再拆成單一多邊形，得到「以道路等他用地為界、
    同分區的連續可建範圍」≈ 街廓。

    Parameters
    ----------
    gdf : load_blocks() 輸出（含 zone / geometry）
    keep_zones : 只保留這些分區（None 為全部）；通常傳入可建分區代碼集合
    min_area : 過濾掉小於此面積(m^2)的碎塊
    """
    g = gdf
    if keep_zones is not None:
        g = g[g["zone"].isin(keep_zones)].copy()
    if g.empty:
        return gpd.GeoDataFrame(columns=["block_id", "zone", "geometry"], geometry="geometry", crs=gdf.crs)

    dissolved = g.dissolve(by="zone").reset_index()          # 每分區一個(multi)polygon
    parts = dissolved.explode(index_parts=False).reset_index(drop=True)  # 拆成連續單塊
    parts = parts[parts.geometry.area >= min_area].copy()
    parts["block_id"] = [f"blk_{i}" for i in range(len(parts))]
    return parts[["block_id", "zone", "geometry"]].reset_index(drop=True)


def synthetic_blocks(
    rows: int = 3,
    cols: int = 4,
    block_w: float = 80.0,
    block_h: float = 60.0,
    road_w: float = 12.0,
    origin: tuple[float, float] = (300000.0, 2770000.0),
    zones: list[str] | None = None,
    seed: int = 42,
    crs: str = DEFAULT_CRS,
) -> gpd.GeoDataFrame:
    """產生 rows×cols 的規則街廓網格，街廓間留 road_w 寬的計畫道路.

    origin 預設落在台北市區 TWD97/3826 座標範圍附近。
    每個街廓隨機指派一個使用分區（來自 zones）。
    """
    if zones is None:
        zones = ["R2", "R3", "R31", "R4", "B3"]  # 分區代碼
    rng = np.random.default_rng(seed)

    ox, oy = origin
    step_x = block_w + road_w
    step_y = block_h + road_w
    geoms, zn, ids = [], [], []
    for r in range(rows):
        for c in range(cols):
            x0 = ox + c * step_x
            y0 = oy + r * step_y
            geoms.append(box(x0, y0, x0 + block_w, y0 + block_h))
            zn.append(str(rng.choice(zones)))
            ids.append(f"blk_{r}_{c}")

    return gpd.GeoDataFrame(
        {"block_id": ids, "zone": zn, "geometry": geoms}, crs=crs
    )
