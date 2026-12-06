"""账本与两档回路判定。

锁住 spec 里的回归：
- probe 档永不写 best（G5）
- merit 降了但 MTF 归零 → 拒绝（G6/G7）
- 同类连续无改善 → 动作类耗尽
"""
from __future__ import annotations

from zemax_mcp.domain import brief as brief_domain, ledger, loop


def _brief(value=0.3):
    return brief_domain.draft("T", [{"id": "mtf", "kind": "image_quality", "metric": "MTF",
                                     "frequency_lp_mm": 35, "field": "worst",
                                     "direction": "both", "op": ">=", "value": value}],
                              {"continuous": [1, 2, 3]})


def _measured(t=0.5, s=0.5, rms=5.0):
    return {"first_order": {"effective_focal_length_mm": 50.0},
            "mtf_by_freq": {35.0: {"per_field": [{"field_index": 0, "tangential": t,
                                                  "sagittal": s}]}},
            "spot": {"per_field": [{"rms_um": rms}]},
            "description": {"surfaces": [{"material": ""}]}}


def _move(cls="continuous"):
    return {"class": cls, "tool": "set_variables", "args": {}}


def test_accept_round_becomes_best():
    out = loop.evaluate_round(_brief(), _measured(), tier="accept",
                              move=_move(), nodes=[])
    assert out["accepted"] and out["is_best"]


def test_probe_round_never_becomes_best():
    out = loop.evaluate_round(_brief(), _measured(), tier="probe",
                              move=_move(), nodes=[])
    assert out["accepted"]
    assert not out["is_best"], "G5：probe 档不得写 best"


def test_merit_drop_but_mtf_zero_is_rejected():
    """回归：merit 降了但六个视场 MTF 归零——必须拒绝，best 不更新。"""
    measured = _measured(t=0.0, s=0.0)
    measured["merit"] = 1.0
    out = loop.evaluate_round(_brief(), measured, tier="accept", move=_move(), nodes=[])
    assert not out["accepted"]
    assert not out["is_best"]
    assert out["verdict"]["failed"] == ["mtf"]


def test_dead_field_blocks_acceptance():
    out = loop.evaluate_round(_brief(), _measured(rms=0.0), tier="accept",
                              move=_move(), nodes=[])
    assert not out["accepted"]
    assert any(f["code"] == "dead_fields" for f in out["findings"])


def test_unauthorized_diff_blocks_acceptance():
    out = loop.evaluate_round(_brief(), _measured(), tier="accept", move=_move(),
                              nodes=[], diff={"authorized_only": False, "changed": [9]})
    assert not out["accepted"]
    assert any(f["code"] == "unauthorized_structure_change" for f in out["findings"])


def test_move_class_exhausts_after_three_failures():
    nodes = []
    out = None
    for _ in range(3):
        out = loop.evaluate_round(_brief(), _measured(t=0.0, s=0.0), tier="accept",
                                  move=_move("continuous"), nodes=nodes)
        nodes.append(out["node"])
    assert out["move_class_exhausted"]
    assert out["move_class_streak"] >= 3
    assert "structure" in out["untried_classes"]


def test_streak_resets_after_accept():
    nodes = [{"node": 1, "move": {"class": "continuous"}, "accepted": False},
             {"node": 2, "move": {"class": "continuous"}, "accepted": True}]
    assert ledger.move_class_streak(nodes, "continuous") == 0


def test_best_node_ignores_probe():
    nodes = [{"node": 1, "accepted": True, "tier": "probe"},
             {"node": 2, "accepted": True, "tier": "accept"}]
    assert ledger.best_node(nodes)["node"] == 2


def test_parse_skips_malformed_lines():
    nodes = ledger.parse(['{"node": 1}', "not json", "", '{"no_node": 2}'])
    assert [n["node"] for n in nodes] == [1]
