"""后端注册入口。

导入本包即注册 ``zos``。新增引擎时在这里 import 其模块（模块底部调用
``REGISTRY.register``），无需改工具层。
"""
from .base import REGISTRY, Backend, Capabilities

from . import zos  # noqa: F401,E402  (导入即注册 zos)

__all__ = ["REGISTRY", "Backend", "Capabilities"]
