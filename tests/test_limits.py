"""衍射极限估算：数值必须与已知解析值一致，且 vendor 与内置公式一致。"""
import math

import pytest

from zemax_mcp.domain.limits import diffraction_cutoff, diffraction_mtf, headroom


def test_cutoff_matches_known_value():
    # 1/(λ·F#)，λ=0.54607 µm、F/17.555 -> 104.3 lp/mm
    assert diffraction_cutoff(0.54607, 17.555) == pytest.approx(104.3, abs=0.5)


def test_diffraction_mtf_matches_smith_formula():
    assert diffraction_mtf(0.54607, 17.555, 50.0) == pytest.approx(0.414, abs=0.005)
    assert diffraction_mtf(0.54607, 24.317, 50.0) == pytest.approx(0.222, abs=0.005)
    # 截止频率以上必须是 0
    assert diffraction_mtf(0.54607, 17.555, 200.0) == 0.0


def test_headroom_reports_achieved_ratio():
    data = headroom(0.54607, 17.555, 50.0, measured_mtf=0.3515)
    assert data["value_basis"] == "ESTIMATE"
    assert data["achieved_ratio"] == pytest.approx(0.849, abs=0.01)


def test_vendor_matches_builtin_formula():
    optics = pytest.importorskip("vendor.optical_design._lib.optics")
    for x in (0.1, 0.3, 0.5, 0.7, 0.9):
        builtin = (2.0 / math.pi) * (math.acos(x) - x * math.sqrt(1.0 - x * x))
        assert optics.mtf_diffraction(x) == pytest.approx(builtin, abs=1e-12)


def test_vendored_mc_stats_usable():
    stats = pytest.importorskip("vendor.optivibe.mc_stats")
    interval = stats.wilson_interval(45, 50)
    assert interval.point == pytest.approx(0.9)
    assert interval.lower < interval.point < interval.upper


def test_tool_works_without_backend():
    from zemax_mcp import dispatch

    result = dispatch("diffraction_limit", {"f_number": 24.317, "wavelength_um": 0.54607,
                                            "frequency": 50, "measured_mtf": 0.1864})
    assert result["ok"], result
    data = result["result"]
    assert data["mtf_ceiling"] == pytest.approx(0.222, abs=0.005)
    assert data["origin"] == "explicit"
