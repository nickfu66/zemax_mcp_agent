"""评价函数工具：清空、逐项增删、读表头。

只做机械薄封装，不做"向导"。评价函数怎么搭是设计决策，必须由调用方显式给出每一项；
包装成向导只会把它藏起来——后端的 `wizard` / `prune_merit` 已因此删除
（前者一次性塞进上百个默认操作数并制造假约束，后者是专配它的清理工具）。
需要逐项控制时用 list_operands + remove_operand。
"""
from __future__ import annotations

from ..envelope import as_bool, as_dict, as_float, as_int, as_str, ok
from ._backend import backend_for
from .registry import schema, tool


@tool(
    "clear_merit",
    "清空评价函数（删除全部操作数）。重建 merit 前先调它，避免上一轮的项残留。",
    schema({}),
    tags=("merit", "write"),
)
def clear_merit(params: dict) -> dict:
    return ok("clear_merit", backend_for(params).clear_merit())


@tool(
    "add_operand",
    "追加一个评价函数操作数。operand 是 Zemax 操作数名（MTFT / MTFS / RSCE / OPDX / EFFL / "
    "MNCT / MXCT 等），枚举名以 list_enum_members('MeritOperandType') 为准，不要从文档抄。"
    "cells 用列名或别名写 Param1..Param8（先用 operand_schema 查该操作数的列含义）。"
    "三条实测硬规则："
    "(1) MTFT/MTFS 的 target 填你想要的 MTF 值（如 0.35），不是 0——填 0 会把 MTF 压向 0；"
    "(2) MTFT/MTFS 的 Param2 填 0 表示多色，与 FFT MTF 验收口径一致；"
    "(3) 必须加 EFFL 并把 target 设成当前 EFL（weight 20~30），否则优化器会把焦距漂走"
    "（实测 28mm 漂到 37mm），整机规格静默失效。"
    "厚度边界用 MNCT/MXCT，它们是有符号的：-Z 系统中 target 要填负值。",
    schema({"operand": {"type": "string"},
            "target": {"type": "number", "default": 0.0},
            "weight": {"type": "number", "default": 1.0},
            "cells": {"type": "object", "description": "列名或别名 -> 值，例如 {\"Param3\": 2, \"频率\": 35}"}},
           required=["operand"]),
    tags=("merit", "write"),
)
def add_operand(params: dict) -> dict:
    return ok("add_operand", backend_for(params).add_operand(
        as_str(params, "operand"),
        target=as_float(params, "target", default=0.0),
        weight=as_float(params, "weight", default=1.0),
        cells=as_dict(params, "cells")))


@tool(
    "remove_operand",
    "按 list_operands 报告的 index 删除一个操作数（序号从 1 开始，与 list_operands 同一套）。",
    schema({"index": {"type": "integer", "minimum": 1}}, required=["index"]),
    tags=("merit", "write"),
)
def remove_operand(params: dict) -> dict:
    return ok("remove_operand", backend_for(params).remove_operand(
        as_int(params, "index", minimum=1)))


@tool(
    "list_operands",
    "列出当前评价函数：每项的 index / type / target / weight / value / contribution。"
    "with_cells=true 时附带 Param1..Param8 的实际值。改 merit 前后都看它。",
    schema({"with_cells": {"type": "boolean", "default": False}}),
    tags=("merit", "readonly"),
)
def list_operands(params: dict) -> dict:
    return ok("list_operands", backend_for(params).list_operands(
        with_cells=as_bool(params, "with_cells", default=False)))


@tool(
    "operand_schema",
    "查某个操作数的 Param1..Param8 列含义（返回真实表头，不猜），并附上该操作数的"
    "已知失效条件、推荐权重与坑（来自 knowledge/operands.json）。"
    "写 cells 之前先调它：列含义随操作数类型变化，猜错会静默写到错误的列。",
    schema({"operand": {"type": "string"}}, required=["operand"]),
    tags=("merit", "readonly"),
)
def operand_schema(params: dict) -> dict:
    name = as_str(params, "operand")
    result = backend_for(params).operand_schema(name)
    from ..knowledge import operand as knowledge_operand
    known = knowledge_operand(name)
    if known:
        result["knowledge"] = {key: known[key] for key in
                               ("summary", "recommended", "failure_conditions", "pitfalls")
                               if key in known}
    return ok("operand_schema", result)
