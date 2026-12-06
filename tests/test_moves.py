"""结构动作授权与插入补偿。

结构改动不在 brief.authority.structure 里必须拒绝并返回提案；这是"每次都在对话里
提案"的机械保证。
"""
from __future__ import annotations

import pytest

from zemax_mcp.domain import brief as brief_domain
from zemax_mcp.domain import moves


def _brief(structure=None):
    brief = brief_domain.draft("T", [{"id": "m", "kind": "image_quality", "metric": "MTF",
                                      "frequency_lp_mm": 35, "field": "worst",
                                      "direction": "both", "op": ">=", "value": 0.3}],
                               {"continuous": [1, 2, 3]})
    for record in structure or []:
        brief = brief_domain.add_structure_approval(
            brief, kind=record["kind"], surfaces=record["surfaces"],
            rationale=record.get("rationale", "test"))
    return brief


def test_unapproved_structure_is_rejected_with_proposal():
    payload = moves.authorize(_brief(), "glass_change", [33])
    assert payload["code"] == "structure_not_approved"
    assert payload["proposal"]["kind"] == "glass_change"
    assert payload["proposal"]["surfaces"] == [33]


def test_approved_structure_passes():
    brief = _brief([{"kind": "glass_change", "surfaces": [33]}])
    assert moves.authorize(brief, "glass_change", [33]) is None


def test_approval_on_other_surface_does_not_count():
    brief = _brief([{"kind": "glass_change", "surfaces": [33]}])
    payload = moves.authorize(brief, "glass_change", [34])
    assert payload is not None


def test_no_brief_rejects_everything():
    payload = moves.authorize(None, "element_add", [10])
    assert payload["code"] == "structure_not_approved"


def test_unknown_kind_rejected():
    payload = moves.authorize(_brief(), "teleport", [1])
    assert payload["code"] == "unknown_structure_kind"


def test_air_gap_compensation_is_t_over_n():
    # 实测 2.5 mm / 1.589 = 1.573 mm
    assert abs(moves.air_gap_compensation(2.5, 1.589) - 1.573) < 0.001


def test_air_gap_compensation_rejects_bad_input():
    with pytest.raises(ValueError):
        moves.air_gap_compensation(0, 1.5)
    with pytest.raises(ValueError):
        moves.air_gap_compensation(2.5, 1.0)
