# zemax_mcp_agent

**给 AI agent 用的 Zemax OpticStudio 设计工具包**：把"一句人话需求"变成
"可验收、可复现的镜头设计"。

不是"能连上 Zemax"的玩具，而是把**设计流程、判据、避雷点**固化成可执行的东西：
先算物理上限，再写判据，再测基线，再分级优化，最后用优化器之外的量独立验收。

```
  需求 ──► 物理上限 ──► 判据 ──► 基线 ──► 体检 ──► 分级优化 ──► 独立验收 ──► 归档
          (能不能做)   (做到什么)  (现在多差) (能不能信)  (几何→波前→MTF)  (真的好了吗)
```

---

## 30 秒看懂

- **单后端、真引擎**：通过 ZOS-API 驱动本机 OpticStudio，不做"假装计算"的纯 Python 近似。
- **判据优先**：先算衍射上限，目标不可达就别优化；每个任务先定数值判据。
- **分级优化**：几何收敛 → 波前收敛 → 压 MTF → 压平曲线。顺序不能换。
- **验收独立**：merit 下降不算成功，必须用 FFT MTF / 点列重新测。
- **诚实**：没测到的标 `INDETERMINATE`，不写 0。

## 已验证的事实

| 项 | 证据 |
|---|---|
| ZOS-API 可用 | 本机 OpticStudio 18.9.0.0（2024 R1），真实读写/优化/分析 |
| 工具契约 | `python -m zemax_mcp --selftest` 通过（55 个工具）|
| 离线测试 | `python -m pytest tests -q` 全部通过（真机测试默认跳过）|
| 真机端到端 | 42 面折转系统：加载、读写、DLS 优化、MTF/点列/波前全通 |
| 结构约束 | `diff_prescription` 机械证明"只改了授权的面" |

## 快速开始

```
python verify.py                       # 离线自检（不需要 Zemax）
python -m zemax_mcp --selftest         # 工具契约
python -m zemax_mcp                    # 作为 MCP server 启动（stdio）
python -m zemax_mcp.cli list           # 列出全部工具
```

真机需要：Windows + OpticStudio + pythonnet，并且**在完整权限终端**里运行
（受限沙箱会拦 pythonnet，见 `docs/troubleshooting.md` A1）。

完整步骤见 `ARCHITECTURE.md` §1，方法论见 `docs/design-methodology.md`。

## 目录地图

| 路径 | 作用 |
|---|---|
| `ARCHITECTURE.md` | **完整工作流 11 步**、分层职责、手段清单、诚实清单 |
| `开工指令.md` | 给接手 AI 的执行顺序与硬性禁令 |
| `docs/接手话术.md` | 一段可直接发给接手 AI 的项目速览（含最贵教训）|
| `CONTRIBUTING.md` | 每个文件放什么、不放什么 |
| `docs/` | 设计方法论、操作数手册、API 实测笔记、验收、排障 |
| `docs/pitfalls.md` | 坑速查（原 recipes 脚本已迁入工具层）|
| `cases/` | 具体设计任务（默认不入库，含私有处方）|
| `examples/forms/` | 一个公开教学起点镜头（供真机冒烟）|
| `zemax_mcp/` | MCP server / CLI / 后端 / 领域逻辑 |
| `vendor/` | 受控第三方零依赖代码（带来源与许可）|
| `tests/` | 离线单测 + 真机测试（`-m live`）|
| `scripts/` | 开发脚本：发布卫生检查、操作数文档生成 |
| `snapshots/` | `checkpoint` 运行时快照（默认不入库）|

## 工具一览（共 55 个）

| 分组 | 工具 |
|---|---|
| 任务书 | `draft_brief` `check_brief` `brief_status` `revise_brief` `feasibility` |
| 会话 | `load_design` `save_design` `describe_lens` `first_order` `checkpoint` `add_material_catalogs` `list_enum_members` `describe_tool` `list_backends` |
| 编辑 | `set_surface` `set_solve` `set_aperture` `set_fields` `set_wavelengths` `set_stop` |
| 变量/快照 | `set_variables`（G3 授权门）`capture_state` `restore_state` |
| 评价函数 | `clear_merit` `add_operand` `remove_operand` `list_operands` `operand_schema` `check_merit`（G2 门）|
| merit 配方 | `list_merit_recipes` `apply_merit_recipe` `save_merit_recipe` |
| 测量 | `spot` `mtf` `mtf_curve` `wavefront` `diffraction_limit` |
| 优化 | `optimize` `hammer` `quick_focus` |
| 验收/账本 | `evaluate_round`（G5–G9）`ledger` `rollback` `resume` |
| 结构动作 | `glass_query` `list_catalogs` `replace_glass` `insert_element` `remove_element` `set_surface_type` `isolate_group` `splice_back` |
| 起点扫描 | `scan_start`（一维/二维 probe 扫描）|
| 结构验证 | `diff_prescription` |
| 诊断 | `diagnose` |

`python -m zemax_mcp.cli describe <tool>` 查看单个工具的参数与拒绝条件。

## 三条最贵的教训

1. **merit 下降 ≠ 像质变好。** 必须独立测量。同一系统只换评价函数，MTF@35 能差 10 倍。
2. **点列 RMS = 0 不是像质完美**，是没有光线到达像面。此时任何 merit 都不可信。
3. **F/# = 10000 不是系统太慢**，是追迹完全没跑起来（多半是玻璃目录缺失）。

完整清单：`docs/pitfalls.md`、`docs/troubleshooting.md`。

## 发布前卫生检查

```
python scripts/check_public.py
```

检查：绝对个人路径、私有数据（.zmx/.ZDA/.agf）、密钥、超大文件、案例误入库。
**上传 GitHub 前必须通过**。

## 许可证与合规

- 代码：MIT（见 `LICENSE`）。
- 不包含任何 Ansys/Zemax 厂商数据（玻璃目录、手册、SDK、许可文件）。
- `examples/forms/` 的起点镜头来自公开教学资源，来源见 `PROVENANCE.md`。
- `cases/` 里的具体处方默认不入库。

## 状态

离线自检与真机端到端均已跑通。已知限制见 `CHANGELOG.md` 与 `ARCHITECTURE.md` §5。
