"""衍射极限估算：把"离理论上限还有多远"变成可计算量。

为什么需要它：
    优化到某个程度后，merit 和 MTF 都不再明显改善。这时要回答的不是"还能不能优化"，
    而是"这个孔径/波段下，MTF 的理论上限是多少"。达不到上限说明还有像差可挖；
    已经贴着上限，说明再优化也没用，该改的是孔径、波段或结构。

实现来源：
    vendor/optical_design/_lib/optics.py（tangericm/optical-design, MIT）里的
    mtf_cutoff_cyc_per_mm / mtf_diffraction。vendor 不可用时退化为等价的内置公式，
    两条路径在 tests/test_limits.py 里被要求给出一致结果。
"""
from __future__ import annotations

import math
from typing import Optional

try:  # 优先用 vendor 里验证过的实现
    from vendor.optical_design._lib.optics import (
        mtf_cutoff_cyc_per_mm as _cutoff,
        mtf_diffraction as _mtf,
    )

    SOURCE = "vendor/optical_design/_lib/optics.py"
except Exception:  # pragma: no cover - 只在 vendor 被裁剪时走到
    _cutoff = None
    _mtf = None
    SOURCE = "builtin"


def diffraction_cutoff(wavelength_um: float, f_number: float) -> float:
    """非相干成像截止频率，单位 lp/mm。λ 用 µm。"""
    if wavelength_um <= 0 or f_number <= 0:
        raise ValueError("wavelength_um and f_number must be positive")
    if _cutoff is not None:
        return float(_cutoff(wavelength_um, f_number))
    return 1.0 / (wavelength_um * 1e-3 * f_number)


def diffraction_mtf(wavelength_um: float, f_number: float, frequency_lpmm: float) -> float:
    """圆形光瞳、无像差时的 MTF（0..1）。frequency 单位 lp/mm。"""
    if frequency_lpmm < 0:
        raise ValueError("frequency must be >= 0")
    cutoff = diffraction_cutoff(wavelength_um, f_number)
    x = frequency_lpmm / cutoff
    if x >= 1.0:
        return 0.0
    if _mtf is not None:
        return float(_mtf(x))
    return (2.0 / math.pi) * (math.acos(x) - x * math.sqrt(1.0 - x * x))


def headroom(wavelength_um: float, f_number: float, frequency_lpmm: float,
             measured_mtf: Optional[float] = None) -> dict:
    """给出截止频率、归一化频率、理论上限，以及（可选）实测值占上限的比例。"""
    cutoff = diffraction_cutoff(wavelength_um, f_number)
    ceiling = diffraction_mtf(wavelength_um, f_number, frequency_lpmm)
    data = {
        "wavelength_um": float(wavelength_um),
        "f_number": float(f_number),
        "frequency_lp_per_mm": float(frequency_lpmm),
        "cutoff_lp_per_mm": round(cutoff, 2),
        "normalized_frequency": round(frequency_lpmm / cutoff, 4) if cutoff else None,
        "mtf_ceiling": round(ceiling, 4),
        "value_basis": "ESTIMATE",
        "note": "解析衍射极限（无像差圆孔），不是 Zemax 追迹结果；用于判断还有多少余量。",
        "source": SOURCE,
    }
    if measured_mtf is not None:
        data["measured_mtf"] = float(measured_mtf)
        data["achieved_ratio"] = round(float(measured_mtf) / ceiling, 4) if ceiling > 0 else None
    return data
