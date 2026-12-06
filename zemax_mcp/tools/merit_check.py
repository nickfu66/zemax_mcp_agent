"""评价函数体检工具：check_merit。

吸收原 ``preflight``：变量数、空 merit、merit 不可算、负权重都覆盖；再加
权重占比、逐项失效条件（来自 knowledge/operands.json）、操作数数量、追迹死亡哨兵。
只读，不改设计。``optimize`` 会以它的 critical 作为 G2 门。
"""
from __future__ import annotations

from ..domain import merit as merit_domain
from ..envelope import ok
from ._backend import backend_for
from .registry import schema, tool


@tool(
    "check_merit",
    "只读体检评价函数：变量数、merit 是否可算、负权重、目标项权重占比、"
    "每个操作数的已知失效条件（MTFT/MTFS target=0、Param2≠0、MNCT/MXCT 符号、"
    "OPDX 主光线单点）、操作数数量、追迹死亡哨兵（F#≥1e4 / merit≥1e8）。"
    "ready=false 时 optimize 会拒绝（G2）；按每条 finding 的 fix 修复后重跑。",
    schema({}),
    tags=("merit", "readonly"),
)
def check_merit(params: dict) -> dict:
    backend = backend_for(params)
    description = backend.describe()
    operands = backend.list_operands(with_cells=True)
    measured = {
        "variable_count": backend.variable_count(),
        "merit": backend.merit_value(),
        "first_order": backend.first_order(),
    }
    report = merit_domain.check_merit(description, operands, measured)
    return ok("check_merit", report)
