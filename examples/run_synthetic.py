"""端到端範例：用合成街廓網格跑完五步驟，輸出 CityJSON.

    py examples/run_synthetic.py

輸出：output/synthetic.city.json（CityJSON 1.1，EPSG:3826）
"""

import sys
from pathlib import Path

# 讓範例可直接執行而不需先安裝套件
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from urbanform import (  # noqa: E402
    ZoningTable, synthetic_blocks, simulate,
    buildings_to_cityjson, write_cityjson,
)


def main() -> None:
    zoning = ZoningTable.load()

    # 步驟 (1)：合成街廓（真實案請改用 load_blocks("data/你的.shp", zone_field=...)）
    blocks = synthetic_blocks(rows=3, cols=4)
    print(f"街廓數：{len(blocks)}，分區：{sorted(blocks['zone'].unique())}")

    # 步驟 (2)-(5)：套用法規推算量體
    buildings, stats = simulate(blocks, zoning)

    print(f"生成量體：{stats['n_buildings']} 棟")
    if stats["unknown_zone"]:
        print(f"  未知分區：{stats['unknown_zone']}")
    print(f"  略過（無可建範圍/容不下量體）：{stats['n_no_envelope']} / {stats['n_no_footprint']}")

    if buildings:
        hs = [b["attributes"]["height_m"] for b in buildings]
        print(f"高度範圍：{min(hs):.1f} – {max(hs):.1f} m")

    # 輸出 CityJSON
    cj = buildings_to_cityjson(buildings, crs="EPSG:3826")
    out = write_cityjson(cj, Path(__file__).resolve().parent.parent / "output" / "synthetic.city.json")
    print(f"已輸出：{out}")
    print(f"  頂點數：{len(cj['vertices'])}，CityObjects：{len(cj['CityObjects'])}")


if __name__ == "__main__":
    main()
