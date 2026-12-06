"""质量门在折转系统（负厚度）上的行为。

这一组测试锁住一个曾经真实发生过的误判：
质量门把折转系统的合法负厚度全部当成 critical，38 个假 critical 让每一轮优化都被回滚。
"""
from __future__ import annotations

import pytest

from zemax_mcp.domain.gates import _thickness_directions, run_gates


def _surf(index, thickness, *, material="", type_="Standard", sd=10.0):
    return {"index": index, "type": type_, "radius": 50.0, "thickness": thickness,
            "material": material, "conic": 0.0, "semi_diameter": sd,
            "is_object": index == 0, "is_image": False}


def _folded():
    """镜面折转：1..9 正厚度，10 是 MIRROR，11 之后全部负厚度。"""
    surfaces = [_surf(0, 1e10, sd=0.0)]
    for i in range(1, 10):
        surfaces.append(_surf(i, 5.0 if i % 2 else 3.0,
                              material="H-ZK3A" if i % 2 == 0 else ""))
    surfaces.append(_surf(10, 0.0, material="MIRROR"))
    surfaces.append(_surf(11, 0.0, type_="CoordinateBreak", sd=0.0))
    for i in range(12, 16):
        surfaces.append(_surf(i, -4.0 if i % 2 else -2.5,
                              material="H-LAF4" if i % 2 == 0 else ""))
    surfaces.append(_surf(16, -10.0))
    return surfaces


def test_directions_flip_after_mirror():
    directions = _thickness_directions(_folded())
    assert directions[1] == 1
    assert directions[9] == 1
    assert directions[11] == -1
    assert directions[14] == -1


def test_folded_system_not_flagged_as_broken():
    description = {"surfaces": _folded(), "aperture": {"value": 12.0},
                   "stop_surface": 5, "fields": [{"y": 0.0}],
                   "wavelengths": [{"wavelength_um": 0.54607}]}
    result = run_gates(description)
    codes = {f["code"] for f in result["findings"] if f["severity"] == "critical"}
    assert "air_gap" not in codes
    assert "glass_thickness" not in codes


def test_positive_thickness_after_mirror_is_flagged():
    surfaces = _folded()
    surfaces[14]["thickness"] = 4.0      # 折转之后写成正号 = 光路折回（14 面是玻璃）
    description = {"surfaces": surfaces, "aperture": {"value": 12.0},
                   "stop_surface": 5, "fields": [{"y": 0.0}],
                   "wavelengths": [{"wavelength_um": 0.54607}]}
    result = run_gates(description)
    bad = [f for f in result["findings"]
           if f["code"] == "glass_thickness" and f["severity"] == "critical"]
    assert bad, "折转系统里正厚度必须被报出来"
    assert bad[0]["evidence"]["surface"] == 14


def test_tracing_dead_gate():
    description = {"surfaces": _folded(), "aperture": {"value": 12.0},
                   "stop_surface": 5, "fields": [{"y": 0.0}],
                   "wavelengths": [{"wavelength_um": 0.54607}]}
    measured = {"first_order": {"f_number": 10000.0}}
    result = run_gates(description, measured)
    assert any(f["code"] == "tracing_dead" for f in result["findings"])


def test_merit_invalid_gate():
    description = {"surfaces": _folded(), "aperture": {"value": 12.0},
                   "stop_surface": 5, "fields": [{"y": 0.0}],
                   "wavelengths": [{"wavelength_um": 0.54607}]}
    measured = {"merit": 9e9}
    result = run_gates(description, measured)
    assert any(f["code"] == "merit_invalid" for f in result["findings"])


def test_dead_field_detected():
    description = {"surfaces": _folded(), "aperture": {"value": 12.0},
                   "stop_surface": 5, "fields": [{"y": 0.0}],
                   "wavelengths": [{"wavelength_um": 0.54607}]}
    measured = {"spot": {"max_rms_um": 5.0,
                         "per_field": [{"rms_um": 5.0}, {"rms_um": 6.0}, {"rms_um": 0}]}}
    result = run_gates(description, measured)
    hit = [f for f in result["findings"] if f["code"] == "ray_quality"]
    assert hit and hit[0]["evidence"]["fields"] == [3]
