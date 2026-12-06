"""光学引擎协议与注册表。

新增引擎只需实现 :class:`Backend`（或同形方法）并注册一行；
工具层、MCP、CLI、skills 全部自动可用。
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Protocol, runtime_checkable


@dataclass
class Capabilities:
    name: str
    engine: str
    requires_license: bool
    can_read: bool = True
    can_write: bool = True
    can_optimize: bool = True
    can_analyze: bool = True
    can_merit: bool = True
    can_checkpoint: bool = True
    value_basis: str = "MODEL"
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


@runtime_checkable
class Backend(Protocol):
    name: str

    def open(self) -> "Backend": ...
    def close(self) -> None: ...
    def capabilities(self) -> Capabilities: ...
    def load(self, path: str) -> dict: ...
    def save(self, path: str) -> dict: ...
    def describe(self) -> dict: ...
    def first_order(self) -> dict: ...


class BackendRegistry:
    """惰性实例化：只有真正用到的后端才会连接引擎。"""

    def __init__(self) -> None:
        self._factories: dict[str, Any] = {}
        self._instances: dict[str, Any] = {}
        self._default: str | None = None

    def register(self, name: str, factory, *, default: bool = False) -> None:
        self._factories[name] = factory
        if default or self._default is None:
            self._default = name

    def names(self) -> list[str]:
        return list(self._factories)

    def has(self, name: str) -> bool:
        return name in self._factories

    def instance(self, name: str | None = None):
        key = name or self._default
        if key is None:
            raise KeyError("no backend registered")
        if key not in self._factories:
            raise KeyError(f"unknown backend {key!r}; available={self.names()}")
        if key not in self._instances:
            self._instances[key] = self._factories[key]()
        return self._instances[key]

    def set_default(self, name: str):
        if name not in self._factories:
            raise KeyError(f"unknown backend {name!r}; available={self.names()}")
        self._default = name
        return self.instance(name)

    @property
    def default_name(self) -> str | None:
        return self._default

    def reset(self) -> None:
        for inst in self._instances.values():
            try:
                inst.close()
            except Exception:
                pass
        self._instances.clear()


REGISTRY = BackendRegistry()
