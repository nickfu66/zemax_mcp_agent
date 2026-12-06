"""merit 配方工具：列配方、应用配方、把当前评价函数存为命名配方。

配方是纯数据（``domain/recipes.py`` 产出的操作数计划）。应用配方后**强制**跑
check_merit 并把结论一并返回——配方本身也可能搭出有问题的 merit，必须让 agent 看到。

内置配方（参数化）：rsce_geometry / rwce_wavefront / mtf_target / efl_locked_maximin。
"""
from __future__ import annotations

import json
from pathlib import Path

from ..domain import merit as merit_domain
from ..domain import recipes as recipes_domain
from ..envelope import ToolError, as_dict, as_float, as_str, ok
from ._backend import backend_for
from .registry import schema, tool

BUILTIN = {
    "rsce_geometry": {"kind": "spot", "desc": "几何像质：RSCE 逐视场逐波长（含 maximin）"},
    "rwce_wavefront": {"kind": "wave", "desc": "波前：RWCE 全光瞳（优于主光线 OPDX）"},
    "mtf_target": {"kind": "mtf", "desc": "MTF 收尾：MTFT/MTFS target=期望值，Param2=0 多色"},
    "efl_locked_maximin": {"kind": "mtf", "desc": "锁 EFFL + maximin 加权 + MTF 收尾"},
}


def _fields(params: dict) -> list[int]:
    raw = params.get("fields")
    if raw is None:
        return [1]
    if not isinstance(raw, list) or not raw:
        raise ToolError("tool_param", "fields 必须是非空视场号数组（1 起）")
    out = []
    for item in raw:
        if isinstance(item, bool) or not isinstance(item, int) or item < 1:
            raise ToolError("tool_param", f"视场号必须是 >=1 的整数：{item!r}")
        out.append(item)
    return out


def _plan(recipe: str, params: dict) -> list[dict]:
    if recipe not in BUILTIN:
        raise ToolError("tool_param", f"未知配方 {recipe!r}", available=sorted(BUILTIN))
    kind = BUILTIN[recipe]["kind"]
    freqs = params.get("freqs")
    if freqs is not None:
        if not isinstance(freqs, list):
            raise ToolError("tool_param", "freqs 必须是频率数组")
        freqs = [as_float({"f": f}, "f", minimum=0.1) for f in freqs]
    weights = params.get("weights")
    if weights is not None:
        if not isinstance(weights, dict):
            raise ToolError("tool_param", "weights 必须是 {视场号: 权重} 对象")
        weights = {int(k): float(v) for k, v in weights.items()}
    bounds = params.get("thickness_bounds")
    if bounds is not None:
        if not isinstance(bounds, dict):
            raise ToolError("tool_param", "thickness_bounds 必须是 {面号: [下, 上]} 对象")
        bounds = {int(k): (float(v[0]), float(v[1])) for k, v in bounds.items()}
    return recipes_domain.build(
        kind, fields=_fields(params),
        efl_target=as_float(params, "efl_target", optional=True),
        freqs=freqs, weights=weights,
        conic_surfaces=params.get("conic_surfaces"),
        k_lim=as_float(params, "k_lim", default=10.0),
        thickness_bounds=bounds)


@tool(
    "list_merit_recipes",
    "列出内置 merit 配方及其参数。配方是参数化的操作数计划，应用前可先看。",
    schema({}, backend=False),
    tags=("merit", "readonly"),
)
def list_merit_recipes(params: dict) -> dict:
    return ok("list_merit_recipes", {"recipes": BUILTIN})


@tool(
    "apply_merit_recipe",
    "应用命名配方：clear_merit 后逐项 add_operand，然后**强制**跑 check_merit 并返回结论。"
    "参数：fields（视场号）、efl_target（锁焦距）、freqs（MTF 频率）、weights（maximin 覆盖）、"
    "conic_surfaces/k_lim、thickness_bounds（{面号:[下,上]}）。",
    schema({
        "recipe": {"type": "string", "enum": list(BUILTIN)},
        "fields": {"type": "array", "items": {"type": "integer"}},
        "efl_target": {"type": "number"},
        "freqs": {"type": "array", "items": {"type": "number"}},
        "weights": {"type": "object"},
        "conic_surfaces": {"type": "array", "items": {"type": "integer"}},
        "k_lim": {"type": "number", "default": 10.0},
        "thickness_bounds": {"type": "object"},
    }, required=["recipe"]),
    tags=("merit", "write"),
)
def apply_merit_recipe(params: dict) -> dict:
    recipe = as_str(params, "recipe")
    backend = backend_for(params)
    # efl_locked_maximin 名副其实：没显式给 weights 时，先测当前 MTF，
    # 自动给最差视场更高权重（maximin），再搭 merit。
    effective = dict(params)
    maximin_applied = False
    if recipe == "efl_locked_maximin" and params.get("weights") is None:
        freq = (params.get("freqs") or [35.0])[0]
        try:
            payload = backend.mtf(float(freq))
            per_field = [min(v for v in (row.get("tangential"), row.get("sagittal"))
                            if v is not None)
                         for row in payload.get("per_field") or []
                         if any(v is not None for v in
                                (row.get("tangential"), row.get("sagittal")))]
            auto = recipes_domain.maximin_weights(per_field)
            if auto:
                effective["weights"] = auto
                maximin_applied = True
        except Exception:
            pass

    plan = _plan(recipe, effective)
    backend.clear_merit()
    written = []
    for item in plan:
        written.append(backend.add_operand(item["operand"], target=item["target"],
                                           weight=item["weight"], cells=item["cells"]))
    report = merit_domain.check_merit(
        backend.describe(), backend.list_operands(with_cells=True),
        {"variable_count": backend.variable_count(),
         "merit": backend.merit_value(),
         "first_order": backend.first_order()})
    return ok("apply_merit_recipe", {"recipe": recipe,
                                     "maximin_applied": maximin_applied,
                                     "summary": recipes_domain.summarize(plan),
                                     "check_merit": report,
                                     "operands": len(written)})


def _recipe_path(task: str) -> Path:
    from ..config import PROJECT_ROOT
    return PROJECT_ROOT / "cases" / task / "recipes"


@tool(
    "save_merit_recipe",
    "把当前评价函数提升为命名配方，写到 cases/<task>/recipes/<name>.json（案例目录，可写）。"
    "读当前 list_operands(with_cells) 落盘，便于复现。",
    schema({"task": {"type": "string"}, "name": {"type": "string"}},
           required=["task", "name"]),
    tags=("merit", "write"),
)
def save_merit_recipe(params: dict) -> dict:
    task = as_str(params, "task")
    name = as_str(params, "name")
    operands = backend_for(params).list_operands(with_cells=True)
    directory = _recipe_path(task)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{name}.json"
    path.write_text(json.dumps(operands, ensure_ascii=False, indent=2), encoding="utf-8")
    return ok("save_merit_recipe", {"path": str(path),
                                    "operands": operands.get("count")})
