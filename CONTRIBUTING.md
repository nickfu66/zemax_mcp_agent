# 文件职责与边界（CONTRIBUTING）

> 只做一件事：**规定每个文件放什么、不放什么。**
> 不写教程、不写案例结论、不写变更历史。
>
> 加内容前先查表。**放错文件比不放更糟**，因为读者会去错误的地方找。

---

## 0. 三条总规则

1. **一个事实只有一个家。** 同一结论不要在多处重复；要引用就写路径。
2. **仓库只放中性、普适、可复用的内容。** 具体项目的指标/处方/一次性结论进 `cases/`（不入库）。
3. **只写验证过的。** 没验证的标"待验证"；没测到的标 `INDETERMINATE`，不写 0。

---

## 1. 根目录

| 文件 | 放什么 | 不放什么 |
|---|---|---|
| `README.md` | 定位、30 秒概览、快速开始、目录地图、工具分组、许可证 | 具体案例指标；教程细节；坑位清单 |
| `ARCHITECTURE.md` | **完整工作流 10 步**、分层职责、目标实现路径、手段清单、**诚实清单（哪些是空的）** | 操作数参数；API 坑位；文件边界 |
| `开工指令.md` | 给接手 AI 的执行顺序与硬性禁令 | 方法论正文；API 细节 |
| `CONTRIBUTING.md` | **本文件**：每个文件放什么 + 提交前检查 | 任何教程、案例、历史 |
| `CHANGELOG.md` | 按版本：新增/修复/删除/已知限制 | 设计结论；API 笔记 |
| `PROVENANCE.md` | 代码与数据来源、许可、明确未引入的内容 | 使用方法 |
| `LICENSE` | MIT 原文 | 其他 |
| `pyproject.toml` `requirements.txt` | 包元数据、依赖 | 业务逻辑 |
| `verify.py` | 一键自检入口（契约 + 离线冒烟 + 可选真机）| 具体测试用例 |
| `.gitignore` `.gitattributes` | 忽略规则与换行符 | 文档内容 |

---

## 2. `docs/` —— 中性知识与实测笔记

| 文件 | 放什么 | 不放什么 |
|---|---|---|
| `campaign.md` | **阶段化设计方法论**：阶段目标怎么反推、诊断字段含义、验收口径为什么单调、曲线非单调说明什么 | 操作数参数；API 行为 |
| `merit_function_cookbook.md` | **操作数手册**：方法论、易错点、实测口径 | 完整配方；案例结论；结构化参数（在生成文档里）|
| `operands_reference.md` | **操作数参考（自动生成）**：参数、推荐权重、失效条件、坑 | 手改（由 `tools/gen_operands_doc.py` 从 `knowledge/operands.json` 生成）|
| `zos_api_notes.md` | **ZOS-API 实测笔记**：本机真实行为、坑位、版本差异 | 设计方法；操作数语义 |
| `troubleshooting.md` | **排障**：症状 → 先查什么 → 怎么修 | 正常流程说明 |
| `verification.md` | **验收**：三层证据、假成功识别、交付检查表 | 怎么优化 |
| `quickstart.md` | 环境检查、安装、第一次跑通的最短路径 | 深入原理 |
| `adr/*.md` | 架构决策：背景/选项/结论/后果 | 教程；实现细节 |

> 工具清单**不落文档**：`python -m zemax_mcp.cli list` / `describe_tool` 从注册表直接读，
> 手写一份必然和真实 schema 漂移。

---

## 3. `skills/` —— 给 agent 的速查

| 文件 | 放什么 | 不放什么 |
|---|---|---|
| `gotchas.md` | **坑速查**：每条"现象/原因/对策"，一条一句 | 长推导；教程 |
| `recipes/README.md` | 已迁入工具层的方法索引 | 脚本正文 |

> 原 `recipes/*.py` 脚本已迁入工具层（`set_variables` `scan_start` `diff_prescription`
> `apply_merit_recipe` 等），详见 `skills/recipes/README.md`。
> **硬规则**：`skills/recipes/` 与 `cases/**/work/` 里不得出现 `be.system` /
> `backend.system`——需要原始 ZOS-API 的操作，要么补进 `backends/zos.py` 并暴露成工具，
> 要么删掉。`skills/recipes/` 由 `tests/test_no_raw_zosapi.py` 强制。

