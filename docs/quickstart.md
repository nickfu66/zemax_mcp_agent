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

> 注意顺序：**先写 brief（判据），再优化**。没有 brief，`optimize` 会被 G1 拒绝。

```
# ① 写 brief + 可行性（G1 门：没 brief 不许优化）
python -m zemax_mcp.cli call draft_brief --args '{
  "task":"demo","targets":[
    {"id":"mtf35","kind":"image_quality","metric":"MTF","frequency_lp_mm":35,
     "field":"worst","direction":"both","op":">=","value":0.3}],
  "authority":{"continuous":[1,2,3,4,5,6]}}'
python -m zemax_mcp.cli call feasibility --args '{"task":"demo"}'

# ② 读结构 + 一阶量
python -m zemax_mcp.cli call load_design --args '{"path":"镜头.zmx"}'
python -m zemax_mcp.cli call describe_lens
python -m zemax_mcp.cli call first_order

# ③ 体检：确认结果可信（哨兵）
python -m zemax_mcp.cli call diagnose --args '{"freq_target":35,"freq_stretch":40}'

# ④ 定变量（G3：只认 brief 的授权面）+ 搭 merit（G2：check_merit 无 critical 才能优化）
python -m zemax_mcp.cli call set_variables --args '{"task":"demo","surfaces":["1..6"],"fields":["radius"]}'
python -m zemax_mcp.cli call clear_merit
python -m zemax_mcp.cli call add_operand --args '{"operand":"EFFL","target":50,"weight":300}'
python -m zemax_mcp.cli call add_operand --args '{"operand":"MTFT","target":0.35,"weight":4,"cells":{"Param2":0,"Param4":35}}'
python -m zemax_mcp.cli call check_merit

# ⑤ 优化 + 独立验收（写账本）
python -m zemax_mcp.cli call optimize --args '{"task":"demo","cycles":"Fixed_10_Cycles"}'
python -m zemax_mcp.cli call evaluate_round --args '{"task":"demo","move_class":"continuous","tier":"accept"}'

# ⑥ 结构 diff：证明只改了授权面
python -m zemax_mcp.cli call diff_prescription --args '{"before":"原文件.zmx","after":"best.zmx","allowed":["1..6"]}'
```

变差/被拒用 `rollback`（账本节点）回滚，不要靠"再优化一轮把它拉回来"。
完整流程见 `开工指令.md`。

## 4. 目录约定

| 路径 | 内容 |
|---|---|
| `ARCHITECTURE.md` | 完整工作流 11 步、手段清单、诚实清单 |
| `docs/` | 设计方法论、操作数手册、API 笔记、验收、排障 |
| `docs/pitfalls.md` | 坑速查（agent 必读）|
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
