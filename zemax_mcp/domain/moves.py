"""结构动作的纯逻辑：授权校验 + 插入补偿。

结构动作（加片/删片/换玻璃/改面型/移光阑）**不在** ``authority.structure`` 里就
必须拒绝，并返回提案 payload（改什么、为什么、预计影响、预期代价）——不写镜头。
这是"每次结构改动都在对话里提案"的落点：不提供预先授权口子。

insert_element 的 t/n 补偿：往空气间隔里插入厚 t、折射率 n 的平板，为保持焦点
需把相邻空气间隔减少 t/n（实测 2.5 mm / 1.589 = 1.573 mm）。
"""
from __future__ import annotations

STRUCTURE_KINDS = {"element_add", "element_remove", "glass_change",
                   "surface_type_change", "stop_move", "isolate_group"}


def approved(brief: dict | None, kind: str, surfaces) -> dict | None:
    """若该结构动作已在 brief.authority.structure 里批准，返回批准记录；否则 None。"""
    if not brief:
        return None
    wanted = set(int(s) for s in surfaces)
    for record in (brief.get("authority") or {}).get("structure") or []:
        if record.get("kind") != kind:
            continue
        if wanted & set(int(s) for s in (record.get("surfaces") or [])):
            return record
    return None


def authorize(brief: dict | None, kind: str, surfaces) -> dict | None:
    """返回 None 表示放行；否则返回拒绝 + 提案 payload。"""
    if kind not in STRUCTURE_KINDS:
        return {"code": "unknown_structure_kind",
                "message": f"未知结构动作 {kind!r}", "supported": sorted(STRUCTURE_KINDS)}
    record = approved(brief, kind, surfaces)
    if record is not None:
        return None
    return {
        "code": "structure_not_approved",
        "message": f"结构动作 {kind} @ {sorted(set(int(s) for s in surfaces))} 未获批准",
        "proposal": {
            "kind": kind,
            "surfaces": sorted(set(int(s) for s in surfaces)),
            "ask": "请在对话里确认这项结构改动；同意后用 revise_brief 追加批准记录再执行。",
        },
        "fix": "结构改动必须先在对话里提案并由用户同意，再 revise_brief 批准；"
               "本工具不写镜头。",
    }


def air_gap_compensation(thickness_mm: float, index: float) -> float:
    """插入厚 t、折射率 n 的平板后，为保持焦点需要减少的空气间隔（t/n）。"""
    if thickness_mm <= 0:
        raise ValueError("插入厚度必须为正")
    if index <= 1.0:
        raise ValueError("折射率必须 > 1")
    return thickness_mm / index
