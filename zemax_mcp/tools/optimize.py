"""优化工具。"""
from __future__ import annotations

from ..envelope import ToolError, as_int, as_str, ok
from ._backend import backend_for
from .registry import schema, tool


@tool(
    "optimize",
    "受控局部优化。内部先做 preflight（变量数/评价函数/merit 可算/负权重），未就绪直接拒绝"
    "（不碰设计），issues 在 error.details 里。algorithm: "
    "DampedLeastSquares / OrthogonalDescent；cycles: Fixed_1_Cycle / Fixed_5_Cycles / Fixed_10_Cycles / Fixed_50_Cycles / Automatic / Infinite。"
    "返回 merit_before/after 与 verdict；verdict 只表示 merit 趋势，不是像质结论。",
    schema({
        "algorithm": {"type": "string", "default": "DampedLeastSquares"},
        "cycles": {"type": "string", "default": "Fixed_10_Cycles"},
        "timeout_s": {"type": "integer", "minimum": 5, "maximum": 3600, "default": 180},
    }),
    tags=("optimize", "write"),
)
def optimize(params: dict) -> dict:
    backend = backend_for(params)
    pf = backend.preflight()
    if not pf.get("ready"):
        raise ToolError("preflight_failed", "preflight 未通过，拒绝优化",
                        issues=pf.get("issues"))
    return ok("optimize", backend.optimize(
        algorithm=as_str(params, "algorithm", default="DampedLeastSquares"),
        cycles=as_str(params, "cycles", default="Fixed_10_Cycles"),
        timeout_s=as_int(params, "timeout_s", default=180, minimum=5, maximum=3600)),
        preflight=pf)


@tool(
    "hammer",
    "Hammer / 全局-局部混合优化（OpticStudio OpenHammerOptimization）。较慢，适合局部"
    "最优卡住时跳坑。会自行保存 *_HAMMER.ZMX 副本。",
    schema({"timeout_s": {"type": "integer", "minimum": 30, "maximum": 3600, "default": 300}}),
    tags=("optimize", "write"),
)
def hammer(params: dict) -> dict:
    backend = backend_for(params)
    pf = backend.preflight()
    if not pf.get("ready"):
        raise ToolError("preflight_failed", "preflight 未通过，拒绝 Hammer",
                        issues=pf.get("issues"))
    return ok("hammer", backend.hammer(
        timeout_s=as_int(params, "timeout_s", default=300, minimum=30, maximum=3600)))


@tool(
    "quick_focus",
    "快速对焦（QuickFocus）：只调整像面位置/后焦，使当前评价函数最小。"
    "返回对焦前后的 BFL。",
    schema({}),
    tags=("optimize", "write"),
)
def quick_focus(params: dict) -> dict:
    return ok("quick_focus", backend_for(params).quick_focus())
