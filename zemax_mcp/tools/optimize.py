"""优化工具。"""
from __future__ import annotations

from ..domain import merit as merit_domain
from ..envelope import as_int, as_str, ok
from ._backend import backend_for
from ._gate import require_feasible, require_merit_ready
from .brief import active_brief
from .registry import schema, tool


def _check(backend) -> dict:
    """跑一次完整体检，供 G2 门使用（与 check_merit 工具同一套逻辑）。"""
    return merit_domain.run_check(backend)


@tool(
    "optimize",
    "受控局部优化。两道前置门：G1（brief 必须存在且已过 feasibility）、"
    "G2（check_merit 无 critical，含 ghost_operand：value=0 的操作数会让 merit 变 9e9、"
    "优化器 FailedToStart）。任一未过直接拒绝、不碰设计，明细在 error.details。"
    "algorithm: DampedLeastSquares / OrthogonalDescent；cycles: Fixed_1_Cycle / Fixed_5_Cycles / Fixed_10_Cycles / Fixed_50_Cycles / Automatic / Infinite。"
    "返回 merit_before/after 与 verdict；verdict 只表示 merit 趋势，不是像质结论。"
    "⚠ 长优化（大 timeout_s / Infinite）会把 OpticStudio 的 IPC 连接跑死（管道已结束），"
    "之后同进程所有调用失效。长时间优化用短周期（Fixed_50 + timeout<=130s）+ save_after 存盘、"
    "多次调用、跨进程续跑（load_design 后重跑同一 merit 配方）。不要指望一个大 timeout 跑完。",
    schema({
        "algorithm": {"type": "string", "default": "DampedLeastSquares"},
        "cycles": {"type": "string", "default": "Fixed_10_Cycles"},
        "timeout_s": {"type": "integer", "minimum": 5, "maximum": 3600, "default": 180},
        "save_after": {"type": "string",
                       "description": "优化后另存到该路径（短周期跨进程续跑用）。省略则不存。"},
        "task": {"type": "string", "description": "brief 所属任务；省略则用当前活动 brief"},
    }),
    tags=("optimize", "write"),
)
def optimize(params: dict) -> dict:
    backend = backend_for(params)
    require_feasible(active_brief(params.get("task")))
    report = _check(backend)
    require_merit_ready(report)
    result = backend.optimize(
        algorithm=as_str(params, "algorithm", default="DampedLeastSquares"),
        cycles=as_str(params, "cycles", default="Fixed_10_Cycles"),
        timeout_s=as_int(params, "timeout_s", default=180, minimum=5, maximum=3600))
    save_after = params.get("save_after")
    if save_after:
        from ._backend import resolve_path
        result["saved"] = backend.save(resolve_path(as_str(params, "save_after")))
    return ok("optimize", result, check_merit=report)


@tool(
    "hammer",
    "Hammer / 全局-局部混合优化（OpticStudio OpenHammerOptimization）。较慢，适合局部"
    "最优卡住时跳坑。同样受 G1/G2 门约束。会自行保存 *_HAMMER.ZMX 副本。",
    schema({"timeout_s": {"type": "integer", "minimum": 30, "maximum": 3600, "default": 300},
            "task": {"type": "string"}}),
    tags=("optimize", "write"),
)
def hammer(params: dict) -> dict:
    backend = backend_for(params)
    require_feasible(active_brief(params.get("task")))
    report = _check(backend)
    require_merit_ready(report)
    return ok("hammer", backend.hammer(
        timeout_s=as_int(params, "timeout_s", default=300, minimum=30, maximum=3600)),
        check_merit=report)


@tool(
    "quick_focus",
    "快速对焦（QuickFocus）：只调整像面位置/后焦，使当前评价函数最小。"
    "返回对焦前后的 BFL。",
    schema({}),
    tags=("optimize", "write"),
)
def quick_focus(params: dict) -> dict:
    return ok("quick_focus", backend_for(params).quick_focus())
