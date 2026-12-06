"""zemax-mcp-agent — 中性的 AI + OpticStudio 镜头设计工具包。

三入口共用同一个 ``dispatch``：
    from zemax_mcp import dispatch
    dispatch("diagnose", {"freq_target": 35, "freq_stretch": 40})
"""
from __future__ import annotations

__version__ = "0.1.0"

from .tools import TOOLS, dispatch, listing  # noqa: E402

__all__ = ["__version__", "TOOLS", "dispatch", "listing"]
