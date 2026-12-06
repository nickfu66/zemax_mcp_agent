# ADR 0003：MCP / CLI / Python API 三入口共用 dispatch

- 状态：已采纳
- 日期：2026-12-03

## 背景

- MCP 客户端需要 stdio server 和 `tools/list` / `tools/call`；
- 本地调试/CI 需要 CLI；
- 脚本/Notebook/自动化需要 Python API。

如果三套入口各自实现参数解析和调用逻辑，容易出现"CLI 能跑、MCP 参数不认"的漂移。

## 决策

- `tools/registry.py` 维护唯一 `TOOLS: dict[str, Tool]`；
- 所有入口只调用 `dispatch(name, params) -> envelope`；
- MCP `tools/list` 直接由 `listing()` 生成，`inputSchema` 就是工具注册时的 schema；
- CLI `call` 只做 JSON 解析，不做业务；
- Python API 直接 `from zemax_mcp import dispatch`。

## 后果

- 正面：合同单一来源；新增工具自动出现在三个入口；测试一次覆盖。
- 负面：CLI 是无状态的（每次进程重新连接），连续操作要用 Python API/MCP；文档需明确。
- 约束：工具 handler 不得依赖入口特有状态（如 argparse namespace）。

## 备选方案

1. MCP server 单独维护工具表 —— 否决，必然漂移。
2. CLI 直接调用 backend —— 否决，绕过统一信封/错误处理。
