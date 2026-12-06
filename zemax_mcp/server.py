"""MCP stdio 服务器。

优先走官方 mcp SDK；SDK 缺失或版本不兼容时退化为换行分隔的 JSON-RPC。
所有工具调用串行执行（OpticStudio 单座位，禁止并发）。
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from concurrent.futures import ThreadPoolExecutor

from . import __version__
from .envelope import fail
from .tools import TOOLS, dispatch, listing

SERVER_NAME = "zemax-mcp-agent"
EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="zemax-mcp")

# 回路契约：客户端连接时自动下发，不依赖 agent 记得去读 markdown。
# 完整版见仓库根 开工指令.md。
INSTRUCTIONS = (
    "这是一个 Zemax OpticStudio 镜头设计工具包。按回路推进，不要先动镜头：\n"
    "1) 写判据：draft_brief 定义 targets 与 authority.continuous，check_brief 校验；"
    "optimize 没有已过可行性的 brief 会被 G1 拒绝。\n"
    "2) 可行性：feasibility 算衍射上限与结构可达；不可达就别优化。\n"
    "3) 读结构+体检：load_design / describe_lens / first_order / diagnose；"
    "F#=10000（玻璃目录缺失）、某视场 rms=0（丢光）、merit>=1e8、厚度符号反，先修结构。\n"
    "4) 定变量：set_variables（面区间×字段），只认 brief 的授权面（G3）。\n"
    "5) 搭 merit：逐项 add_operand（或 apply_merit_recipe），然后 check_merit；"
    "有 critical 时 optimize 会被 G2 拒绝。MTFT/MTFS 的 target 填期望值(如0.35)不是0，Param2=0 多色。\n"
    "6) 优化：optimize / hammer（受 G1/G2 约束）。\n"
    "7) 验收：evaluate_round 自己测量、按 brief 判定、写账本；probe 永不写 best（G5），"
    "不看 merit（G6），丢光拒绝（G7），结构 diff 越界拒绝（G9）。变差用 rollback。\n"
    "8) 结构改动（加/删片、换玻璃、改面型、截断子组）必须先在对话里提案，用户同意后 "
    "revise_brief(structure=...) 批准再执行，工具本身不会预先放行。\n"
    "不确定参数时用 describe_tool 读真实 schema；枚举名用 list_enum_members 查本机值。"
)


def call_serial(name: str, arguments: dict | None = None) -> dict:
    return EXECUTOR.submit(dispatch, name, arguments).result()


def _tool_listing() -> list[dict]:
    return listing()


# ---------------------------------------------------------------------------
# 路径 A：官方 mcp SDK
# ---------------------------------------------------------------------------
def _run_mcp_sdk() -> None:
    import anyio  # noqa: F401
    try:
        from mcp.server import Server
    except ImportError:
        from mcp.server.lowlevel import Server
    from mcp import types
    from mcp.server.stdio import stdio_server

    server = Server(SERVER_NAME, version=__version__, instructions=INSTRUCTIONS)

    @server.list_tools()
    async def list_tools():
        return [types.Tool(name=t["name"], description=t["description"],
                           inputSchema=t["inputSchema"]) for t in _tool_listing()]

    @server.call_tool()
    async def call_tool(name: str, arguments: dict | None = None):
        try:
            loop = asyncio.get_running_loop()
            env = await loop.run_in_executor(EXECUTOR, dispatch, name, arguments or {})
        except BaseException as exc:  # noqa: BLE001
            if isinstance(exc, (KeyboardInterrupt, SystemExit)):
                raise
            env = fail(name, "internal", f"{type(exc).__name__}: {exc}")
        return [types.TextContent(type="text",
                                  text=json.dumps(env, ensure_ascii=False, default=str))]

    async def _serve():
        async with stdio_server() as (read_stream, write_stream):
            await server.run(read_stream, write_stream,
                             server.create_initialization_options())

    anyio.run(_serve)


# ---------------------------------------------------------------------------
# 路径 B：纯 JSON-RPC fallback
# ---------------------------------------------------------------------------
def _send(obj: dict) -> None:
    sys.stdout.write(json.dumps(obj, ensure_ascii=False, default=str) + "\n")
    sys.stdout.flush()


def _rpc_result(req_id, result) -> None:
    _send({"jsonrpc": "2.0", "id": req_id, "result": result})


def _rpc_error(req_id, code: int, message: str, data=None) -> None:
    err = {"code": code, "message": message}
    if data is not None:
        err["data"] = data
    _send({"jsonrpc": "2.0", "id": req_id, "error": err})


def _handle_request(req: dict) -> bool:
    req_id = req.get("id")
    method = req.get("method")
    params = req.get("params") or {}
    if not isinstance(params, dict):
        _rpc_error(req_id, -32602, "params must be an object")
        return True

    if method == "initialize":
        _rpc_result(req_id, {
            "protocolVersion": params.get("protocolVersion", "2025-06-18"),
            "capabilities": {"tools": {}},
            "serverInfo": {"name": SERVER_NAME, "version": __version__},
            "instructions": INSTRUCTIONS,
        })
    elif method in ("notifications/initialized", "initialized"):
        pass
    elif method == "ping":
        _rpc_result(req_id, {})
    elif method == "tools/list":
        _rpc_result(req_id, {"tools": _tool_listing()})
    elif method == "tools/call":
        name = params.get("name")
        arguments = params.get("arguments") or {}
        if not isinstance(name, str) or not isinstance(arguments, dict):
            _rpc_error(req_id, -32602,
                       "tools/call requires name(string) and arguments(object)")
        else:
            env = call_serial(name, arguments)
            _rpc_result(req_id, {
                "content": [{"type": "text",
                             "text": json.dumps(env, ensure_ascii=False, default=str)}],
                "isError": not bool(env.get("ok")),
            })
    elif method in ("shutdown", "exit"):
        _rpc_result(req_id, None)
        return False
    else:
        _rpc_error(req_id, -32601, f"method not found: {method}",
                   {"available": ["initialize", "ping", "tools/list", "tools/call",
                                  "shutdown"]})
    return True


def _run_jsonrpc() -> None:
    for raw in sys.stdin:
        line = raw.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
            if not isinstance(req, dict) or req.get("jsonrpc") != "2.0":
                _rpc_error(None, -32600, "invalid JSON-RPC request")
                continue
        except json.JSONDecodeError as exc:
            _rpc_error(None, -32700, f"parse error: {exc}")
            continue
        try:
            if not _handle_request(req):
                break
        except BaseException as exc:  # noqa: BLE001
            if isinstance(exc, (KeyboardInterrupt, SystemExit)):
                raise
            _rpc_error(req.get("id"), -32603, f"internal error: {exc}")


# ---------------------------------------------------------------------------
# selftest：不依赖 mcp SDK，不连接 ZOS
# ---------------------------------------------------------------------------
def run_selftest() -> int:
    errors: list[str] = []
    print(f"{SERVER_NAME} selftest  v{__version__}  tools={len(TOOLS)}")
    print("-" * 92)
    for name, item in TOOLS.items():
        schema = item.parameters
        props = schema.get("properties") if isinstance(schema, dict) else None
        required = schema.get("required", []) if isinstance(schema, dict) else []
        if schema.get("type") != "object" or not isinstance(props, dict):
            errors.append(f"{name}: parameters must be an object schema")
        if not isinstance(item.description, str) or len(item.description) < 20:
            errors.append(f"{name}: description too short")
        if not callable(item.handler):
            errors.append(f"{name}: handler not callable")
        for key in required:
            if key not in props:
                errors.append(f"{name}: required {key!r} missing from properties")
        for key, meta in props.items():
            if not isinstance(meta, dict) or "type" not in meta:
                errors.append(f"{name}: property {key!r} has no type")
        print(f"  {name:<22} required={required!s:<20} tags={','.join(item.tags)}")
    print("-" * 92)

    smoke = [
        ("list_backends", {}),
        ("describe_tool", {"tool": "diagnose"}),
        ("diffraction_limit", {"f_number": 4.0, "frequency": 50}),
    ]
    for name, args in smoke:
        env = call_serial(name, args)
        print(f"  smoke {name:<22} ok={env.get('ok')} family={env.get('error_family') or '-'}")
        if not env.get("ok"):
            errors.append(f"smoke {name} failed: {env.get('error')}")

    print("-" * 92)
    if errors:
        print(f"SELFTEST FAILED ({len(errors)} issues):")
        for err in errors:
            print("  -", err)
        return 1
    print("SELFTEST OK — 工具合同与离线冒烟通过")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m zemax_mcp",
        description="AI agent tools for Zemax OpticStudio via ZOS-API")
    parser.add_argument("--selftest", action="store_true",
                        help="只校验工具合同与离线冒烟，不连接 ZOS")
    parser.add_argument("--fallback", "--jsonrpc", dest="fallback", action="store_true",
                        help="强制使用纯 JSON-RPC stdio")
    args = parser.parse_args(argv)

    if args.selftest:
        return run_selftest()

    if not args.fallback:
        try:
            _run_mcp_sdk()
            return 0
        except ImportError as exc:
            print(f"[zemax-mcp] mcp SDK 不可用({exc})，切换到 JSON-RPC stdio",
                  file=sys.stderr, flush=True)
        except Exception as exc:  # noqa: BLE001
            print(f"[zemax-mcp] MCP server 启动失败: {exc}", file=sys.stderr, flush=True)
            return 1

    _run_jsonrpc()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
