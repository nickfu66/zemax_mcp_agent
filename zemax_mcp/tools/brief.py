"""任务书（brief）工具：起草、校验、状态、修订、可行性。

brief 是口径的唯一真相：测量与验收都对照它。结构改动必须在对话里提案、
用户同意后由 ``revise_brief`` 追加进 ``authority.structure``——不提供"预先授权"的口子。

brief 存 ``cases/<task>/brief.json``；内存里也保留一份当前任务的活动 brief，
方便连续调用。同一进程内单任务（与 OpticStudio 单座位一致）。
"""
from __future__ import annotations

import json
from pathlib import Path

from ..domain import brief as brief_domain
from ..domain import feasibility as feasibility_domain
from ..envelope import ToolError, as_str, ok
from ._backend import backend_for
from .registry import schema, tool

_ACTIVE: dict[str, dict] = {}


def _brief_path(task: str) -> Path:
    from ..config import PROJECT_ROOT
    return PROJECT_ROOT / "cases" / task / "brief.json"


def _store(brief: dict) -> None:
    _ACTIVE[brief["task"]] = brief
    path = _brief_path(brief["task"])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(brief, ensure_ascii=False, indent=2), encoding="utf-8")


def _current(task: str | None) -> dict:
    if task and task in _ACTIVE:
        return _ACTIVE[task]
    if task:
        path = _brief_path(task)
        if path.is_file():
            brief = json.loads(path.read_text(encoding="utf-8"))
            _ACTIVE[brief["task"]] = brief
            return brief
    if len(_ACTIVE) == 1:
        return next(iter(_ACTIVE.values()))
    raise ToolError("tool_param",
                    "没有活动 brief；先 draft_brief，或用 task 指定已存在的任务",
                    available=sorted(_ACTIVE))


def active_brief(task: str | None = None) -> dict | None:
    """供门使用：取当前 brief，没有就返回 None（不抛）。"""
    try:
        return _current(task)
    except ToolError:
        return None


@tool(
    "draft_brief",
    "从显式参数起草 brief（v1）。targets 每项 {id,kind,metric,op,value,...}："
    "kind=first_order（EFFL/EFLY，EFLY 给 surfaces=[起,止]）/ image_quality"
    "（MTF，给 frequency_lp_mm、field、direction）/ structural（element_count 等）。"
    "authority.continuous 列出允许连续量改动的面。写 cases/<task>/brief.json。",
    schema({
        "task": {"type": "string"},
        "targets": {"type": "array", "items": {"type": "object"}},
        "authority": {"type": "object"},
    }, required=["task", "targets"]),
    tags=("brief", "write"),
)
def draft_brief(params: dict) -> dict:
    task = as_str(params, "task")
    targets = params.get("targets")
    if not isinstance(targets, list) or not targets:
        raise ToolError("tool_param", "targets 必须是非空数组")
    try:
        brief = brief_domain.draft(task, targets, params.get("authority"))
    except brief_domain.BriefError as exc:
        raise ToolError("tool_param", str(exc)) from exc
    _store(brief)
    return ok("draft_brief", {"brief": brief,
                              "findings": brief_domain.validate(brief)})


@tool(
    "check_brief",
    "校验 brief 口径完整性（目标/频率/容差/授权面），返回 findings；不改 brief。",
    schema({"task": {"type": "string"}}),
    tags=("brief", "readonly"),
)
def check_brief(params: dict) -> dict:
    brief = _current(params.get("task"))
    findings = brief_domain.validate(brief)
    critical = [f for f in findings if f["severity"] == "critical"]
    return ok("check_brief", {"task": brief["task"], "version": brief["version"],
                              "ready": not critical, "findings": findings})


@tool(
    "brief_status",
    "当前 brief 的版本、目标、授权范围与可行性结论。",
    schema({"task": {"type": "string"}}),
    tags=("brief", "readonly"),
)
def brief_status(params: dict) -> dict:
    brief = _current(params.get("task"))
    return ok("brief_status", {"brief": brief,
                               "feasible": brief_domain.is_feasible(brief)})


@tool(
    "revise_brief",
    "修订 brief，产生新版本并记录 reason。三种用途："
    "(1) 改 targets/authority（口径变更，会作废可行性结论）；"
    "(2) 批准结构改动：传 structure={kind, surfaces, rationale}，追加进 "
    "authority.structure 并升版本（这是结构动作在对话里获准后的落点）；"
    "(3) 只记录理由。",
    schema({
        "task": {"type": "string"},
        "targets": {"type": "array", "items": {"type": "object"}},
        "authority": {"type": "object"},
        "structure": {"type": "object",
                      "description": "{kind, surfaces, rationale} 批准一条结构改动"},
        "reason": {"type": "string"},
    }, required=["reason"]),
    tags=("brief", "write"),
)
def revise_brief(params: dict) -> dict:
    brief = _current(params.get("task"))
    try:
        if params.get("structure") is not None:
            approval = params["structure"]
            if not isinstance(approval, dict):
                raise ToolError("tool_param", "structure 必须是 {kind, surfaces, rationale} 对象")
            revised = brief_domain.add_structure_approval(
                brief, kind=approval.get("kind"), surfaces=approval.get("surfaces"),
                rationale=approval.get("rationale") or as_str(params, "reason"))
        else:
            revised = brief_domain.revise(
                brief, targets=params.get("targets"),
                authority=params.get("authority"),
                reason=as_str(params, "reason"))
    except brief_domain.BriefError as exc:
        raise ToolError("tool_param", str(exc)) from exc
    _store(revised)
    return ok("revise_brief", {"brief": revised})


@tool(
    "feasibility",
    "对当前 brief 做可行性判定：目标频率的 MTF 衍射上限、一阶量面区间是否合法、"
    "结构上限是否已超。把结论写回 brief.feasibility。不可达时给出要放宽/要改的那一条。",
    schema({"task": {"type": "string"}}),
    tags=("brief", "readonly"),
)
def feasibility(params: dict) -> dict:
    brief = _current(params.get("task"))
    backend = backend_for(params)
    description = backend.describe()
    first_order = backend.first_order()
    report = feasibility_domain.check(brief, description, first_order)
    updated = brief_domain.set_feasibility(
        brief, checked=True, feasible=report["feasible"], notes=report["notes"])
    _store(updated)
    return ok("feasibility", {**report, "brief_version": updated["version"]})
