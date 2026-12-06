"""工具注册表与安全 dispatch。"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

from ..envelope import ToolError, fail


@dataclass
class Tool:
    name: str
    description: str
    parameters: dict
    handler: Callable[[dict], dict]
    tags: tuple[str, ...] = field(default_factory=tuple)


TOOLS: dict[str, Tool] = {}


def tool(name: str, description: str, parameters: dict, tags: tuple[str, ...] = ()):
    def decorator(fn: Callable[[dict], dict]):
        TOOLS[name] = Tool(name=name, description=description,
                           parameters=parameters, handler=fn, tags=tags)
        return fn
    return decorator


def schema(properties: dict | None = None, required: list[str] | None = None,
           *, backend: bool = True) -> dict:
    props = dict(properties or {})
    if backend:
        props.setdefault("backend", {
            "type": "string",
            "description": "可选后端名；默认 zos。用 list_backends 查看可用值。",
        })
    return {"type": "object", "properties": props,
            "required": required or [], "additionalProperties": False}


def listing() -> list[dict]:
    return [{"name": t.name, "description": t.description, "inputSchema": t.parameters}
            for t in TOOLS.values()]


def dispatch(name: str, arguments: dict | None = None) -> dict:
    try:
        item = TOOLS.get(name)
        if item is None:
            raise ToolError("tool_param", f"未知工具 {name!r}", candidates=sorted(TOOLS))
        params = arguments if isinstance(arguments, dict) else {}
        return item.handler(params)
    except ToolError as exc:
        return fail(name, exc.family, exc.message, **exc.details)
    except (KeyboardInterrupt, SystemExit):
        raise
    except Exception as exc:  # noqa: BLE001
        import traceback
        return fail(name, "internal", f"{type(exc).__name__}: {exc}",
                    traceback=traceback.format_exc(limit=5))
