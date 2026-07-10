"""步驟 (4)：單元建築面積 + 棟距 → 建築 footprints.

在可建範圍內以格狀鋪排量體，量體間留 spacing（棟距）。格網邊緣的量體會被
裁切到可建範圍內（保留 ≥min_fill 比例者），使覆蓋率能逼近建蔽率上限。
以建蔽率 (BCR) 為總量上限：Σ footprint ≤ BCR × 基地面積。

關鍵性質：當 footprint 覆蓋達到 BCR 上限時，樓層數 = FAR/BCR（見 height.py），
高度即自動收斂到合理值，不會因基地大小而爆高。
"""

from __future__ import annotations

import math
from shapely.geometry import box, Polygon, MultiPolygon
from shapely.geometry.base import BaseGeometry
from shapely.affinity import rotate as _rotate


def _polys(geom: BaseGeometry):
    """把 (Multi)Polygon 攤平成 Polygon 清單."""
    if isinstance(geom, Polygon):
        return [geom] if not geom.is_empty else []
    if isinstance(geom, MultiPolygon):
        return [g for g in geom.geoms if not g.is_empty]
    return []


def generate_footprints(
    envelope: BaseGeometry,
    unit_area: float,
    spacing: float,
    block_area: float,
    bcr: float,
    aspect: float = 1.0,
    min_fill: float = 0.35,
    whole_only: bool = False,
    angle: float = 0.0,
) -> list[BaseGeometry]:
    """在 envelope 內鋪排建築 footprint.

    Parameters
    ----------
    envelope : 可建範圍（退縮後）
    unit_area : 單棟 footprint 目標面積 (m^2)
    spacing : 棟距 (m)
    block_area : 街廓（基地）面積 (m^2)，用於建蔽率上限
    bcr : 建蔽率 (0-1)
    aspect : footprint 長寬比 (w/d)
    min_fill : 邊緣裁切後保留門檻（占 unit_area 比例），濾掉細長碎片
    whole_only : True 時只保留「完整落在可建範圍內」的整塊 footprint（形狀完整、
                 不裁切邊緣，量體大小一致）；False 則裁切邊緣以逼近建蔽率
    angle : 鋪排格網旋轉角度（度）；用於讓量體軸向對齊街道方向

    Returns
    -------
    list[Polygon] : footprints
    """
    if envelope.is_empty or unit_area <= 0 or block_area <= 0:
        return []

    # 依 angle 旋轉到工作座標系鋪排，最後再轉回，使量體軸向可調
    origin = envelope.centroid
    work = _rotate(envelope, -angle, origin=origin) if angle else envelope

    w = math.sqrt(unit_area * aspect)
    d = math.sqrt(unit_area / aspect)
    minx, miny, maxx, maxy = work.bounds
    step_x = w + spacing
    step_y = d + spacing

    candidates: list[BaseGeometry] = []
    y = miny
    while y < maxy:
        x = minx
        while x < maxx:
            cell = box(x, y, x + w, y + d)
            if whole_only:
                # 只收完整落在可建範圍內的整塊，形狀與面積一致
                if work.contains(cell):
                    candidates.append(cell)
            else:
                for p in _polys(cell.intersection(work)):
                    if p.area >= min_fill * unit_area:
                        candidates.append(p)
            x += step_x
        y += step_y

    if not candidates and not whole_only:
        # 基地容不下一個格點：整塊可建範圍當單一量體（受下方 BCR 上限裁量）
        candidates = _polys(work)

    # 建蔽率上限：由大到小累加至 BCR × 基地面積
    budget = bcr * block_area
    candidates.sort(key=lambda g: -g.area)
    kept: list[BaseGeometry] = []
    used = 0.0
    for p in candidates:
        if used >= budget:
            break
        kept.append(p)
        used += p.area

    # 轉回原座標系
    if angle:
        kept = [_rotate(g, angle, origin=origin) for g in kept]
    return kept
