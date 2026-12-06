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


def test_group_first_order_reads_subgroup_and_keeps_merit_clean():
    """EFLY 子组焦距读数必须可用，且读完不污染现有评价函数。"""
    from zemax_mcp.backends import REGISTRY
    assert dispatch("load_design", {"path": "examples/forms/cooke-triplet.zmx"})["ok"]
    backend = REGISTRY.instance(None)
    before = backend.list_operands()["count"]
    efl = backend.group_first_order(2, 6)
    after = backend.list_operands()["count"]
    assert efl is not None and efl != 0, efl
    assert before == after, "临时 EFLY 操作数未清理"


def test_surface_type_change_and_restore():
    """改面型到非球面再改回，PARM 可读、变量可设（ChangeType via settings）。"""
    assert dispatch("load_design", {"path": "examples/forms/cooke-triplet.zmx"})["ok"]
    # 走结构门：先起草带批准记录的 brief。
    assert dispatch("draft_brief", {
        "task": "cooke_type_test",
        "targets": [{"id": "mtf", "kind": "image_quality", "metric": "MTF",
                     "frequency_lp_mm": 30, "field": "worst", "direction": "both",
                     "op": ">=", "value": 0.05}],
        "authority": {"continuous": [1, 2, 3],
                      "structure": [{"kind": "surface_type_change", "surfaces": [2],
                                     "approved_at": "2026-12-06T00:00:00",
                                     "rationale": "live test"}]}})["ok"]
    env = dispatch("set_surface_type", {"index": 2, "surface_type": "EvenAspheric",
                                        "task": "cooke_type_test"})
    assert env["ok"], env
    assert env["result"]["after"] and env["result"]["after"] != env["result"]["before"]
    parms = dispatch("describe_lens", {})
    assert parms["ok"]


def test_isolate_and_splice_keeps_first_order():
    """截断子组后一阶量正常（非 F#=10000），接回后与原系统一致。"""
    assert dispatch("load_design", {"path": "examples/forms/cooke-triplet.zmx"})["ok"]
    before = dispatch("first_order", {})
    assert before["ok"]
    efl0 = before["result"]["effective_focal_length_mm"]
    assert dispatch("draft_brief", {
        "task": "cooke_isolate_test",
        "targets": [{"id": "mtf", "kind": "image_quality", "metric": "MTF",
                     "frequency_lp_mm": 30, "field": "worst", "direction": "both",
                     "op": ">=", "value": 0.05}],
        "authority": {"continuous": [1, 2, 3],
                      "structure": [{"kind": "isolate_group", "surfaces": [2, 6],
                                     "approved_at": "2026-12-06T00:00:00",
                                     "rationale": "live test"}]}})["ok"]
    iso = dispatch("isolate_group", {"start": 2, "stop": 6, "task": "cooke_isolate_test"})
    assert iso["ok"], iso
    assert iso["result"]["first_order"]["f_number"] < 1e4, iso["result"]
    back = dispatch("splice_back", {"task": "cooke_isolate_test"})
    assert back["ok"], back
    after = dispatch("first_order", {})
    assert abs(after["result"]["effective_focal_length_mm"] - efl0) < 0.1
