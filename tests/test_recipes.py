"""merit 配方：吸收 staged_optimize.py 的 maximin 与三阶段 merit 构建。

配方产出操作数计划（纯数据），锁住本案真正生效的方法，防止它只留在脚本里。
"""
from __future__ import annotations

from zemax_mcp.domain import recipes


def test_maximin_weights_upweight_two_worst_fields():
    weights = recipes.maximin_weights([0.4, 0.1, 0.3])
    assert weights == {2: 20.0, 3: 8.0}


def test_maximin_ignores_dead_fields():
    weights = recipes.maximin_weights([None, 0.2, 0.5])
    assert 1 not in weights
    assert weights[2] == 20.0


def test_spot_plan_uses_rsce_per_field_and_wavelength():
    plan = recipes.build("spot", fields=[1, 2])
    ops = [p["operand"] for p in plan]
    assert ops.count("RSCE") == 4  # 2 波长 × 2 视场


def test_wave_plan_uses_rwce_not_opdx():
    plan = recipes.build("wave", fields=[1, 2])
    ops = {p["operand"] for p in plan}
    assert ops == {"RWCE"}, "波前阶段必须用 RWCE，不能用主光线 OPDX"


def test_mtf_plan_sets_expected_target_not_zero():
    plan = recipes.build("mtf", fields=[1], freqs=[35.0])
    mtf_ops = [p for p in plan if p["operand"] in ("MTFT", "MTFS")]
    assert mtf_ops and all(p["target"] == recipes.MTF_GOAL for p in mtf_ops)
    assert all(p["cells"]["Param2"] == 0 for p in mtf_ops), "Param2=0 多色"


def test_mtf_plan_includes_rsce_sentinel():
    plan = recipes.build("mtf", fields=[1, 2], freqs=[35.0])
    assert any(p["operand"] == "RSCE" for p in plan), "MTF 阶段要有 RSCE 哨兵防丢光"


def test_efl_lock_is_first_operand():
    plan = recipes.build("mtf", fields=[1], efl_target=200.0)
    assert plan[0]["operand"] == "EFFL"
    assert plan[0]["target"] == 200.0


def test_thickness_bounds_emit_signed_mnct_mxct():
    plan = recipes.build("spot", fields=[1], thickness_bounds={33: (-190.0, -3.0)})
    mnct = [p for p in plan if p["operand"] == "MNCT"][0]
    mxct = [p for p in plan if p["operand"] == "MXCT"][0]
    assert mnct["target"] == -190.0 and mxct["target"] == -3.0


def test_conic_bounds_emit_colt_cogt():
    plan = recipes.build("spot", fields=[1], conic_surfaces=[35], k_lim=10.0)
    assert {p["operand"] for p in plan} >= {"COLT", "COGT"}


def test_unknown_kind_raises():
    try:
        recipes.build("nonsense", fields=[1])
    except ValueError:
        return
    raise AssertionError("未知 kind 必须报错")


def test_summarize_counts_operands():
    plan = recipes.build("mtf", fields=[1], freqs=[35.0])
    summary = recipes.summarize(plan)
    assert summary["operands"] == len(plan)
    assert summary["by_type"]["MTFT"] == 1
