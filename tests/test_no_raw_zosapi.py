"""分层硬规则：领域层/工具层/开发脚本不得直接碰 ZOSAPI。

这是"工具真正发挥作用"的机械保证：
- 只有 backends/zos.py 允许 import clr / ZOSAPI；
- `scripts/` 里的开发脚本也不得绕过工具层直接操作 be.system。
（`cases/**/work/` 是私有历史工作，由评审按 CONTRIBUTING 的约定把关，不在 CI 扫描。）
"""
from __future__ import annotations

import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

RAW_IMPORT = re.compile(r"^\s*(?:import\s+clr\b|from\s+ZOSAPI\b|import\s+ZOSAPI\b)", re.M)
RAW_SYSTEM = re.compile(r"\b(?:be|backend)\.system\b")


def _py_files(*relative):
    for base in relative:
        root = os.path.join(ROOT, base)
        for dirpath, _dirs, files in os.walk(root):
            if "__pycache__" in dirpath:
                continue
            for name in files:
                if name.endswith(".py"):
                    yield os.path.join(dirpath, name)


def test_domain_and_tools_do_not_import_zosapi():
    offenders = []
    for path in list(_py_files("zemax_mcp/domain", "zemax_mcp/tools")):
        text = open(path, encoding="utf-8").read()
        if RAW_IMPORT.search(text):
            offenders.append(os.path.relpath(path, ROOT))
    assert not offenders, f"领域层/工具层不得直接 import ZOSAPI：{offenders}"


def test_scripts_do_not_bypass_tool_layer():
    """公开发布脚本（scripts/）不得 import ZOSAPI 或直接操作 be.system。"""
    offenders = []
    for path in _py_files("scripts"):
        text = open(path, encoding="utf-8").read()
        if RAW_IMPORT.search(text) or RAW_SYSTEM.search(text):
            offenders.append(os.path.relpath(path, ROOT))
    assert not offenders, (
        f"scripts/ 不得绕过工具层（应补进后端并暴露成工具）：{offenders}")
