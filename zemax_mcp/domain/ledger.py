"""设计账本：每轮一条记录，JSONL，可回滚、可跨进程恢复。

账本是"我做过什么、结果如何"的唯一记录。它让三件事成为可能：
1. 回滚到任意节点（不需要重新推导）；
2. 判定"同一动作类是否连续无改善"（动作类耗尽 → 必须换结构）；
3. 跨进程 resume（配合 .zmx 快照）。

纯函数：读写由调用方给路径或行列表；这里只做追加/查找/判定。
"""
from __future__ import annotations

import json

# 连续多少轮同类无改善算"耗尽"
EXHAUSTION_STREAK = 3


def parse(lines: list[str]) -> list[dict]:
    nodes: list[dict] = []
    for raw in lines:
        text = raw.strip()
        if not text:
            continue
        try:
            node = json.loads(text)
        except json.JSONDecodeError:
            continue
        if isinstance(node, dict) and "node" in node:
            nodes.append(node)
    return nodes


def append_line(node: dict) -> str:
    return json.dumps(node, ensure_ascii=False)


def next_node(nodes: list[dict]) -> int:
    return (max((int(n.get("node", 0)) for n in nodes), default=0)) + 1


def best_node(nodes: list[dict]) -> dict | None:
    """已接受且记录在案的 best。probe 档永远不能成为 best（G5）。"""
    accepted = [n for n in nodes if n.get("accepted") and n.get("tier") != "probe"]
    if not accepted:
        return None
    return accepted[-1]


def find(nodes: list[dict], node_id: int) -> dict | None:
    for node in nodes:
        if int(node.get("node", -1)) == int(node_id):
            return node
    return None


def children(nodes: list[dict], node_id: int) -> list[dict]:
    return [n for n in nodes if int(n.get("parent", -1)) == int(node_id)]


def move_class_streak(nodes: list[dict], move_class: str) -> int:
    """从最近一条记录往回数，同一动作类连续无改善的轮数。"""
    streak = 0
    for node in reversed(nodes):
        move = node.get("move") or {}
        if move.get("class") != move_class:
            break
        if node.get("accepted"):
            break
        streak += 1
    return streak


def exhausted(nodes: list[dict], move_class: str,
              threshold: int = EXHAUSTION_STREAK) -> bool:
    return move_class_streak(nodes, move_class) >= threshold


def tried_classes(nodes: list[dict]) -> list[str]:
    seen: list[str] = []
    for node in nodes:
        cls = (node.get("move") or {}).get("class")
        if cls and cls not in seen:
            seen.append(cls)
    return seen
