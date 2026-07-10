"""用真實台北細部計畫圖資跑五步驟，輸出 CityJSON.

    py examples/run_taipei.py            # 裁一塊密集區驗證
    py examples/run_taipei.py --full     # 全區（量大，較慢）

資料：1150409細部計畫圖/細計-面.shp（Big5、無 .prj → 指定 EPSG:3826）
輸出：output/taipei_<area>.city.json
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import geopandas as gpd  # noqa: E402
from shapely.geometry import box  # noqa: E402

from urbanform import (  # noqa: E402
    ZoningTable, load_blocks, simulate, buildings_to_cityjson, write_cityjson,
    buildings_to_preview, write_preview,
)
from urbanform.blocks import blocks_from_zones  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SHP = ROOT / "1150409細部計畫圖" / "細計-面.shp"


def main() -> None:
    full = "--full" in sys.argv
    zoning = ZoningTable.load()
    buildable = set(zoning.codes())  # 可建分區代碼（R/B/I 系）

    # 步驟 (1)(2)：載入分區面（zone = 分區代碼），保留可建分區
    gdf = load_blocks(
        str(SHP), zone_field="分區代碼",
        assume_crs="EPSG:3826", encoding="big5",
    )
    print(f"分區面總數：{len(gdf)}；可建分區面：{(gdf['zone'].isin(buildable)).sum()}")

    # 融合同分區相鄰碎面 → 街廓
    blocks = blocks_from_zones(gdf, keep_zones=buildable, min_area=300.0)

    tag = "full"
    if not full:
        # 裁一塊密集區（以可建街廓的中位中心 ±700m 為窗）
        cen = blocks.geometry.centroid
        cx, cy = float(cen.x.median()), float(cen.y.median())
        win = box(cx - 700, cy - 700, cx + 700, cy + 700)
        blocks = blocks[blocks.geometry.intersects(win)].copy()
        blocks["geometry"] = blocks.geometry.intersection(win)
        blocks = blocks[~blocks.geometry.is_empty].copy()
        blocks = blocks[blocks.geometry.geom_type.isin(["Polygon", "MultiPolygon"])]
        tag = f"win_{int(cx)}_{int(cy)}"
    print(f"街廓（融合後）：{len(blocks)}；分區分布：{blocks['zone'].value_counts().head(8).to_dict()}")

    # 步驟 (3)(4)(5)：退縮 → 量體 → 高度
    buildings, stats = simulate(blocks, zoning)
    print(f"生成量體：{stats['n_buildings']} 棟"
          f"（略過 無可建範圍 {stats['n_no_envelope']} / 容不下量體 {stats['n_no_footprint']}）")
    if buildings:
        hs = [b["attributes"]["height_m"] for b in buildings]
        print(f"高度範圍：{min(hs):.1f} – {max(hs):.1f} m")

    cj = buildings_to_cityjson(buildings, crs="EPSG:3826")
    out = write_cityjson(cj, ROOT / "output" / f"taipei_{tag}.city.json")
    print(f"已輸出：{out}（頂點 {len(cj['vertices'])}、量體 {len(cj['CityObjects'])}）")

    # 網頁 3D 預覽用資料
    prev = buildings_to_preview(buildings, crs="EPSG:3826")
    pout = write_preview(prev, ROOT / "web" / "data" / "preview.json")
    print(f"網頁預覽資料：{pout}")


if __name__ == "__main__":
    main()
