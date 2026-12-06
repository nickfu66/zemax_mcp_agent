"""真实 OpticStudio 冒烟测试；无安装/无 pythonnet 时自动跳过。

只测仍存在的工具：load / first_order / spot / mtf / set_solve / optimize /
diagnose / diffraction_limit。
"""
from __future__ import annotations

import pytest

from zemax_mcp import dispatch
from zemax_mcp.config import find_install_dir, pythonnet_status

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(
        not find_install_dir() or not pythonnet_status().get("available"),
        reason="需要本机 OpticStudio + pythonnet",
    ),
]


def test_load_and_measure_cooke():
    env = dispatch("load_design", {"path": "examples/forms/cooke-triplet.zmx"})
    assert env["ok"], env
    first = dispatch("first_order", {})
    assert first["ok"], first
    assert abs(first["result"]["effective_focal_length_mm"] - 50.0) < 0.5
    spot = dispatch("spot", {})
    assert spot["ok"], spot
    assert spot["result"]["max_rms_um"] > 0
    mtf = dispatch("mtf", {"frequency": 50})
    assert mtf["ok"], mtf
    assert 0 <= mtf["result"]["min_mtf"] <= 1


def test_diagnose_reports_facts_only():
    assert dispatch("load_design", {"path": "examples/forms/cooke-triplet.zmx"})["ok"]
    env = dispatch("diagnose", {"freq_target": 50})
    assert env["ok"], env
    diag = env["result"]["diagnosis"]
    assert diag["tracing_ok"] is True, diag
    assert diag["spot_max_um"] > 0, diag
    assert "suggested_action" not in env["result"], "诊断不得给建议"


def test_variables_optimize():
    assert dispatch("load_design", {"path": "examples/forms/cooke-triplet.zmx"})["ok"]
    # G1：optimize 前必须有已过可行性的 brief。
    assert dispatch("draft_brief", {
        "task": "cooke_live_test",
        "targets": [{"id": "mtf", "kind": "image_quality", "metric": "MTF",
                     "frequency_lp_mm": 30, "field": "worst", "direction": "both",
                     "op": ">=", "value": 0.05}],
        "authority": {"continuous": [1, 2, 3, 4, 5, 6]}})["ok"]
    feas = dispatch("feasibility", {"task": "cooke_live_test"})
    assert feas["ok"] and feas["result"]["feasible"], feas
    for index in (1, 2, 3, 4, 5, 6):
        assert dispatch("set_solve", {"index": index, "field": "radius",
                                      "kind": "variable"})["ok"]
    # G2：optimize 前必须有非空评价函数，否则会被 check_merit 拒绝。
    assert dispatch("clear_merit", {})["ok"]
    assert dispatch("add_operand", {"operand": "EFFL", "target": 50.0,
                                    "weight": 20.0})["ok"]
    opt = dispatch("optimize", {"cycles": "Fixed_1_Cycle", "timeout_s": 120,
                                "task": "cooke_live_test"})
    assert opt["ok"], opt


def test_diffraction_limit_needs_no_backend():
    env = dispatch("diffraction_limit", {"f_number": 5.0, "frequency": 50})
    assert env["ok"], env
    assert 0 <= env["result"]["mtf_ceiling"] <= 1
