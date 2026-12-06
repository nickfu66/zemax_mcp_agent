"""回路工具：独立验收（evaluate_round）、账本（ledger）、回滚（rollback）、恢复（resume）。

evaluate_round 自己测量（mtf/first_order/spot/describe），agent 无法伪造结果：
- G5：probe 档永不写 best
- G6：只按独立测量与 brief 判定，不看 merit
- G7：任一视场 RMS=0 直接拒绝
- G9：结构 diff 越界直接拒绝

账本存 cases/<task>/ledger.jsonl，每节点一行；配合 .zmx 快照可跨进程 resume。
"""
from __future__ import annotations

import json
from pathlib import Path

from ..domain import acceptance, brief as brief_domain, ledger as ledger_domain
from ..domain import loop as loop_domain
from ..envelope import ToolError, as_bool, as_dict, as_int, as_str, ok
from ._backend import backend_for
from .brief import _current as current_brief
from .registry import schema, tool
from .variables import snapshots


def _paths(task: str) -> tuple[Path, Path]:
    from ..config import PROJECT_ROOT
    base = PROJECT_ROOT / "cases" / task
    return base / "ledger.jsonl", base / "candidates"


def _read(task: str) -> list[dict]:
    path, _ = _paths(task)
    if not path.is_file():
        return []
    return ledger_domain.parse(path.read_text(encoding="utf-8").splitlines())


def _append(task: str, node: dict) -> None:
    path, _ = _paths(task)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(ledger_domain.append_line(node) + "\n")


def _frequencies(brief: dict) -> list[float]:
    freqs = []
    for target in brief.get("targets") or []:
        if target.get("kind") == "image_quality":
            freq = target.get("frequency_lp_mm")
            if isinstance(freq, (int, float)) and freq not in freqs:
                freqs.append(float(freq))
    return freqs


def _measure(backend, brief: dict) -> dict:
    measured: dict = {"description": backend.describe(),
                      "first_order": backend.first_order()}
    by_freq = {}
    for freq in _frequencies(brief):
        try:
            by_freq[freq] = backend.mtf(freq)
        except Exception:
            by_freq[freq] = {}
    measured["mtf_by_freq"] = by_freq
    try:
        measured["spot"] = backend.spot()
    except Exception:
        measured["spot"] = {}
    # EFLY/EFLX 目标需要子组焦距；不测就永远 unknown（acceptance 读 group_first_order）。
    group: dict[str, float] = {}
    for target in brief.get("targets") or []:
        if target.get("kind") != "first_order":
            continue
        pair = target.get("surfaces")
        if not (isinstance(pair, (list, tuple)) and len(pair) == 2):
            continue
        reader = getattr(backend, "group_first_order", None)
        if reader is None:
            continue
        key = str(list(pair))
        try:
            value = reader(int(pair[0]), int(pair[1]))
        except Exception:
            value = None
        if value is not None:
            group[key] = value
    measured["group_first_order"] = group
    return measured


@tool(
    "evaluate_round",
    "独立验收一轮：自己测量（describe/first_order/mtf/spot），按 brief 判定，"
    "写账本并决定是否成为 best。tier=probe 永不写 best（G5）；只看独立测量不看 merit（G6）；"
    "任一视场丢光直接拒绝（G7）；结构 diff 越界直接拒绝（G9）。"
    "返回 accepted / verdict / is_best / 动作类是否耗尽。",
    schema({
        "task": {"type": "string"},
        "tier": {"type": "string", "enum": ["probe", "accept"], "default": "accept"},
        "move_class": {"type": "string", "enum": ["continuous", "search", "structure"]},
        "tool_name": {"type": "string"},
        "move_args": {"type": "object"},
        "diff": {"type": "object"},
        "checkpoint": {"type": "boolean", "default": True},
    }, required=["task", "move_class"]),
    tags=("accept", "write"),
)
def evaluate_round(params: dict) -> dict:
    task = as_str(params, "task")
    brief = current_brief(task)
    backend = backend_for(params)
    move = {"class": as_str(params, "move_class"),
            "tool": params.get("tool_name"),
            "args": as_dict(params, "move_args")}
    nodes = _read(task)
    measured = _measure(backend, brief)
    result = loop_domain.evaluate_round(
        brief, measured, tier=as_str(params, "tier", default="accept"),
        move=move, nodes=nodes,
        diff=as_dict(params, "diff") if params.get("diff") is not None else None)

    node = result["node"]
    if result["is_best"] and as_bool(params, "checkpoint", default=True):
        _, cand = _paths(task)
        cand.mkdir(parents=True, exist_ok=True)
        zmx = cand / f"node-{node['node']:04d}.zmx"
        try:
            backend.save(str(zmx))
            node["zmx"] = str(zmx)
        except Exception as exc:  # noqa: BLE001
            node["zmx_error"] = str(exc)[:200]
    _append(task, node)
    return ok("evaluate_round", result)

