"""步驟 (3)：建築線 / 退縮 → 可建範圍 (buildable envelope).

v1 採均勻退縮：envelope = block.buffer(-setback)。
這對應「自街廓邊界（含臨路建築線）向內退縮固定距離」的簡化。
後續可擴充為：臨路面（前院）與鄰地面（側/後院）分別退縮的方向性退縮。
"""

from __future__ import annotations

from shapely.geometry import Polygon, MultiPolygon
from shapely.geometry.base import BaseGeometry


def buildable_envelope(block: BaseGeometry, setback: float) -> BaseGeometry:
    """回傳退縮後的可建範圍（可能為空幾何，代表街廓過小無法建築）.

    Parameters
    ----------
    block : 街廓 polygon（投影座標系，單位公尺）
    setback : 退縮距離（公尺）
    """
    if setback <= 0:
        return block
    env = block.buffer(-setback, join_style="mitre")
    # buffer(-d) 可能產生 MultiPolygon（凹形街廓被切斷）或空幾何
    if env.is_empty:
        return Polygon()
    return env


def largest_part(geom: BaseGeometry) -> BaseGeometry:
    """若退縮結果為 MultiPolygon，取面積最大的一塊（供不需處理多塊時使用）."""
    if isinstance(geom, MultiPolygon):
        return max(geom.geoms, key=lambda g: g.area)
    return geom
