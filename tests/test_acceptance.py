"""验收与可行性的纯逻辑。

验收必须按独立测量判定（不是 merit）；可行性必须拦下高于衍射上限的目标。
"""
from __future__ import annotations

from zemax_mcp.domain import acceptance, brief as brief_domain, feasibility


def _brief(*targets, continuous=(1, 2)):
    return brief_domain.draft("T1", list(targets), {"continuous": list(continuous)})


def _mtf(freq=35, value=0.33, field="worst"):
    return {"id": "mtf", "kind": "image_quality", "metric": "MTF",
            "frequency_lp_mm": freq, "field": field, "direction": "both",
            "op": ">=", "value": value}


def _mtf_measure(rows):
    return {"mtf": {"per_field": rows, "min_mtf": min(
        min(r["tangential"], r["sagittal"]) for r in rows)}}


def _row(i, t, s):
    return {"field_index": i, "tangential": t, "sagittal": s}


# ---- acceptance ----

def test_acceptance_passes_when_worst_field_meets_target():
    report = acceptance.evaluate(_brief(_mtf(value=0.3)), _mtf_measure(
        [_row(0, 0.5, 0.45), _row(1, 0.4, 0.35)]))
    assert report["accepted"], report


def test_acceptance_fails_when_any_field_below_target():
    """G8：用最差视场判定，不是平均。"""
    report = acceptance.evaluate(_brief(_mtf(value=0.3)), _mtf_measure(
        [_row(0, 0.9, 0.9), _row(1, 0.2, 0.25)]))
    assert not report["accepted"]
    assert "mtf" in report["failed"]


def test_acceptance_uses_independent_measurement_not_merit():
    """merit 再好也不能让验收通过；只看 MTF 实测。"""
    measured = _mtf_measure([_row(0, 0.1, 0.1)])
    measured["merit"] = 0.0001
    report = acceptance.evaluate(_brief(_mtf(value=0.3)), measured)
    assert not report["accepted"]


def test_acceptance_unknown_when_no_rays():
    report = acceptance.evaluate(_brief(_mtf(value=0.3)), {"mtf": {"per_field": []}})
    assert report["unknown"] == ["mtf"]
    assert not report["accepted"]


def test_acceptance_tolerance_on_equality():
    brief = _brief({"id": "efl", "kind": "first_order", "metric": "EFFL",
                    "op": "==", "value": 50.0, "tolerance": 0.5})
    ok = acceptance.evaluate(brief, {"first_order": {"effective_focal_length_mm": 50.3}})
    bad = acceptance.evaluate(brief, {"first_order": {"effective_focal_length_mm": 51.2}})
    assert ok["accepted"]
    assert not bad["accepted"]


def test_acceptance_structural_element_count():
    brief = _brief({"id": "n", "kind": "structural", "metric": "element_count",
                    "op": "<=", "value": 2})
    desc = {"description": {"surfaces": [{"material": "N-BK7"}, {"material": ""},
                                         {"material": "F2"}, {"material": "SF2"}]}}
    report = acceptance.evaluate(brief, desc)
    assert not report["accepted"]


def test_compare_mtf_returns_none_without_mtf_targets():
    brief = _brief({"id": "efl", "kind": "first_order", "metric": "EFFL",
                    "op": ">=", "value": 50.0})
    assert acceptance.compare_mtf(brief, _mtf_measure([_row(0, 0.5, 0.5)])) is None


# ---- feasibility ----

def _description(waves=(0.486, 0.546, 0.656)):
    return {"surfaces": [{"material": ""} for _ in range(6)],
            "wavelengths": [{"wavelength_um": w} for w in waves],
            "stop_surface": 1}


def test_feasibility_rejects_target_above_diffraction_ceiling():
    # F/2 在 0.486um 下、150 lp/mm 的 MTF 上限远低于 0.9
    brief = _brief(_mtf(freq=150, value=0.9))
    report = feasibility.check(brief, _description(), {"f_number": 2.0})
    assert report["feasible"] is False
    assert any(c["status"] == "unreachable" for c in report["checks"])


def test_feasibility_accepts_modest_target():
    brief = _brief(_mtf(freq=30, value=0.2))
    report = feasibility.check(brief, _description(), {"f_number": 5.0})
    assert report["feasible"] is True


def test_feasibility_flags_out_of_range_surface_pair():
    brief = _brief({"id": "g", "kind": "first_order", "metric": "EFLY",
                    "op": "==", "value": 200.0, "surfaces": [26, 99],
                    "tolerance": 0.5})
    report = feasibility.check(brief, _description(), {"f_number": 5.0})
    assert report["feasible"] is False


def test_feasibility_notes_carry_fix():
    brief = _brief(_mtf(freq=150, value=0.9))
    report = feasibility.check(brief, _description(), {"f_number": 2.0})
    assert report["notes"], "不可达时必须给出要放宽的那一条"
