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


def test_generated_reference_is_in_sync():
    """docs/operands_reference.md 必须与 knowledge/operands.json 同步。

    这是防"同一事实多个版本"的机械保证：改了知识不重新生成文档，测试就挂。
    """
    import importlib.util
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent
    spec = importlib.util.spec_from_file_location(
        "gen_operands_doc", root / "scripts" / "gen_operands_doc.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    expected = module.generate()
    actual = module.OUTPUT.read_text(encoding="utf-8")
    assert actual == expected, (
        "docs/operands_reference.md 与知识源不同步；运行 "
        "python scripts/gen_operands_doc.py 重新生成")