---

## 4. `zemax_mcp/` —— 代码

| 路径 | 放什么 | 不放什么 |
|---|---|---|
| `backends/zos.py` | **唯一**允许 import ZOSAPI 的地方 | 业务规则；报告格式 |
| `backends/base.py` | 后端协议、注册表 | 具体实现 |
| `domain/limits.py` | 衍射上限与余量 | 引擎调用 |
| `domain/gates.py` | 结构/数值体检（含折转系统符号约定）| 引擎调用 |
| `domain/diagnose.py` | 事实型诊断：只报测量到的状态，不给建议 | 决策；下一步该做什么 |
| `domain/state.py` | 内存快照/回滚/冻结求解标志 | 引擎调用 |
| `tools/` | 参数校验、统一信封、回读校验 | 领域算法 |
| `envelope.py` | 返回信封、ToolError、参数取值助手 | 业务逻辑 |
| `server.py` `cli.py` | MCP stdio / 命令行适配 | 业务逻辑 |
| `config.py` | 安装路径探测、配置读取 | 硬编码本机路径 |

**硬约束**：`domain/` 与 `tools/` 里出现 `import clr` 或 `ZOSAPI` 视为违规。

---

## 5. `cases/` `examples/` `vendor/` `tests/` `tools/` `data/

| 路径 | 放什么 | 不放什么 |
|---|---|---|
| `cases/<任务>/` | 真实需求、处方、过程脚本、结果、报告 | 通用方法（要提炼回 docs 才入库）|
| `examples/forms/` | **公开教学起点镜头**（只留 cooke-triplet 供 verify --live）| 客户处方；来源不明文件 |
| `vendor/` | 第三方零依赖代码：带来源头注释 + 许可 + 测试 | 需 numpy 的；许可不清的 |
| `tests/` | 离线单测；真机测试用 `@pytest.mark.live` 并默认跳过 | 需要人工判断的检查 |
| `tools/check_public.py` | 发布前卫生检查 | 业务校验 |
| `data/capability_cache.json` | 本机枚举缓存（可重建）| 手工维护的真相 |

> `cases/` 默认被 `.gitignore` 排除。
> **任务结束后的动作**：把可复用经验提炼到 `docs/` 或 `skills/recipes/`，
> 案例目录留在本地。这是"反向更新"的唯一正确路径。

---

## 6. 新增内容时的落位决策

```
这条内容是什么？
├─ 某个具体镜头的指标/结论 ──────────→ cases/<任务>/  （不入库）
├─ 一条可复用到别的镜头的经验 ────→ docs/ 或 skills/gotchas.md
├─ 一段能跑的代码 ─────────────────→ skills/recipes/（要能脱离案例运行）
├─ 本机 API 的特殊行为 ────────────→ docs/zos_api_notes.md
├─ 一个操作数的用法/坑 ────────────→ zemax_mcp/knowledge/operands.json（再 gen_operands_doc）
├─ 工作流/阶段/判据 ──────────────→ ARCHITECTURE.md 或 docs/campaign.md
├─ 一次架构选择 ──────────────────→ docs/adr/NNNN-*.md
└─ 改了行为/修了 bug ─────────────→ CHANGELOG.md（必须）+ 相关文档
```

**判断标准**：这条内容离开当前这个镜头还成立吗？成立 → docs/skills；不成立 → cases/。

---

## 7. 提交前检查

```
python verify.py                # 工具契约 + 离线冒烟
python -m pytest tests -q      # 单测
python tools/check_public.py   # 发布卫生
```

三项全过再提交。另外自查：

- [ ] 新内容放对了文件（对照 §6）
- [ ] 没有在多处重复同一段正文
- [ ] 改了行为 → 已更新 `CHANGELOG.md`
- [ ] 改了 API 行为 → 已同步 `docs/zos_api_notes.md` 与 `skills/gotchas.md`
- [ ] 改了 `knowledge/operands.json` → 已跑 `python tools/gen_operands_doc.py`
- [ ] 加了 vendor 文件 → 已更新 `vendor/README.md` 与 `PROVENANCE.md`
- [ ] 删了工具/文件 → 已同步 `README.md`、`ARCHITECTURE.md`、`skills/recipes/README.md`
