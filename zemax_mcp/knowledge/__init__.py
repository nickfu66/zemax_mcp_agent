"""领域知识（数据，不是代码）。

``operands.json`` 记录评价函数操作数的真实语义、坑与失效条件。这些事实
来自本案实测，``check_merit`` 与 ``operand_schema`` 都读它——散文会漂移，
数据不会。

用 JSON 而非 YAML：主链只依赖标准库（见 requirements.txt），YAML 需要
PyYAML，而 CI 不装它。JSON 能表达同样的结构，且零依赖。
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent


@lru_cache(maxsize=1)
def operands() -> dict:
    """返回 {OPERAND: {...}} 的操作数知识表（键统一大写）。"""
    path = DATA_DIR / "operands.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    return {str(key).upper(): value for key, value in data.items()}


def operand(name: str) -> dict | None:
    return operands().get(str(name).strip().upper())
