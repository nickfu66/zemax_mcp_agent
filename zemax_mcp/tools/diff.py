"""结构验证工具：diff_prescription（证明只改了授权面）。

解析 .zmx 的语义字段按面身份比对，区分"格式重写"与"真实处方变更"。
G9 的机械证据：evaluate_round 的 diff 参数应当来自这里。
"""
from __future__ import annotations

from ..domain import diff as diff_domain
from ..envelope import as_float, ok
from ._backend import resolve_path
from .registry import schema, tool


def _parse_allowed(items) -> set[int]:
    allowed: set[int] = set()
    for item in items or []:
        if isinstance(item, int) and not isinstance(item, bool):
            allowed.add(item)
        elif isinstance(item, str):
            for part in item.split(","):
                part = part.strip()
                if not part:
                    continue
                if ".." in part:
                    lo, _, hi = part.partition("..")
                    allowed.update(range(int(lo), int(hi) + 1))
                elif "-" in part:
                    lo, _, hi = part.partition("-")
                    allowed.update(range(int(lo), int(hi) + 1))
                else:
                    allowed.add(int(part))
    return allowed


@tool(
    "diff_prescription",
    "比对两个 .zmx 的处方：解析语义字段（TYPE/CURV/DISZ/GLAS/DIAM/CONI/PARM/COMM/光阑），"
    "按面身份比，数值带相对容差。allowed 是允许变化的面（支持 [26, '28..32']）。"
    "返回 passed / authorized_only / changed / violations；有越界改动即 violations 非空。",
    schema({
        "before": {"type": "string"},
        "after": {"type": "string"},
        "allowed": {"type": "array", "items": {}},
        "tol": {"type": "number", "default": 1e-6},
    }, required=["before", "after"]),
    tags=("verify", "readonly"),
)
def diff_prescription(params: dict) -> dict:
    before = resolve_path(params["before"])
    after = resolve_path(params["after"])
    allowed = _parse_allowed(params.get("allowed"))
    tol = as_float(params, "tol", default=1e-6)
    report = diff_domain.diff(before, after, allowed, tol=tol)
    report["before"] = before
    report["after"] = after
    return ok("diff_prescription", report)
