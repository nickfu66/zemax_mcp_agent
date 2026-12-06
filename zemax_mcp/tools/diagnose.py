"""诊断工具：只报事实，不给建议。

刻意不返回 "suggested_action" 之类的东西：建议无法被验收口径检验，而调用方
照着建议走正是把设计优化坏的主要机制。诊断的输出是测量事实，下一步由
agent 依据 brief 与门自己决定。
"""
from __future__ import annotations

from ..domain import diagnose as diagnose_domain
from ..envelope import as_bool, as_float, ok
from ._backend import backend_for
from .registry import schema, tool


@tool(
    "diagnose",
    "只读：对当前设计做一次成像体检，返回**测量事实**——追迹是否活着、每视场点列、"
    "目标/拉伸频率的 MTF 最低值、MTF 曲线是否随频率单调、merit 是否失效、结构门致命项。"
    "不返回任何建议；下一步怎么改由你依据 brief 与门决定。"
    "频率口径必须显式给出（目标频率必填）。"
    "dead_fields 非空或 tracing_ok=false 时，任何 merit 都不可信，先修结构。",
    schema({
        "freq_target": {"type": "number", "minimum": 0.1,
                        "description": "目标频率（lp/mm），验收口径"},
        "freq_stretch": {"type": "number", "minimum": 0.1,
                         "description": "拉伸频率（lp/mm）；省略则只读目标频率"},
        "band_low": {"type": "number", "minimum": 0.1,
                     "description": "单调性检查频段下限；省略取 0.5×目标频率"},
        "band_high": {"type": "number", "minimum": 0.1,
                      "description": "单调性检查频段上限；省略取 max(目标, 拉伸)"},
        "check_curve": {"type": "boolean", "default": True},
        "task": {"type": "string",
                 "description": "账本任务名；给了就附带动作类耗尽状态"},
    }, required=["freq_target"]),
    tags=("diagnose", "readonly"),
)
def diagnose(params: dict) -> dict:
    freq_target = as_float(params, "freq_target")
    freq_stretch = as_float(params, "freq_stretch", optional=True)
    low = as_float(params, "band_low", optional=True)
    high = as_float(params, "band_high", optional=True)
    band = (low, high) if low is not None and high is not None else None
    diag = diagnose_domain.diagnose(
        backend_for(params),
        freq_target=freq_target,
        freq_stretch=freq_stretch,
        band=band,
        check_curve=as_bool(params, "check_curve", default=True))
    result = {"diagnosis": diag.as_dict()}
    task = params.get("task")
    if task:
        result["move_classes"] = _move_classes(str(task))
    return ok("diagnose", result)


def _move_classes(task: str) -> dict:
    """从账本读各动作类的连续无改善计数；无账本时返回空。"""
    from ..domain import ledger as ledger_domain
    from .ledger import _read
    try:
        nodes = _read(task)
    except Exception:
        nodes = []
    classes = {cls: ledger_domain.move_class_streak(nodes, cls)
               for cls in ("continuous", "search", "structure")}
    return {"streak": classes,
            "exhausted": [cls for cls, count in classes.items()
                          if cls in ("continuous", "search")
                          and ledger_domain.exhausted(nodes, cls)],
            "untried": [cls for cls in ("continuous", "search", "structure")
                        if cls not in ledger_domain.tried_classes(nodes)]}
