"""起点扫描：在指定面/字段上做一维或二维网格 probe，找可行起点。

吸收 ``skills/recipes/focus_scan.py`` 的能力（对焦扫描）并推广到二维
（本案 R×t 扫描是唯一破局手段）。这是 probe 档：**永不写 best**，扫完把参数恢复原值。

扫描只改被扫字段（radius/thickness/conic），每次改完测一次 MTF，取最差视场读数。
"""
from __future__ import annotations

from ..envelope import ToolError, as_float, as_int, ok
from ._backend import backend_for
from .registry import schema, tool


def _axis(raw: dict, name: str) -> dict:
    if not isinstance(raw, dict):
        raise ToolError("tool_param", f"{name} 必须是 {{surface, field, start, stop, step}}")
    surface = raw.get("surface")
    field = str(raw.get("field") or "thickness")
    if isinstance(surface, bool) or not isinstance(surface, int) or surface < 0:
        raise ToolError("tool_param", f"{name}.surface 必须是非负整数")
    if field not in ("radius", "thickness", "conic"):
        raise ToolError("tool_param", f"{name}.field 只能是 radius/thickness/conic")
    start = as_float(raw, "start")
    stop = as_float(raw, "stop")
    step = as_float(raw, "step", minimum=1e-9)
    if abs(stop - start) / step > 200:
        raise ToolError("tool_param", f"{name} 步数过多（>200），缩小范围或放大 step")
    return {"surface": surface, "field": field, "start": start, "stop": stop, "step": step}


def _values(axis: dict) -> list[float]:
    out, value, step = [], axis["start"], axis["step"]
    direction = 1.0 if axis["stop"] >= axis["start"] else -1.0
    while (direction > 0 and value <= axis["stop"] + 1e-12) or \
          (direction < 0 and value >= axis["stop"] - 1e-12):
        out.append(round(value, 9))
        value += direction * step
    return out


@tool(
    "scan_start",
    "起点扫描（probe，永不写 best）：在一维或二维网格上改指定面的 radius/thickness/conic，"
    "每点测 MTF，返回每点最差视场读数与最佳点。axis1 必填，axis2 可选（二维）。"
    "扫完自动把被扫字段恢复原值。用于强敏感系统找可行起点。",
    schema({
        "frequency": {"type": "number", "minimum": 0.1, "default": 50},
        "axis1": {"type": "object"},
        "axis2": {"type": "object"},
        "restore": {"type": "boolean", "default": True},
    }, required=["axis1"]),
    tags=("move:search", "write"),
)
def scan_start(params: dict) -> dict:
    axis1 = _axis(params.get("axis1"), "axis1")
    axis2 = _axis(params.get("axis2"), "axis2") if params.get("axis2") else None
    freq = as_float(params, "frequency", default=50.0)
    backend = backend_for(params)

    original: dict[tuple[int, str], float] = {}
    described = {int(s.get("index", -1)): s for s in backend.describe().get("surfaces") or []}
    for axis in (axis1, axis2):
        if axis is None:
            continue
        key = (axis["surface"], axis["field"])
        value = described.get(axis["surface"], {}).get(axis["field"])
        if value is None:
            raise ToolError("tool_param",
                            f"面 {axis['surface']} 的 {axis['field']} 不可读（平面半径=inf？）")
        original[key] = float(value)

    def measure() -> float | None:
        payload = backend.mtf(freq)
        values = [v for row in payload.get("per_field") or []
                  for v in (row.get("tangential"), row.get("sagittal")) if v is not None]
        return min(values) if values else None

    points: list[dict] = []
    best: dict | None = None
    try:
        for v1 in _values(axis1):
            backend.set_surface(axis1["surface"], **{axis1["field"]: v1})
            for v2 in (_values(axis2) if axis2 else [None]):
                if axis2 is not None:
                    backend.set_surface(axis2["surface"], **{axis2["field"]: v2})
                score = measure()
                point = {"axis1": v1, "axis2": v2, "min_mtf": score}
                points.append(point)
                if score is not None and (best is None or score > best["min_mtf"]):
                    best = point
    finally:
        if params.get("restore", True):
            for (surface, field), value in original.items():
                try:
                    backend.set_surface(surface, **{field: value})
                except Exception:
                    pass

    return ok("scan_start", {"frequency": freq, "points": points,
                             "best": best, "tier": "probe",
                             "restored": bool(params.get("restore", True))})
