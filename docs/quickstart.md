# 快速开始

## 1. 环境检查

```
python --version                 # 3.10+
python -c "import clr; print('pythonnet ok')"
```

- 只有接真机 Zemax 才需要 `pythonnet`（Windows）。
- 不装 `mcp` 也能跑：server 内置 JSON-RPC fallback。
- OpticStudio 安装路径自动探测；也可用环境变量 `ZEMAX_INSTALL_DIR` 指定。

### 一键自检

```
python verify.py                  # 离线检查（不需要 Zemax）
python -m zemax_mcp --selftest    # 工具契约
python -m pytest tests -q         # 单元测试
```

### 真机冒烟（需要 OpticStudio + 许可）

```
python verify.py --live
```

> **Windows 沙箱提示**：pythonnet 需要读取进程模块信息，在受限沙箱里会报
> "Failed to initialize pythonnet / 拒绝访问"。请在**完整权限**的终端里跑。

## 2. 作为 MCP 服务器接入

```
python -m zemax_mcp                 # stdio MCP server
python -m zemax_mcp.cli list        # 列出工具（55 个）
python -m zemax_mcp.cli describe diagnose
python -m zemax_mcp.cli call describe_lens --args '{}'
```

MCP 客户端配置（Claude Desktop / 其他）：

```
{
  "mcpServers": {
    "zemax": {
      "command": "python",
      "args": ["-m", "zemax_mcp"],
      "cwd": "<本仓库路径>"
    }
  }
}
```

## 3. 第一次设计（30 分钟走完）

```
# ① 先算物理上限：目标不可达就别优化
python -m zemax_mcp.cli call diffraction_limit --args '{"f_number":24.96,"frequency":35}'

# ② 读结构 + 一阶量
python -m zemax_mcp.cli call load_design --args '{"path":"镜头.zmx"}'
python -m zemax_mcp.cli call describe_lens
python -m zemax_mcp.cli call first_order

# ③ 体检：确认结果可信（四项哨兵）
python -m zemax_mcp.cli call diagnose --args '{"freq_target":35,"freq_stretch":40}'

# ④ 分级优化：评价函数逐项自己加（阶段顺序见 docs/design-methodology.md）
python -m zemax_mcp.cli call clear_merit
python -m zemax_mcp.cli call add_operand --args '{"operand":"RSCE","target":0,"weight":1}'
python -m zemax_mcp.cli call set_solve --args '{"index":33,"field":"radius","kind":"variable"}'
python -m zemax_mcp.cli call optimize --args '{"cycles":"Fixed_10_Cycles"}'
python -m zemax_mcp.cli call diagnose --args '{"freq_target":35,"freq_stretch":40}'

# ⑤ 结构 diff：证明只改了授权面
python -m zemax_mcp.cli call diff_prescription --args '{"before":"原文件.zmx","after":"best.zmx","allowed":["26..32"]}'
```

回滚用 `checkpoint` + `load_design`；不要靠"再优化一轮把它拉回来"。

## 4. 目录约定

| 路径 | 内容 |
|---|---|
| `ARCHITECTURE.md` | 完整工作流 10 步、手段清单、诚实清单 |
| `docs/` | 设计方法论、操作数手册、API 笔记、验收、排障 |
| `skills/` | 坑速查 + 可复用脚本（`recipes/`）|
| `cases/` | 具体设计任务（默认不入库）|
| `zemax_mcp/` | MCP server / CLI / 后端 / 领域逻辑 |

## 5. 常见问题

见 `troubleshooting.md`。最短版：

- 连不上 → 检查 `ZEMAX_INSTALL_DIR`、许可、是否已有实例占用。
- **F/# = 10000** → 玻璃目录缺失，不是系统太慢。加 `AddCatalog("SCHOTT")`。
- **某视场 spot RMS = 0** → 没有光线到像面，不是像质完美。
- 路径含中文 → 换 ASCII（OpticStudio 对非 ASCII 路径不稳定）。
- 优化不动 → 看 merit 是否 9e9、变量是否到边界、是否视场丢光。
- MTF 归零 → 多半是离焦；先做对焦扫描。
- MTF 曲线随频率上升 → 残留球差/彗差，不是测量错误；进 polish 阶段压平。
