"""merit 配方：把"怎么搭评价函数"从脚本搬成可复用、可检验的数据 + 纯函数。

吸收 ``skills/recipes/staged_optimize.py`` 里真正生效的方法：
- 几何阶段用 RSCE（RMS 点列），波前阶段用 RWCE（全光瞳，一个操作数覆盖整个光瞳，
  优于主光线单点的 OPDX），收尾用 MTFT/MTFS（target=期望值，Param2=0 多色）。
- 锁 EFFL（不锁则优化器改焦距换 MTF，实测 28→37）。
- maximin 自适应加权：给当前最差视场更高权重。
- MTF 阶段配 RSCE 哨兵，避免"杀掉视场"来降 merit。
- 厚度/圆锥边界用 MNCT/MXCT/COLT/COGT（有符号）。

产出是**操作数计划**（list[dict]），由调用方用 add_operand 逐项写——不在领域层
直接碰后端。这样配方是纯数据，可单测、可审查。
"""
from __future__ import annotations

# 实测的视场基准权重（视场越靠边越重要）
DEFAULT_FIELD_WEIGHTS = [1.0, 1.0, 1.2, 1.6, 2.4, 4.0]
MTF_GOAL = 0.35


def field_weights(n_fields: int) -> list[float]:
    weights = DEFAULT_FIELD_WEIGHTS[:n_fields]
    if n_fields > len(DEFAULT_FIELD_WEIGHTS):
        weights += [DEFAULT_FIELD_WEIGHTS[-1]] * (n_fields - len(DEFAULT_FIELD_WEIGHTS))
    return weights


def maximin_weights(per_field_mtf: list[float | None], *,
                    top_weight: float = 20.0, second_weight: float = 8.0) -> dict[int, float]:
    """给最差的 1~2 个视场更高权重。fi 从 1 开始（与 MTFT 的 Param3 一致）。"""
    alive = sorted((v, i + 1) for i, v in enumerate(per_field_mtf) if v is not None)
    weights: dict[int, float] = {}
    for rank, (_, fi) in enumerate(alive[:2]):
        weights[fi] = top_weight if rank == 0 else second_weight
    return weights


def _operand(op, target, weight, cells):
    return {"operand": op, "target": float(target), "weight": float(weight),
            "cells": dict(cells)}


def build(kind: str, *, fields: list[int], efl_target: float | None = None,
          freqs: list[float] | None = None, weights: dict[int, float] | None = None,
          conic_surfaces: list[int] | None = None, k_lim: float = 10.0,
          thickness_bounds: dict[int, tuple[float, float]] | None = None) -> list[dict]:
    """返回操作数计划。kind ∈ {spot, wave, mtf}。

    fields：视场号（1 起）；efl_target：锁焦距目标；freqs：MTF 频率列表。
    weights：maximin 权重（覆盖基准权重）；conic_surfaces / thickness_bounds：边界约束。
    """
    if kind not in ("spot", "wave", "mtf"):
        raise ValueError(f"未知配方 kind {kind!r}")
    weights = weights or {}
    freqs = freqs or [35.0]
    plan: list[dict] = []

    if efl_target is not None:
        plan.append(_operand("EFFL", efl_target, 300.0, {"Param1": 1}))

    base = field_weights(max(fields) if fields else 1)
    if kind == "wave":
        for wave in (1, 2):
            ww = 1.0 if wave == 1 else 0.4
            for fi in fields:
                plan.append(_operand("RWCE", 0.0,
                                     ww * weights.get(fi, base[fi - 1]),
                                     {"Param1": 4, "Param2": wave,
                                      "Param3": 0.0, "Param4": (fi - 1) / 5.0}))
    elif kind == "spot":
        for wave in (1, 2):
            ww = 1.0 if wave == 1 else 0.4
            for fi in fields:
                plan.append(_operand("RSCE", 0.0,
                                     ww * weights.get(fi, base[fi - 1]),
                                     {"Param1": 3, "Param2": wave,
                                      "Param3": 0.0, "Param4": (fi - 1) / 5.0}))
    else:  # mtf
        for freq in freqs:
            for fi in fields:
                wgt = weights.get(fi, base[fi - 1])
                for op in ("MTFT", "MTFS"):
                    plan.append(_operand(op, MTF_GOAL, wgt,
                                         {"Param1": 1, "Param2": 0,
                                          "Param3": fi, "Param4": float(freq)}))
        # 哨兵：防止优化器"杀掉视场"来降 merit
        for fi in fields:
            plan.append(_operand("RSCE", 0.0, 0.02 * weights.get(fi, base[fi - 1]),
                                 {"Param1": 3, "Param2": 1,
                                  "Param3": 0.0, "Param4": (fi - 1) / 5.0}))

    for si in conic_surfaces or []:
        plan.append(_operand("COLT", k_lim, 200.0, {"Param1": si}))
        plan.append(_operand("COGT", -k_lim, 200.0, {"Param1": si}))
    for si, (lo, hi) in (thickness_bounds or {}).items():
        plan.append(_operand("MNCT", lo, 300.0, {"Param1": si, "Param2": si}))
        plan.append(_operand("MXCT", hi, 300.0, {"Param1": si, "Param2": si}))
    return plan


def summarize(plan: list[dict]) -> dict:
    """配方摘要：每种操作数的数量与总权重，供 check_merit 之外的人眼核查。"""
    counts: dict[str, int] = {}
    total_weight = 0.0
    for item in plan:
        counts[item["operand"]] = counts.get(item["operand"], 0) + 1
        total_weight += item["weight"]
    return {"operands": len(plan), "by_type": counts,
            "total_weight": round(total_weight, 3)}
