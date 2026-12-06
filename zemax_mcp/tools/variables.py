"""连续量变量工具：批量设变量（G3）与内存快照/回滚。

set_variables 取代旧的 set_all_variables：旧工具是"全开"，与授权面根本冲突；
新工具要求显式给面区间 × 字段，并逐项校验授权（G3）。
capture_state / restore_state 供 probe 档快速回滚，不落盘。
"""
from __future__ import annotations

from ..domain import state as state_domain
from ..domain.variables import expand_ranges, normalize_fields
from ..envelope import ToolError, as_dict, as_str, ok
from ._backend import backend_for
from ._gate import require_authority
from .brief import active_brief
from .registry import schema, tool

# probe 档回滚用的内存快照（单进程单引擎，与后端同生命周期）。
_SNAPSHOTS: dict[str, dict[int, dict]] = {}


def snapshots() -> dict[str, dict[int, dict]]:
    """供账本工具访问的内存快照存储。"""
    return _SNAPSHOTS


@tool(
    "set_variables",
    "批量设置连续量变量：面（支持 [26, '26..32', 33] 混写）× 字段"
    "（radius/thickness/conic/parm1..parm8）× kind（variable/fixed），一次调用。"
    "G3 门：必须给 authority={surfaces, fields}（或存在活动 brief 时自动取其授权），"
    "越出授权的面或字段直接拒绝。"
    "parm1..8 只对非球面面型有效；平面给 conic 变量仍会被 G4 拒绝。",
    schema({
        "surfaces": {"type": "array", "items": {}},
        "fields": {"type": "array", "items": {"type": "string"}},
        "kind": {"type": "string", "enum": ["variable", "fixed"], "default": "variable"},
        "authority": {"type": "object"},
        "task": {"type": "string"},
    }, required=["surfaces"]),
    tags=("move:continuous", "write"),
)
def set_variables(params: dict) -> dict:
    try:
        surfaces = expand_ranges(params.get("surfaces"))
        fields = normalize_fields(params.get("fields"))
    except ValueError as exc:
        raise ToolError("tool_param", str(exc)) from exc
    authority = as_dict(params, "authority") if params.get("authority") is not None else None
    if authority is None:
        # 没显式给就取活动 brief 的授权（P2 起 brief 是唯一真相）。
        brief = active_brief(params.get("task"))
        if brief is not None:
            continuous = (brief.get("authority") or {}).get("continuous") or []
            authority = {"surfaces": continuous,
                         "fields": ["radius", "thickness", "conic"]}
    require_authority(authority, surfaces, fields)
    kind = as_str(params, "kind", default="variable")

    backend = backend_for(params)
    applied: list[dict] = []
    skipped: list[dict] = []
    for index in surfaces:
        for field in fields:
            try:
                applied.append(backend.set_solve(index, field, kind))
            except ToolError as exc:
                if exc.family == "tool_param":
                    skipped.append({"index": index, "field": field, "reason": exc.message})
                    continue
                raise
    return ok("set_variables", {"kind": kind, "applied": applied,
                                "skipped": skipped,
                                "variable_count": backend.variable_count()})


@tool(
    "capture_state",
    "把指定面的 R/T/K + 非球面 PARM1-8 抓进内存快照（label 标识，默认 default），"
    "供 restore_state 快速回滚。不落盘——probe 档每轮回滚靠它。",
    schema({"surfaces": {"type": "array", "items": {}},
            "label": {"type": "string", "default": "default"}},
           required=["surfaces"]),
    tags=("move:continuous", "write"),
)
def capture_state(params: dict) -> dict:
    try:
        surfaces = expand_ranges(params.get("surfaces"))
    except ValueError as exc:
        raise ToolError("tool_param", str(exc)) from exc
    label = as_str(params, "label", default="default")
    snapshot = state_domain.capture_state(backend_for(params), surfaces)
    _SNAPSHOTS[label] = snapshot
    return ok("capture_state", {"label": label, "surfaces": sorted(snapshot),
                                "captured": snapshot})


@tool(
    "restore_state",
    "把 capture_state 存的内存快照写回设计（R/T/K + PARM1-8），并 UpdateStatus。"
    "返回写失败的项；正常应为空。",
    schema({"label": {"type": "string", "default": "default"}}),
    tags=("move:continuous", "write"),
)
def restore_state(params: dict) -> dict:
    label = as_str(params, "label", default="default")
    snapshot = _SNAPSHOTS.get(label)
    if not snapshot:
        raise ToolError("tool_param", f"没有快照 {label!r}；先 capture_state",
                        available=sorted(_SNAPSHOTS))
    backend = backend_for(params)
    failures = state_domain.restore_state(backend, snapshot)
    try:
        backend.system.UpdateStatus()
    except Exception:
        pass
    return ok("restore_state", {"label": label, "restored": sorted(snapshot),
                                "failures": failures})
