"""统一返回信封：所有工具永不向 MCP 抛异常。

设计目标
--------
1. **永不 raise**：工具边界把任何异常编码成 ``ok: false`` + ``error_family``。
2. **可机读**：成功时 ``result`` 是 JSON-safe 的 dict；失败时带 ``hint`` 与 ``details``。
3. **AI 友好**：错误家族稳定（agent 可按 family 分支处理），不靠猜字符串。
"""
from __future__ import annotations

import functools
import math
from typing import Any, Callable

ERROR_FAMILIES = {
    "tool_param": "参数缺失、类型错误或取值越界；修正参数后重试。",
    "not_loaded": "尚未打开任何镜头；先调用 load_design。",
    "file_not_found": "路径不存在或不是 .zmx 文件。",
    "backend_unavailable": "ZOS-API / pythonnet / OpticStudio 不可用；检查安装与授权。",
    "license": "OpticStudio 授权对 API 无效（IsValidLicenseForAPI=False）。",
    "engine_error": "OpticStudio 内部调用失败；读 details 并参考 docs/zos_api_notes.md。",
    "api_mismatch": "本机 ZOS-API 枚举/方法名与预期不同；用 list_enum_members 查真实值。",
    "write_mismatch": "写入后回读不一致；设计未被正确修改。",
    "preflight_failed": "优化前检查未通过；先修 issues，不要强行 optimize。",
    "gate": "质量门拒绝：动作越出授权或违反硬约束；按 details 修正，不要绕过。",
    "optimization": "优化器启动/执行失败或超时。",
    "analysis": "分析计算失败或没有可读结果。",
    "timeout": "操作超过给定时间预算。",
    "unsupported": "当前后端不支持该能力（用 capabilities 查能力矩阵）。",
    "internal": "未分类内部错误；附 traceback 末尾。",
}


class ToolError(Exception):
    """带稳定错误家族的工具异常。"""

    def __init__(self, family: str, message: str, **details: Any):
        super().__init__(message)
        self.family = family if family in ERROR_FAMILIES else "internal"
        self.message = message
        self.details = details


def _clean(value: Any) -> Any:
    """递归转成 JSON-safe：NaN/Inf -> None，非基本类型 -> str。"""
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {str(k): _clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_clean(v) for v in value]
    if isinstance(value, (set, frozenset)):
        return sorted(_clean(v) for v in value)
    return str(value)


def ok(tool: str, result: Any = None, **meta: Any) -> dict:
    env = {"ok": True, "tool": tool, "result": _clean(result)}
    for k, v in meta.items():
        env[k] = _clean(v)
    return env


def fail(tool: str, family: str, message: str, **details: Any) -> dict:
    family = family if family in ERROR_FAMILIES else "internal"
    env = {
        "ok": False,
        "tool": tool,
        "error_family": family,
        "error": message,
        "hint": ERROR_FAMILIES[family],
    }
    if details:
        env["details"] = _clean(details)
    return env


def require(params: dict, *names: str) -> None:
    missing = [n for n in names if n not in params or params.get(n) is None]
    if missing:
        raise ToolError("tool_param", f"missing required parameter(s): {missing}",
                        missing=missing)


def as_str(params: dict, name: str, *, default: str | None = None,
           allow_empty: bool = False) -> str:
    if params.get(name) is None:
        if default is not None:
            return default
        require(params, name)
    value = params[name]
    if not isinstance(value, str):
        raise ToolError("tool_param", f"{name} must be a string", param=name)
    if not allow_empty and not value.strip():
        raise ToolError("tool_param", f"{name} must not be empty", param=name)
    return value


def as_int(params: dict, name: str, *, default: int | None = None,
           minimum: int | None = None, maximum: int | None = None) -> int:
    if params.get(name) is None:
        if default is not None:
            return default
        require(params, name)
    value = params[name]
    if isinstance(value, bool) or not isinstance(value, int):
        raise ToolError("tool_param", f"{name} must be an integer", param=name)
    if minimum is not None and value < minimum:
        raise ToolError("tool_param", f"{name} must be >= {minimum}", param=name, got=value)
    if maximum is not None and value > maximum:
        raise ToolError("tool_param", f"{name} must be <= {maximum}", param=name, got=value)
    return value


def as_float(params: dict, name: str, *, default: float | None = None,
             minimum: float | None = None, maximum: float | None = None,
             optional: bool = False) -> float | None:
    if params.get(name) is None:
        if default is not None:
            return float(default)
        if optional:
            return None
        require(params, name)
    value = params[name]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ToolError("tool_param", f"{name} must be a number", param=name)
    value = float(value)
    if not math.isfinite(value):
        raise ToolError("tool_param", f"{name} must be finite", param=name)
    if minimum is not None and value < minimum:
        raise ToolError("tool_param", f"{name} must be >= {minimum}", param=name, got=value)
    if maximum is not None and value > maximum:
        raise ToolError("tool_param", f"{name} must be <= {maximum}", param=name, got=value)
    return value


def as_bool(params: dict, name: str, *, default: bool = False) -> bool:
    if params.get(name) is None:
        return default
    value = params[name]
    if type(value) is not bool:
        raise ToolError("tool_param", f"{name} must be a boolean", param=name)
    return value


def as_dict(params: dict, name: str, *, default: dict | None = None) -> dict:
    if params.get(name) is None:
        return dict(default or {})
    value = params[name]
    if not isinstance(value, dict):
        raise ToolError("tool_param", f"{name} must be an object", param=name)
    return value
