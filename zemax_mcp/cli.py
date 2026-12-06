"""命令行入口：与 MCP 共用 dispatch，便于脚本/调试/CI。"""
from __future__ import annotations

import argparse
import json
import sys

from . import __version__
from .tools import TOOLS, dispatch, listing


def _print(obj) -> None:
    print(json.dumps(obj, ensure_ascii=False, indent=2, default=str))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="zemax-mcp",
                                     description="Zemax MCP agent CLI")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("list", help="列出全部工具")
    p_desc = sub.add_parser("describe", help="查看单个工具的合同")
    p_desc.add_argument("tool")

    p_call = sub.add_parser("call", help="调用工具")
    p_call.add_argument("tool")
    p_call.add_argument("--args", default="{}", help="JSON 参数对象")
    p_call.add_argument("--args-file", help="从文件读取 JSON 参数（优先于 --args）")

    args = parser.parse_args(argv)

    if args.command == "list":
        _print(listing())
        return 0
    if args.command == "describe":
        item = TOOLS.get(args.tool)
        if item is None:
            _print({"ok": False, "error": f"未知工具 {args.tool!r}",
                    "candidates": sorted(TOOLS)})
            return 2
        _print({"name": item.name, "description": item.description,
                "parameters": item.parameters, "tags": list(item.tags)})
        return 0
    if args.command == "call":
        if args.args_file:
            try:
                payload = json.loads(open(args.args_file, encoding="utf-8").read())
            except Exception as exc:  # noqa: BLE001
                _print({"ok": False, "error": f"读取参数失败: {exc}"})
                return 2
        else:
            try:
                payload = json.loads(args.args)
            except json.JSONDecodeError as exc:
                _print({"ok": False, "error": f"--args 不是合法 JSON: {exc}"})
                return 2
        if not isinstance(payload, dict):
            _print({"ok": False, "error": "--args 必须是 JSON 对象"})
            return 2
        env = dispatch(args.tool, payload)
        _print(env)
        return 0 if env.get("ok") else 1
    return 2


if __name__ == "__main__":
    sys.exit(main())
