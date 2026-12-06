"""知识层测试：operands.json 可读、关键条目存在、失效条件有 remedy。

知识是数据不是散文；散文会漂移（D11），数据由这里锁住结构。
"""
from __future__ import annotations

from zemax_mcp.knowledge import operand, operands


def test_operands_load():
    table = operands()
    assert "MTFT" in table and "EFFL" in table and "MNCT" in table


def test_every_failure_condition_has_remedy():
    for name, entry in operands().items():
        if name.startswith("_"):
            continue
        for condition in entry.get("failure_conditions", []):
            assert condition.get("when"), f"{name} 失效条件缺 when"
            assert condition.get("symptom"), f"{name} 失效条件缺 symptom"
            assert condition.get("remedy"), f"{name} 失效条件缺 remedy"


def test_lookup_is_case_insensitive():
    assert operand("mtft") is not None
    assert operand("MTFT")["recommended"]["weight"] >= 1


def test_mtft_documents_zero_target_trap():
    entry = operand("MTFT")
    traps = [c for c in entry["failure_conditions"] if "target" in c["when"]]
    assert traps, "MTFT 必须记录 target=0 的坑"
