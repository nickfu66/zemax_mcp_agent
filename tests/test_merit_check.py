"""check_merit 与 G2/G10 门的离线测试。

check_merit 是 D3（评价函数失控）的直接对策：它必须在不连 Zemax 的前提下，
把"这个 merit 一定会把镜头优化坏"的已知形态判成 critical。
"""
from __future__ import annotations

from zemax_mcp.domain.merit import check_merit


def _op(index, type_, *, target=0.0, weight=1.0, cells=None, value=0.0):
    return {"index": index, "type": type_, "target": target, "weight": weight,
            "value": value, "contribution": 0.0, "cells": cells or {}}


def _ops(*rows):
    return {"count": len(rows), "operands": list(rows)}


def _codes(report):
    return {f["code"] for f in report["findings"] if f["severity"] == "critical"}


def test_empty_merit_is_critical():
    report = check_merit({}, _ops(), {"variable_count": 4, "merit": 0.1})
    assert not report["ready"]
    assert "no_merit" in _codes(report)


def test_zero_variables_is_critical():
    report = check_merit({}, _ops(_op(1, "EFFL", target=50, weight=20)),
                         {"variable_count": 0, "merit": 0.1})
    assert "no_variables" in _codes(report)


def test_merit_sentinel_is_critical():
    report = check_merit({}, _ops(_op(1, "EFFL", target=50, weight=20)),
                         {"variable_count": 4, "merit": 9e9})
    assert "merit_uncomputable" in _codes(report)


def test_mtf_target_zero_is_critical():
    report = check_merit({}, _ops(_op(1, "MTFT", target=0.0, weight=4,
                                      cells={"Param2": 0})),
                         {"variable_count": 4, "merit": 0.1})
    assert "mtf_target_zero" in _codes(report)


def test_mtf_nonzero_target_passes_that_check():
    report = check_merit({}, _ops(_op(1, "MTFT", target=0.35, weight=4,
                                      cells={"Param2": 0})),
                         {"variable_count": 4, "merit": 0.1})
    assert "mtf_target_zero" not in _codes(report)


def test_mtf_monochrome_is_warning_not_critical():
    report = check_merit({}, _ops(_op(1, "MTFS", target=0.35, weight=4,
                                      cells={"Param2": 2})),
                         {"variable_count": 4, "merit": 0.1})
    codes = {f["code"] for f in report["findings"]}
    assert "mtf_not_polychromatic" in codes
    assert "mtf_not_polychromatic" not in _codes(report)


def test_opdx_main_ray_is_critical():
    report = check_merit({}, _ops(_op(1, "OPDX", target=0.0, weight=1,
                                      cells={"Param1": 0, "Param2": 0})),
                         {"variable_count": 4, "merit": 0.1})
    assert "wavefront_pupil_single_point" in _codes(report)


def test_negative_weight_is_critical():
    report = check_merit({}, _ops(_op(1, "EFFL", target=50, weight=-3)),
                         {"variable_count": 4, "merit": 0.1})
    assert "negative_weight" in _codes(report)


def test_tracing_dead_f_number_is_critical():
    report = check_merit({}, _ops(_op(1, "EFFL", target=50, weight=20)),
                         {"variable_count": 4, "merit": 0.1,
                          "first_order": {"f_number": 10000.0}})
    assert "tracing_dead" in _codes(report)


def test_efly_drowned_by_1199_opdx_is_critical():
    """本案回归：1199 个 OPDX 让权重 1.0 的 EFLY 占比 ~0.03%。"""
    rows = [_op(1, "EFLY", target=200, weight=1.0, cells={"Param1": 26, "Param2": 32})]
    for i in range(2, 1201):
        rows.append(_op(i, "OPDX", target=0.0, weight=1.0,
                        cells={"Param1": 1, "Param2": 1}))
    report = check_merit({}, _ops(*rows), {"variable_count": 22, "merit": 7.1})
    assert "target_weight_drowned" in _codes(report)
    assert report["summary"]["target_weight_share"] < 0.01


def test_healthy_merit_is_ready():
    report = check_merit({}, _ops(
        _op(1, "EFFL", target=200, weight=20, cells={"Param1": 1}, value=200.0),
        _op(2, "MTFT", target=0.35, weight=4, value=0.42, cells={"Param2": 0, "Param3": 1,
                                                               "Param4": 35}),
        _op(3, "MTFS", target=0.35, weight=4, value=0.40, cells={"Param2": 0, "Param3": 1,
                                                               "Param4": 35}),
    ), {"variable_count": 22, "merit": 0.2, "first_order": {"f_number": 4.0}})
    assert report["ready"], report["findings"]


def test_signed_thickness_positive_is_warning():
    report = check_merit({}, _ops(_op(1, "MXCT", target=3.0, weight=1,
                                      cells={"Param1": 33})),
                         {"variable_count": 4, "merit": 0.1})
    assert "signed_thickness_positive" not in _codes(report)
    assert "signed_thickness_positive" in {f["code"] for f in report["findings"]}


def test_ghost_mtf_operand_is_critical():
    """ZMX01 实测教训：MTFT/MTFS 采样不足会返回 value=0（假 0），
    让 merit 变 9e9、优化器 FailedToStart。check_merit 必须把这种项判 critical。"""
    report = check_merit({}, _ops(_op(1, "MTFT", target=0.42, weight=8,
                                      value=0.0, cells={"Param1": 1, "Param2": 0})),
                         {"variable_count": 10, "merit": 9e9})
    assert "ghost_operand" in _codes(report)


def test_ghost_rsce_dead_field_is_critical():
    """RSCE value=0 意味着该视场没光线（不是点列完美），也必须拦。"""
    report = check_merit({}, _ops(_op(1, "RSCE", target=0.0, weight=1, value=0.0)),
                         {"variable_count": 10, "merit": 9e9})
    assert "ghost_operand" in _codes(report)


def test_nonzero_mtf_is_not_ghost():
    report = check_merit({}, _ops(_op(1, "MTFT", target=0.42, weight=8, value=0.40)),
                         {"variable_count": 10, "merit": 0.1})
    assert "ghost_operand" not in _codes(report)
