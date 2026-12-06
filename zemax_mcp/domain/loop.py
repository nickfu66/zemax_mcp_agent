"""两档回路的判定逻辑（纯函数）。

probe 档：小预算试探，**永不写 best**（G5）。
accept 档：完整测量 + 验收 + 结构 diff，通过才成为 best。

判定只依据独立测量与 brief（G6/G7/G8），不依据 merit。
"""
from __future__ import annotations

from . import acceptance as acceptance_domain
from . import ledger as ledger_domain


def tier_of(node: dict) -> str:
    return str(node.get("tier") or "accept")


def evaluate_round(brief: dict, measured: dict, *, tier: str,
                   move: dict, nodes: list[dict],
                   diff: dict | None = None) -> dict:
    """产出一个待写入账本的节点 + 判定。

    measured = {"first_order","mtf","spot","description","group_first_order"}
    move = {"class": "continuous"|"structure"|"search", "tool": ..., "args": {...}}
    """
    tier = "probe" if str(tier).lower() == "probe" else "accept"
    findings: list[dict] = []

    def block(code, message, fix):
        findings.append({"code": code, "severity": "critical",
                         "message": message, "fix": fix})

    # G7：丢光 —— 任一视场 rms==0
    spot = measured.get("spot") or {}
    per_field = spot.get("per_field") or []
    dead = [i + 1 for i, row in enumerate(per_field)
            if not (row.get("rms_um") or 0) > 0]
    if dead:
        block("dead_fields", f"视场 {dead} 没有光线到达像面（RMS=0）",
              "修口径/光阑/面型；修好前任何测量都不可信。")

    # G9：结构 diff 越界
    if diff is not None and not diff.get("authorized_only", True):
        block("unauthorized_structure_change",
              f"结构改动越出授权面：{diff.get('changed')}",
              "结构改动必须先在对话里提案并由 revise_brief 批准。")

    verdict = acceptance_domain.evaluate(brief, measured)
    accepted = verdict["accepted"] and not findings

    # G5：probe 档永不成为 best
    is_best = accepted and tier != "probe"

    # 动作类耗尽（D7）
    move_class = str((move or {}).get("class") or "")
    nodes_with_new = nodes + [{"move": move, "accepted": accepted}]
    streak = ledger_domain.move_class_streak(nodes_with_new, move_class)
    exhausted = (move_class in ("continuous", "search")
                 and ledger_domain.exhausted(nodes_with_new, move_class))
    tried = ledger_domain.tried_classes(nodes)
    untried = [c for c in ("continuous", "search", "structure") if c not in tried]

    node = {
        "node": ledger_domain.next_node(nodes),
        "parent": int((nodes[-1] or {}).get("node", 0)) if nodes else 0,
        "tier": tier,
        "move": move,
        "brief_version": brief.get("version"),
        "measured": _flat_measured(verdict),
        "verdict": "accepted" if accepted else "rejected",
        "accepted": accepted,
        "best": is_best,
        "diff": diff,
    }
    return {
        "node": node,
        "verdict": verdict,
        "findings": findings,
        "accepted": accepted,
        "is_best": is_best,
        "move_class": move_class,
        "move_class_streak": streak,
        "move_class_exhausted": exhausted,
        "untried_classes": untried,
    }


def _flat_measured(verdict: dict) -> dict:
    flat = {}
    for row in verdict.get("results", []):
        if row.get("measured") is not None:
            flat[row["id"]] = row["measured"]
    return flat
