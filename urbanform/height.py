"""步驟 (5)：建築高度.

正確順序：**先有單元、再由容積求高度**。
    1) 由幾何在可建範圍內鋪出 N 個建築單元（massing 已受建蔽率上限）
       → 總 footprint 面積 = Σ 各單元 footprint
    2) 法定容積樓地板 = 容積率(FAR) × 基地面積
       樓層數 = 法定容積樓地板 ÷ 總 footprint 面積   （容積平均分配到已放的單元上）
       高度   = 樓層數 × 樓層高

意義：單元愈少（棟距大、完整量體）→ 每棟愈高；單元愈多 → 每棟愈矮。
      當 footprint 覆蓋達建蔽率時，樓層 = FAR/BCR（合理值）。
可選 max_height（道路斜線／高度比／絕對上限）夾限。
"""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass
class HeightResult:
    floors: int                # 每棟樓層數
    height_m: float            # 每棟高度 (m)
    allowed_floor_area: float  # 法定容積樓地板 = FAR × 基地面積 (m^2)
    footprint_area: float      # 總 footprint 面積 (m^2)
    units: int = 0             # 建築單元數
    clamped: bool = False      # 是否被 max_height 夾限


def compute_height(
    block_area: float,
    far: float,
    footprint_area: float,
    units: int = 0,
    floor_height: float = 3.3,
    max_height: float | None = None,
    min_coverage: float = 0.15,
) -> HeightResult:
    """由已放單元的總 footprint，分配法定容積求每棟高度.

    Parameters
    ----------
    block_area : 基地（街廓）面積 m^2
    far : 容積率 倍數
    footprint_area : 已放單元的總 footprint 面積 m^2（單元數 × 單元面積）
    units : 建築單元數（僅供回報）
    floor_height : 樓層高 m
    max_height : 高度上限 m（None 不限）
    min_coverage : 有效覆蓋率下限（0-1）。當 footprint 覆蓋低於此值（多為畸零地、
        退縮後僅剩細小可建範圍的幾何殘餘）時，以此下限計高，避免容積被灌到極小
        footprint 而爆高。相當於高度比／道路斜線上限的簡化代理；正常鋪排
        （覆蓋 25-47%）不受影響。
    """
    allowed_fa = far * block_area
    if footprint_area <= 0:
        return HeightResult(0, 0.0, allowed_fa, footprint_area, units)

    # 容積平均分配到已放單元的樓地板；有效 footprint 不低於 min_coverage×基地
    eff_footprint = max(footprint_area, min_coverage * block_area)
    floors = max(1, round(allowed_fa / eff_footprint))
    height = floors * floor_height

    clamped = False
    if max_height is not None and height > max_height:
        height = max_height
        floors = max(1, math.floor(max_height / floor_height))
        clamped = True

    return HeightResult(floors, height, allowed_fa, footprint_area, units, clamped)
