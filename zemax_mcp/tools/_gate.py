"""质量门集中实现（spec §5）。门逻辑只写在这里，不散落进各工具。

每个 ``require_*`` 失败时抛 ``ToolError(family="gate")``，details 里带稳定 code
与 fix，让 agent 能按 code 分支修复，而不是读散文猜。
"""
from __future__ import annotations

from ..envelope import ToolError


def _raise(gate: str, payload: dict) -> None:
    details = dict(payload)
    message = details.pop("message", "")
    raise ToolError("gate", f"{gate} 拒绝：{message}", gate=gate, **details)


def require_authority(authority: dict | None, surfaces: list[int],
                      fields: list[str], *, gate: str = "G3") -> None:
    """G3：连续量只能碰授权面与授权字段。"""
    from ..domain.variables import authorize

    payload = authorize(surfaces, fields, authority)
    if payload is not None:
        _raise(gate, payload)


def require_merit_ready(report: dict, *, gate: str = "G2") -> None:
    """G2：check_merit 有 critical 时拒绝 optimize。

    G10（追迹死亡 F#≥1e4 / merit≥1e8）是 check_merit 里的 critical 项，
    因此一并由本门拦下。
    """
    if report.get("ready"):
        return
    critical = [f for f in report.get("findings", []) if f.get("severity") == "critical"]
    _raise(gate, {"message": "评价函数体检未通过，拒绝优化",
                  "critical": critical,
                  "fix": "按每条的 fix 修复后重新 check_merit。"})


def require_feasible(brief: dict | None, *, gate: str = "G1") -> None:
    """G1：brief 必须存在且已过 feasibility，否则拒绝 optimize。

    brief 是验收依据；没有它就无法判断"优化有没有意义"。
    """
    from ..domain import brief as brief_domain

    if brief is None:
        _raise(gate, {"message": "没有 brief：先 draft_brief 并跑 feasibility",
                      "fix": "draft_brief → feasibility → 再 optimize。"})
    if not brief_domain.is_feasible(brief):
        feasibility = brief.get("feasibility") or {}
        _raise(gate, {"message": "brief 未通过可行性判定，拒绝优化",
                      "feasibility": feasibility,
                      "fix": "跑 feasibility；不可达时按 notes 放宽目标或改结构。"})
