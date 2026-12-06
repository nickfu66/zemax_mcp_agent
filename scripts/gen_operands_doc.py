#!/usr/bin/env python3
"""从 knowledge/operands.json 生成操作数参考文档。

为什么需要它
------------
同一事实散落在散文里就会漂移（spec D11：MTFT target 到底填 0 还是期望值，
曾经有四个版本）。这里让"操作数语义/失效条件/推荐值"只有一个来源——
``zemax_mcp/knowledge/operands.json``——文档由它生成，测试保证二者一致。

用法
----
    python scripts/gen_operands_doc.py           # 重新生成 docs/operands_reference.md
    python scripts/gen_operands_doc.py --check   # 只校验是否同步（CI 用），不同步退出码 1

纯标准库，不连引擎。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "zemax_mcp" / "knowledge" / "operands.json"
OUTPUT = ROOT / "docs" / "operands_reference.md"

HEADER = (
    "<!-- 自动生成，请勿手改。\n"
    "     来源：zemax_mcp/knowledge/operands.json\n"
    "     重新生成：python scripts/gen_operands_doc.py -->\n"
    "\n"
    "# 操作数参考（自动生成）\n"
    "\n"
    "本文件由 `knowledge/operands.json` 生成，是操作数结构化事实的唯一来源。\n"
    "`check_merit` 与 `operand_schema` 读的是同一份数据；两者不会漂移。\n"
    "手写的方法论与实测故事见 `merit-operands-guide.md`。\n"
)


def _table(data: dict) -> dict:
    return {str(k).upper(): v for k, v in data.items() if not str(k).startswith("_")}


def render(data: dict) -> str:
    table = _table(data)
    lines: list[str] = [HEADER]
    for name in sorted(table):
        entry = table[name] or {}
        lines.append(f"## {name}\n")
        summary = entry.get("summary")
        if summary:
            lines.append(f"{summary}\n")
        params = entry.get("params") or {}
        if params:
            lines.append("| 参数 | 含义 |")
            lines.append("|---|---|")
            for key, desc in params.items():
                lines.append(f"| {key} | {desc} |")
            lines.append("")
        recommended = entry.get("recommended") or {}
        if recommended:
            parts = []
            if "weight" in recommended:
                parts.append(f"推荐权重 {recommended['weight']}")
            if recommended.get("target_note"):
                parts.append(str(recommended["target_note"]))
            if parts:
                lines.append("**推荐**：" + "；".join(parts) + "\n")
        conditions = entry.get("failure_conditions") or []
        if conditions:
            lines.append("**失效条件**：\n")
            for condition in conditions:
                lines.append(
                    f"- 当 {condition.get('when')}：{condition.get('symptom')} "
                    f"→ {condition.get('remedy')}")
            lines.append("")
        pitfalls = entry.get("pitfalls") or []
        if pitfalls:
            lines.append("**坑**：\n")
            for pitfall in pitfalls:
                lines.append(f"- {pitfall}")
            lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def generate() -> str:
    return render(json.loads(SOURCE.read_text(encoding="utf-8")))


def main(argv: list[str]) -> int:
    content = generate()
    if "--check" in argv:
        current = OUTPUT.read_text(encoding="utf-8") if OUTPUT.is_file() else ""
        if current != content:
            print(f"{OUTPUT.relative_to(ROOT)} 与 knowledge/operands.json 不同步；"
                  "运行 python scripts/gen_operands_doc.py 重新生成。", file=sys.stderr)
            return 1
        print("operands_reference.md 与知识源同步")
        return 0
    OUTPUT.write_text(content, encoding="utf-8", newline="\n")
    print(f"wrote {OUTPUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
