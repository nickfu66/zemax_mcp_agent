"""统一的数值归一：把任意值转成有限 float，否则返回默认值。

此前每个领域模块各写一份 `_num` / `_finite`，行为还不一致——`acceptance._num`
漏了有限性检查，nan/inf 会被当成有效测量值混进验收。这里收敛成一处。
"""
from __future__ import annotations

import math
from typing import Any


def to_float(value: Any, default: float | None = None) -> float | None:
    """转 float；不可转或非有限（nan/inf）时返回 default。"""
    try:
        number = float(value)
    except Exception:
        return default
    return number if math.isfinite(number) else default
