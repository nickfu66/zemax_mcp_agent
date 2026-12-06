"""编辑工具：改结构、设变量、设孔径/视场/波长。

删掉了 `insert_surface` / `remove_surface` / `scale_lens`：真改结构时都是直接
编辑 .zmx 文本或整块重建（面号平移极易错一位，脚本里显式处理更安全），
这几个工具反而绕了一层。
"""
from __future__ import annotations

from ..envelope import ToolError, as_dict, as_float, as_int, as_str, ok
from ._backend import backend_for
from .registry import schema, tool


@tool(
    "set_surface",
    "改单个面的字段（radius/thickness/material/conic/semi_diameter/comment）。写入后自动回读校验，不一致直接报错而不是静默通过。",
    schema({"index": {"type": "integer", "minimum": 0}, "fields": {"type": "object"}}, required=["index", "fields"]),
    tags=("edit", "write"),
)
def set_surface(params: dict) -> dict:
    index = as_int(params, "index", minimum=0)
    fields = as_dict(params, "fields")
    return ok("set_surface", backend_for(params).set_surface(index, **fields))


@tool(
    "set_solve",
    "设置单面单字段的求解：kind=variable / fixed。field 支持 radius/thickness/conic"
    "（以及非球面的 parm1..parm8）。批量设变量用 set_variables（带 G3 授权门）；"
    "本工具是单点操作，不做授权校验。"
    "平面（R=inf）不要设 conic 变量——会被推到天文数字并让追迹崩掉（G4 硬拒绝）。",
    schema({"index": {"type": "integer", "minimum": 0},
            "field": {"type": "string",
                      "enum": ["radius", "thickness", "conic"]
                              + [f"parm{n}" for n in range(1, 9)]},
            "kind": {"type": "string", "enum": ["variable", "fixed"], "default": "variable"}},
           required=["index", "field"]),
    tags=("edit", "write"),
)
def set_solve(params: dict) -> dict:
    return ok("set_solve", backend_for(params).set_solve(
        as_int(params, "index", minimum=0),
        as_str(params, "field"),
        as_str(params, "kind", default="variable")))


@tool(
    "set_aperture",
    "设系统孔径。type: EntrancePupilDiameter / ImageSpaceFNum / FloatByStopSize / ObjectSpaceNA 等。",
    schema({"type": {"type": "string"}, "value": {"type": "number"}}, required=["type", "value"]),
    tags=("edit", "write"),
)
def set_aperture(params: dict) -> dict:
    return ok("set_aperture", backend_for(params).set_aperture(
        as_str(params, "type"), as_float(params, "value")))


@tool(
    "set_fields",
    "设视场（默认角度制）。fields 是 [{x, y, weight}]，只支持 Y 向视场（x 必须为 0）。"
    "改视场会改变验收口径，改完必须重测基线和 MTF。",
    schema({"fields": {"type": "array", "items": {"type": "object"}}}, required=["fields"]),
    tags=("edit", "write"),
)
def set_fields(params: dict) -> dict:
    fields = params.get("fields")
    if not isinstance(fields, list) or not fields:
        raise ToolError("tool_param", "fields 必须是非空数组")
    for item in fields:
        if not isinstance(item, dict):
            raise ToolError("tool_param", "fields 的每一项必须是 {x, y, weight} 对象", got=item)
        x = as_float(item, "x", default=0.0)
        if abs(x) > 1e-12:
            raise ToolError("tool_param",
                            "后端只写 Y 向视场（x 恒为 0）；需要 X 视场请直接改 .zmx",
                            field=item)
    values = [as_float(item, "y") for item in fields]
    weights = [as_float(item, "weight", default=1.0) for item in fields]
    return ok("set_fields", backend_for(params).set_fields(values, weights=weights))


@tool(
    "set_wavelengths",
    "设波长（微米）。wavelengths 是 [{wavelength_um, weight}]。primary 不会生效："
    "后端没有设置主波长的通道，需要主波长请在 OpticStudio 里指定。",
    schema({"wavelengths": {"type": "array", "items": {"type": "object"}}}, required=["wavelengths"]),
    tags=("edit", "write"),
)
def set_wavelengths(params: dict) -> dict:
    waves = params.get("wavelengths")
    if not isinstance(waves, list) or not waves:
        raise ToolError("tool_param", "wavelengths 必须是非空数组")
    for item in waves:
        if not isinstance(item, dict):
            raise ToolError("tool_param",
                            "wavelengths 的每一项必须是 {wavelength_um, weight} 对象", got=item)
    values = [as_float(item, "wavelength_um") for item in waves]
    weights = [as_float(item, "weight", default=1.0) for item in waves]
    result = backend_for(params).set_wavelengths(values, weights=weights)
    if any("primary" in item for item in waves):
        result["warnings"] = ["primary 未生效：主波长需在 OpticStudio 里指定"]
    return ok("set_wavelengths", result)


@tool(
    "set_stop",
    "设光阑面。光阑位置决定边缘视场能否追迹，改它要重新看 spot。",
    schema({"index": {"type": "integer", "minimum": 1}}, required=["index"]),
    tags=("edit", "write"),
)
def set_stop(params: dict) -> dict:
    return ok("set_stop", backend_for(params).set_stop(as_int(params, "index", minimum=1)))
