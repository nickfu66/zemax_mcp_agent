"""事实型诊断的离线测试。

诊断是纯函数（只读后端），不需要 Zemax 就能测——这正是把它和引擎分开的原因。
"""
from __future__ import annotations

import pytest

from zemax_mcp.domain.diagnose import (
    Diagnosis, _violations_from_curves, diagnose, mtf_curve_monotonic, sanity_check,
)


class FakeBackend:
    """只实现诊断会读的方法。"""

    def __init__(self, surfaces=None, curves=None, merit=0.12):
        self._surfaces = surfaces or []
        self._curves = curves or []
        self._merit = merit

    def describe(self):
        return {"surfaces": self._surfaces}

    def first_order(self):
        return {"f_number": 17.5}

    def spot(self):
        return {"per_field": [{"rms_um": 12.0}, {"rms_um": 18.0}],
                "max_rms_um": 18.0}

    def mtf_curve(self, sampling=None, max_frequency=None):
        return {"per_field": self._curves}

    def mtf(self, frequency):
        return {"per_field": [{"tangential": 0.3, "sagittal": 0.35}]}

    def merit_value(self):
        return self._merit


def test_sanity_check_flags_absurd_conic():
    backend = FakeBackend([
        {"index": 31, "radius": None, "thickness": -4.0, "conic": 1e72},
        {"index": 33, "radius": -33.6, "thickness": -35.0, "conic": -1.4},
    ])
    problems = sanity_check(backend, [31, 33], k_lim=10.0)
    assert any("面31" in item for item in problems)
    assert not any("面33" in item for item in problems)


def test_sanity_check_clean_system_passes():
    backend = FakeBackend([{"index": 33, "radius": -33.6, "thickness": -35.0, "conic": -1.4}])
    assert sanity_check(backend, [33]) == []


def test_sanity_check_flags_tiny_radius_and_huge_thickness():
    backend = FakeBackend([{"index": 7, "radius": 0.05, "thickness": 5000.0, "conic": 0.0}])
    problems = sanity_check(backend, [7])
    assert any("曲率半径" in item for item in problems)
    assert any("厚度" in item for item in problems)


def test_sanity_check_flags_runaway_asphere_parm():
    class ParmBackend(FakeBackend):
        def read_parms(self, index):
            return {"index": index, "parms": {"parm1": 1e5, "parm2": -1.5e-4}}

    backend = ParmBackend([{"index": 33, "radius": -33.6, "thickness": -35.0, "conic": -1.4}])
    problems = sanity_check(backend, [33])
    assert any("parm1" in item for item in problems)
    assert not any("parm2" in item for item in problems)


def test_violations_detect_rising_mtf():
    curves = [{"field_index": 0, "frequencies": [10.0, 20.0, 30.0],
               "tangential": [0.6, 0.5, 0.55], "sagittal": [0.6, 0.5, 0.4]}]
    violations = _violations_from_curves(curves, low=10.0, high=30.0, tolerance=0.02)
    assert len(violations) == 1
    assert "tangential" in violations[0]


def test_violations_ignore_rise_below_tolerance():
    curves = [{"field_index": 0, "frequencies": [10.0, 20.0],
               "tangential": [0.5, 0.51], "sagittal": [0.5, 0.4]}]
    assert _violations_from_curves(curves, low=10.0, high=20.0, tolerance=0.02) == []


def test_curve_monotonic_reports_max_rise():
    backend = FakeBackend(curves=[{"field_index": 0, "frequencies": [10.0, 20.0, 30.0],
                                   "tangential": [0.6, 0.5, 0.58],
                                   "sagittal": [0.6, 0.5, 0.4]}])
    ok, violations, meta = mtf_curve_monotonic(backend, low=10.0, high=30.0)
    assert ok is False
    assert violations
    assert meta["max_rise"] == pytest.approx(0.08, abs=1e-6)


def test_diagnose_reports_dead_fields_when_no_light():
    class Dead(FakeBackend):
        def spot(self):
            return {"per_field": [{"rms_um": 0.0}, {"rms_um": 12.0}], "max_rms_um": 12.0}

    diag = diagnose(Dead(), freq_target=35.0)
    assert diag.dead_fields == [1]
    assert diag.spot_max_um == 12.0


def test_diagnose_surfaces_runaway_coefficients():
    """诊断必须报出系数失控（圆锥/非球面系数被推到天文数字），不再只看 gates。"""
    class Runaway(FakeBackend):
        def describe(self):
            return {"surfaces": [
                {"index": 0, "is_object": True},
                {"index": 1, "radius": -33.6, "thickness": -35.0, "conic": 1e72},
            ]}

    diag = diagnose(Runaway(), freq_target=35.0)
    assert any("面1" in p and "圆锥" in p for p in diag.sanity_problems), diag.sanity_problems


def test_diagnose_marks_tracing_dead_on_sentinel_f_number():
    class Dead(FakeBackend):
        def first_order(self):
            return {"f_number": 10000.0}

    assert diagnose(Dead(), freq_target=35.0).tracing_ok is False


def test_diagnose_flags_invalid_merit():
    diag = diagnose(FakeBackend(merit=9e9), freq_target=35.0)
    assert diag.merit_invalid is True


def test_diagnose_reads_both_frequencies():
    curves = [{"field_index": 0, "frequencies": [30.0, 35.0, 40.0, 45.0],
               "tangential": [0.5, 0.4, 0.35, 0.3],
               "sagittal": [0.5, 0.42, 0.36, 0.31]}]
    diag = diagnose(FakeBackend(curves=curves), freq_target=35.0, freq_stretch=40.0)
    assert diag.mtf_target == pytest.approx(0.4, abs=1e-6)
    assert diag.mtf_stretch == pytest.approx(0.35, abs=1e-6)


def test_diagnosis_is_pure_data():
    """Diagnosis 只能装测量事实：不得出现 action / suggestion 之类的决策字段。"""
    fields = set(Diagnosis().as_dict())
    assert not any(key in fields for key in ("action", "suggestion", "next_stage", "reason"))
