"""brief 数据模型：起草、校验、修订、结构批准。

brief 是口径的唯一真相；这些测试锁住"口径只能升版本改、结构改动必须留痕"。
"""
from __future__ import annotations

import pytest

from zemax_mcp.domain import brief as brief_domain


def _mtf_target(**over):
    target = {"id": "mtf", "kind": "image_quality", "metric": "MTF",
              "frequency_lp_mm": 35, "field": "worst", "direction": "both",
              "op": ">=", "value": 0.33}
    target.update(over)
    return target


def test_draft_sets_version_one_and_history():
    brief = brief_domain.draft("T1", [_mtf_target()], {"continuous": [26, 32]})
    assert brief["version"] == 1
    assert brief["history"][0]["reason"] == "draft"
    assert brief["feasibility"]["checked"] is False


def test_draft_rejects_unknown_op():
    with pytest.raises(brief_domain.BriefError):
        brief_domain.draft("T1", [_mtf_target(op="~=")])


def test_draft_rejects_duplicate_ids():
    with pytest.raises(brief_domain.BriefError):
        brief_domain.draft("T1", [_mtf_target(), _mtf_target()])


def test_draft_rejects_mtf_value_above_one():
    with pytest.raises(brief_domain.BriefError):
        brief_domain.draft("T1", [_mtf_target(value=1.5)])


def test_efly_requires_two_surfaces():
    with pytest.raises(brief_domain.BriefError):
        brief_domain.draft("T1", [{"id": "g", "kind": "first_order", "metric": "EFLY",
                                   "op": "==", "value": 200.0, "surfaces": [26]}])


def test_validate_warns_on_eq_without_tolerance():
    brief = brief_domain.draft("T1", [{"id": "e", "kind": "first_order", "metric": "EFFL",
                                       "op": "==", "value": 50.0}], {"continuous": [1]})
    codes = {f["code"] for f in brief_domain.validate(brief)}
    assert "eq_without_tolerance" in codes


def test_validate_warns_without_image_quality():
    brief = brief_domain.draft("T1", [{"id": "e", "kind": "first_order", "metric": "EFFL",
                                       "op": ">=", "value": 50.0}], {"continuous": [1]})
    assert "no_image_quality" in {f["code"] for f in brief_domain.validate(brief)}


def test_revise_bumps_version_and_resets_feasibility():
    brief = brief_domain.draft("T1", [_mtf_target()], {"continuous": [26]})
    brief = brief_domain.set_feasibility(brief, checked=True, feasible=True)
    revised = brief_domain.revise(brief, targets=[_mtf_target(value=0.4)],
                                  reason="目标提到 0.4")
    assert revised["version"] == 2
    assert revised["feasibility"]["checked"] is False
    assert revised["history"][-1]["reason"] == "目标提到 0.4"


def test_revise_requires_reason():
    brief = brief_domain.draft("T1", [_mtf_target()], {"continuous": [26]})
    with pytest.raises(brief_domain.BriefError):
        brief_domain.revise(brief, targets=[_mtf_target()], reason="  ")


def test_add_structure_approval_records_and_bumps():
    brief = brief_domain.draft("T1", [_mtf_target()], {"continuous": [26]})
    out = brief_domain.add_structure_approval(
        brief, kind="glass_change", surfaces=[33], rationale="PARAXIAL 换实际球面")
    assert out["version"] == 2
    assert out["authority"]["structure"][0]["kind"] == "glass_change"
    assert out["authority"]["structure"][0]["rationale"]


def test_is_feasible_only_true_when_checked_and_feasible():
    brief = brief_domain.draft("T1", [_mtf_target()], {"continuous": [26]})
    assert not brief_domain.is_feasible(brief)
    assert brief_domain.is_feasible(
        brief_domain.set_feasibility(brief, checked=True, feasible=True))
    assert not brief_domain.is_feasible(
        brief_domain.set_feasibility(brief, checked=True, feasible=False))
