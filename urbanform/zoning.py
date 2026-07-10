"""步驟 (2)：使用分區 → 建蔽率 (BCR) / 容積率 (FAR) 查表.

台北市各使用分區的建蔽率、容積率載自 data/taipei_zoning.json。
真實圖資的分區欄位值（如 "住三"、"第三種住宅區"）會被正規化後查表。
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from dataclasses import dataclass

_DEFAULT_TABLE = Path(__file__).resolve().parent.parent / "data" / "taipei_zoning.json"

# 全形/半形、括號、種別中文數字等的正規化對照
_CN_NUM = {"一": "1", "二": "2", "三": "3", "四": "4"}


@dataclass(frozen=True)
class ZoneParams:
    code: str
    name: str
    bcr: float  # 建蔽率 0-1
    far: float  # 容積率 (倍數)
    abbr: str = ""       # 簡稱，如 住3
    approx: bool = False  # True 表 BCR/FAR 為近似（特/遷等特別分區）


class ZoningTable:
    """使用分區參數查表，主鍵為分區代碼（R3、B3A…），亦可用名稱/簡稱查.

    Example
    -------
    >>> zt = ZoningTable.load()
    >>> zt.get("R3").far      # 分區代碼
    2.25
    >>> zt.get("住3").far      # 簡稱
    2.25
    """

    def __init__(self, zones: dict, defaults: dict):
        self._zones = {
            k: ZoneParams(k, v["name"], v["bcr"], v["far"], v.get("abbr", ""), v.get("approx", False))
            for k, v in zones.items()
        }
        self.defaults = defaults
        # 索引：分區代碼（原樣+大寫）、正規化名稱、正規化簡稱，皆指向同一 ZoneParams
        self._index = {}
        for zp in self._zones.values():
            self._index[zp.code] = zp
            self._index[zp.code.upper()] = zp
            self._index[self._norm(zp.name)] = zp
            if zp.abbr:
                self._index[self._norm(zp.abbr)] = zp

    @classmethod
    def load(cls, path: str | Path = _DEFAULT_TABLE) -> "ZoningTable":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls(data["zones"], data.get("defaults", {}))

    @staticmethod
    def _norm(s: str) -> str:
        """正規化分區字串：去空白/括號、第X種→X、中文數字→阿拉伯數字."""
        s = str(s).strip()
        s = s.replace("第", "").replace("種", "")
        s = re.sub(r"[()（）\s]", "", s)
        for cn, ar in _CN_NUM.items():
            s = s.replace(cn, ar)
        return s

    def get(self, zone: str) -> ZoneParams | None:
        """依分區代碼/名稱/簡稱取得參數；查無回傳 None."""
        z = str(zone).strip()
        # 先試分區代碼原樣與大寫，再試正規化（名稱/簡稱）
        return self._index.get(z) or self._index.get(z.upper()) or self._index.get(self._norm(z))

    def codes(self) -> list[str]:
        return list(self._zones.keys())
