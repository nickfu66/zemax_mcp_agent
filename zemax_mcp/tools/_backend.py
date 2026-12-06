"""工具层共享：后端解析与路径处理。"""
from __future__ import annotations

from pathlib import Path

from ..backends import REGISTRY
from ..config import PROJECT_ROOT
from ..envelope import ToolError


def backend_for(params: dict):
    """按参数取后端实例（默认 zos）。"""
    name = params.get("backend")
    try:
        return REGISTRY.instance(name)
    except KeyError as exc:
        raise ToolError("tool_param", str(exc),
                        available=REGISTRY.names()) from exc


def resolve_path(path: str) -> str:
    """相对路径按仓库根解析；绝对路径原样返回。"""
    target = Path(str(path)).expanduser()
    if target.is_absolute():
        return str(target)
    return str((PROJECT_ROOT / target).resolve())
