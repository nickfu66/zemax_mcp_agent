"""MCP 服务器的回路契约必须随连接下发，不能只靠读 markdown。

spec §6.3：开工指令的执行顺序写进 server instructions，客户端连接时自动下发。
这里锁住"instructions 存在、且真的讲了门与顺序"，防止它被删空或漂移。
"""
from __future__ import annotations

from zemax_mcp.server import INSTRUCTIONS


def test_instructions_are_substantial():
    assert len(INSTRUCTIONS) > 200, "instructions 太短，不足以指导开工"


def test_instructions_mention_key_gates_and_order():
    text = INSTRUCTIONS
    for token in ("draft_brief", "feasibility", "check_merit", "evaluate_round",
                  "G1", "G2", "G3"):
        assert token in text, f"instructions 没提到 {token}"


def test_instructions_warn_structural_changes_need_approval():
    assert "对话里提案" in INSTRUCTIONS or "提案" in INSTRUCTIONS
    assert "revise_brief" in INSTRUCTIONS


def test_jsonrpc_initialize_returns_instructions():
    """纯 JSON-RPC 兜底路径的 initialize 也要带 instructions。"""
    from zemax_mcp.server import _handle_request
    import io
    import contextlib

    captured = {}
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        _handle_request({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                         "params": {}})
    import json
    reply = json.loads(buf.getvalue().strip().splitlines()[-1])
    assert reply["result"].get("instructions") == INSTRUCTIONS