@tool(
    "ledger",
    "查看账本：全部节点或某一节点的详情；给出当前 best 与各动作类的连续无改善计数。",
    schema({"task": {"type": "string"}, "node": {"type": "integer", "minimum": 1}}),
    tags=("ledger", "readonly"),
)
def ledger(params: dict) -> dict:
    task = as_str(params, "task")
    nodes = _read(task)
    if params.get("node") is not None:
        node = ledger_domain.find(nodes, as_int(params, "node", minimum=1))
        if node is None:
            raise ToolError("tool_param", f"账本里没有节点 {params.get('node')}")
        return ok("ledger", {"node": node})
    best = ledger_domain.best_node(nodes)
    classes = {cls: ledger_domain.move_class_streak(nodes, cls)
               for cls in ("continuous", "search", "structure")}
    return ok("ledger", {"count": len(nodes),
                         "best": best.get("node") if best else None,
                         "move_class_streak": classes,
                         "nodes": nodes})


@tool(
    "rollback",
    "回滚到账本某节点：从该节点记录的 .zmx 重新加载设计。返回该节点的测量摘要。",
    schema({"task": {"type": "string"}, "node": {"type": "integer", "minimum": 1}},
           required=["task", "node"]),
    tags=("ledger", "write"),
)
def rollback(params: dict) -> dict:
    task = as_str(params, "task")
    node = ledger_domain.find(_read(task), as_int(params, "node", minimum=1))
    if node is None:
        raise ToolError("tool_param", f"账本里没有节点 {params.get('node')}")
    zmx = node.get("zmx")
    if not zmx:
        raise ToolError("tool_param", f"节点 {node['node']} 没有 .zmx 快照，无法回滚",
                        available=[n["node"] for n in _read(task) if n.get("zmx")])
    backend = backend_for(params)
    backend.load(zmx)
    return ok("rollback", {"node": node["node"], "loaded": zmx,
                           "measured": node.get("measured"),
                           "verdict": node.get("verdict")})


@tool(
    "resume",
    "跨进程恢复现场：读账本 best 的 .zmx，重载设计，并报告该节点的 brief 版本与测量。"
    "（solve 标志与 merit 配方随 .zmx 落盘；PARM 快照在内存，跨进程不保留。）",
    schema({"task": {"type": "string"}}, required=["task"]),
    tags=("ledger", "write"),
)
def resume(params: dict) -> dict:
    task = as_str(params, "task")
    nodes = _read(task)
    best = ledger_domain.best_node(nodes)
    if best is None:
        raise ToolError("tool_param", f"任务 {task} 还没有已接受的 best 节点")
    zmx = best.get("zmx")
    if not zmx or not Path(zmx).is_file():
        raise ToolError("tool_param", f"best 节点 {best['node']} 缺少 .zmx 快照")
    backend = backend_for(params)
    backend.load(zmx)
    return ok("resume", {"node": best["node"], "loaded": zmx,
                         "brief_version": best.get("brief_version"),
                         "measured": best.get("measured"),
                         "in_memory_snapshots": sorted(snapshots())})
