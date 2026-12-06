"""分层硬规则：领域层/工具层不得直接碰 ZOSAPI；脚本不得绕过工具层。

这两条是"工具真正发挥作用"的机械保证：
- 只有 backends/zos.py 允许 import clr / ZOSAPI；
- skills/recipes 与 cases/**/work 里不得出现 be.system / backend.system
  （绕过工具层的脚本，agent 通过 MCP 调不到）。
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


def test_recipes_do_not_use_raw_system():
    """公开脚本（skills/recipes）不得绕过工具层。

    cases/**/work 是私有且 gitignored 的历史工作，本测试不扫描它——那条规则是
    对新工作的约定（见 CONTRIBUTING.md），由评审把关，不能因私有遗留脚本让 CI 挂。
    """
    offenders = []
    for path in _py_files("skills/recipes"):
        text = open(path, encoding="utf-8").read()
        if RAW_SYSTEM.search(text):
            offenders.append(os.path.relpath(path, ROOT))
    assert not offenders, (
        f"skills/recipes 脚本不得直接操作 be.system（应补进后端并暴露成工具）：{offenders}")
