# 变更记录

## 3.13.0 — 2026-12-07（ZMX01 实盘复盘反向更新）

用真实目镜任务（ZMX01，6视场×4波长折转系统）跑了 11 轮优化，反向修复暴露的工具缺陷：

### 修掉的（真实 bug）

- **`optimize` 新增 `save_after`**：一步"短周期优化 + 存盘"，让"分进程续跑"这个真实约束能用工具表达，
  不必再裸调后端（这是复盘里"工具闭环被绕开"的首因）。真机验证：一次调用即产出 .zmx。
- **`check_merit` 漏检"幽灵操作数"**：MTFT/MTFS/RSCE 等 value=0（采样不足假 0 或死视场）会让
  `CalculateMeritFunction` 返回 9e9、DLS `FailedToStart` 且所有变量不动。原 check_merit 只查
  target=0/Param2，漏了 value=0。新增 `ghost_operand`（critical），`optimize` 的 G2 门据此拒绝。
  ZMX01 上这个坑卡了 3 轮。

### 文档/知识反向更新

- `optimize` 文档串加警告：长 timeout 会把 IPC 连接跑死（`管道已结束`），须短周期+存盘+跨进程续跑。
- `docs/pitfalls.md` 新增三条实测教训：死视场→9e9→FailedToStart、IPC 长优化崩溃、
  拆分/加片丢胶合光焦度须先恢复再优化。
- `knowledge/operands.json` 给 MTFT/MTFS/RSCE 补"采样不足假 0 / 死视场"失效条件，重新生成
  `docs/operands_reference.md`。
- 案例 `cases/ZMX01.../03_results/复盘_工具与工作流.md`：诚实记录"工具闭环只用了 1 轮就被绕开"
  及其四个原因（ghost 漏检、optimize 不能短周期续跑、authority 面号错位、evaluate_round 太重）。

### 验证

- 离线 204 passed（新增 ghost 检测 3 个测试）；`gen_operands_doc --check` 同步。

## 3.12.0 — 2026-12-06（开工指令跟上工具现状）

开工指令停在 P1 之前：没提 brief/可行性/G1、check_merit/G2、evaluate_round/账本、
set_variables/G3、结构授权、配方工具。照旧版做，第一步调 `optimize` 就会被 G1 拒绝且看不懂。

### 改的

- `开工指令.md` 重写为 10 步：写 brief → 可行性 → 读结构/体检 → 定变量(G3) →
  搭 merit+check_merit(G2) → 优化 → evaluate_round 验收写账本 → 结构提案 → 结构 diff →
  反向更新/发布。禁令表标注每条由哪个门强制。
- `ARCHITECTURE.md` 工作流表由 10 步扩到 11 步（加 brief、可行性、check_merit、
  evaluate_round），§2 行数更新到实际值。
- `docs/quickstart.md` 首次设计流程改为"先 draft_brief/feasibility 再优化"，
  否则会被 G1 拒。
- `zemax_mcp/server.py`：MCP `instructions` 现在随连接下发回路契约（SDK 与
  JSON-RPC 两条路径都带），agent 不必记得去读 markdown。
- 新增 `tests/test_server_instructions.py` 锁住 instructions 存在且讲了门与顺序。

## 3.11.0 — 2026-12-06（目录重命名：名字即作用）

| 原名 | 新名 | 原因 |
|---|---|---|
| `tools/`（根） | `scripts/` | 与包内 `zemax_mcp/tools/`（55 工具）同名，易混；它其实只放开发脚本 |
| `candidates/` | `snapshots/` | 存的是 `checkpoint` 快照，名字更直白；`cases/<task>/candidates/` 同步改 `snapshots/` |
| `skills/` | 删除，并入 `docs/` | 只剩坑清单与一份迁移说明；`pitfalls.md` 移到 `docs/`，目录名与 Qoder skills 概念冲突 |

- 同步更新 `config.SNAPSHOTS_DIR`、`.gitignore`、`scripts/check_public.py`、CI、所有活文档引用。
- `tests/test_no_raw_zosapi.py` 的脚本扫描目标由 `skills/recipes` 改为 `scripts`（公开发布脚本仍不得碰 ZOSAPI）。
- CHANGELOG / spec / vendor 里的历史旧名保留（历史记录不改写）。

## 3.10.0 — 2026-12-06（审计修复：功能缺陷 + 死代码清理）

### 修掉的功能缺陷

| 问题 | 修复 |
|---|---|
| `evaluate_round` 从不测子组焦距，EFLY 目标永远 unknown、永不 accepted | 后端加只读 `group_first_order(start, stop)`（临时 EFLY 操作数，读完即删不污染 merit），`_measure` 按 brief 的一阶量目标填 `group_first_order` |
| `diagnose` 不报系数失控 | `Diagnosis` 加 `sanity_problems`，`diagnose()` 调用 `sanity_check`（圆锥/非球面系数/半径/厚度越界） |
| `revise_brief` 文案指向不存在的 `approve_structure`，且无批准结构的入口 | `revise_brief` 加 `structure={kind,surfaces,rationale}` 参数，真正调用 `add_structure_approval` |
| `efl_locked_maximin` 配方名不副实（从不自动加权） | `apply_merit_recipe` 在无显式 weights 时，测当前 MTF、用 `maximin_weights` 给最差视场加权，返回 `maximin_applied` |

### 删掉的死代码

| 项 | 依据 |
|---|---|
| `domain/state.py: freeze_solves` + 3 个测试 | 零生产调用；真机复核 save/reload 无漂移，"保存前冻结"反而破坏 resume |
| `domain/variables.py: normalize_surfaces` | 零引用（`expand_ranges` 已覆盖） |
| `domain/ledger.py: children`、`domain/loop.py: tier_of` | 零引用 |
| `data/capability_cache.json` | 无任何读者（且含本机绝对路径） |

### 验证

- 离线 195 passed；真机 `ZEMAX_LIVE=1` 7 项全过（新增 `group_first_order` 真机读数、EFLY 验收）。
- 真机复核 save→reload 在 cooke 与 ZMX01 上 spot/EFL 一致。

## 3.9.0 — 2026-12-06（P5 收尾：docs 生成器）

### 新增

- `tools/gen_operands_doc.py`：从 `knowledge/operands.json` 生成 `docs/operands_reference.md`（操作数参数/推荐权重/失效条件/坑）。`--check` 模式供 CI 用，不同步即失败。
- `tests/test_knowledge.py::test_generated_reference_is_in_sync`：改知识不重新生成文档，测试就挂。
- CI 新增 "Docs in sync" 步骤。

### 说明

- 操作数结构化事实现在只有一个来源（`knowledge/operands.json`），`check_merit`、`operand_schema`、生成文档都读它——消灭 spec D11 的"同一事实多个版本"。
- `merit_function_cookbook.md` 保留方法论与实测故事，结构化参数交给生成文档。

## 3.8.0 — 2026-12-06（补齐 P4 缺口：改面型 + 截断法）

### 新增

| 工具 | 作用 |
|---|---|
| `set_surface_type` | 改面型（Standard↔EvenAspheric 等）。`ChangeType` 接受 `ISurfaceTypeSettings`，正确用法 `ChangeType(GetSurfaceTypeSettings(enum))`（实测）；G3 结构门 |
| `isolate_group` | 截断法：把面区间截成独立系统，移植孔径/视场/波长/材料目录后追迹正常（F#<1e4），让 EFLY 类子组约束从 nan 变可表达 |
| `splice_back` | 把子组写回原区间并切回原系统（先删原区间再拷回，避免面数翻倍）|

### 修正

- `docs/zos_api_notes.md`：`ChangeType` 的正确用法（旧记录误判为"签名不匹配、不提供工具"）。

### 验证

- 真机（OpticStudio 2024 + pythonnet）：`ZEMAX_LIVE=1 pytest tests/test_live_zemax.py` 6 项全过，含改面型、截断/接回（EFL 复原）。
- 离线 194 passed，`--selftest` OK。

工具 52 → 55 个。

## 3.7.0 — 2026-12-06（P6：recipes 归并 + 硬规则落地）

### 新增

- `scan_start`：一维/二维 probe 扫描找可行起点（吸收 `focus_scan.py`；probe 永不写 best，扫完恢复原值）。
- `tests/test_no_raw_zosapi.py`：领域层/工具层不得 import ZOSAPI；`skills/recipes/` 不得用 `be.system`。

### 删掉的

- `skills/recipes/` 5 个绕过工具层的脚本：`staged_optimize.py` `set_variables.py` `focus_scan.py` `diff_prescription.py` `connect_and_load.py`——能力已全部进工具层。
- `skills/recipes/build_lib_eyepiece.py`：案例专用，移入 `cases/ZMX01_.../work/`（私有，不入库）。
- `tests/test_diff_recipe.py`：被测脚本已删，覆盖在 `tests/test_diff.py`。

`skills/recipes/` 现只剩 `README.md`（指向工具层）。

工具 51 → 52 个。

## 3.6.0 — 2026-12-06（P5：merit 配方对象化 + 知识扩展）

### 新增

| 工具 | 作用 |
|---|---|
| `list_merit_recipes` | 列出内置配方（rsce_geometry / rwce_wavefront / mtf_target / efl_locked_maximin）|
| `apply_merit_recipe` | 应用配方并**强制** check_merit；参数化视场/频率/maximin 权重/厚度与圆锥边界 |
| `save_merit_recipe` | 把当前评价函数存为案例配方 |

- `domain/recipes.py`：吸收 `staged_optimize.py` 的三阶段 merit 构建与 maximin 加权（纯数据计划，可单测）。
- `knowledge/operands.json` 扩到 14 条：新增 COLT/COGT/EFLX/ETGT。

工具 48 → 51 个（达到 spec §6 的 51 个目标）。

## 3.5.0 — 2026-12-06（P4：结构执行器 + 处方 diff）

### 新增

| 工具 | 作用 |
|---|---|
| `glass_query` `list_catalogs` | 查玻璃 nd/vd、列目录 |
| `replace_glass` | 换玻璃；G3 结构门（须先批准） |
| `insert_element` `remove_element` | 加/删片；G3 结构门；插片按 t/n 补偿空气间隔 |
| `diff_prescription` | 按面身份比对两个 .zmx 的语义字段，证明"只改了授权面" |

- `domain/moves.py`：结构动作授权（未批准即拒绝 + 返回提案）+ 插片补偿；不提供预先授权口子。
- `domain/diff.py`：从 recipe 移植并修 bug（CONI 可见、重复键逐条比）。

### 说明

- 改面型（`set_surface_type`）暂不提供：本机 ZOS-API 的 `ChangeType` 签名不匹配，需要时改 .zmx 再 load。

工具 42 → 48 个。

## 3.4.0 — 2026-12-06（P3：账本 + 两档回路 + 独立验收）

### 新增

| 工具 | 作用 |
|---|---|
| `evaluate_round` | 自己测量、按 brief 判定、写账本、决定 best；G5（probe 不写 best）、G6（不看 merit）、G7（丢光拒绝）、G9（结构 diff 越界拒绝） |
| `ledger` | 查账本、当前 best、各动作类连续无改善计数 |
| `rollback` | 从账本节点的 .zmx 重载设计 |
| `resume` | 跨进程恢复 best 现场 |

- `domain/ledger.py`（JSONL 账本 + 动作类连续计数）、`domain/loop.py`（两档判定）。
- `diagnose` 增加可选 `task`：附带动作类耗尽状态与未尝试类（D7 对策）。
- `sanity_check` 增加非球面系数失控判定（PARM > 1e3）。

工具 38 → 42 个。

## 3.3.0 — 2026-12-06（P2：任务书 + 可行性 + 验收对照）

### 新增

| 工具 | 作用 |
|---|---|
| `draft_brief` | 从显式参数起草 brief（v1），写 `cases/<task>/brief.json` |
| `check_brief` | 校验口径完整性（目标/频率/容差/授权面） |
| `brief_status` | 版本、目标、授权与可行性结论 |
| `revise_brief` | 修订口径并升版本、记录理由（防口径漂移） |
| `feasibility` | 目标频率的 MTF 衍射上限 + 一阶量面区间 + 结构上限，结论写回 brief |

- `domain/brief.py`（口径唯一真相）、`domain/feasibility.py`（衍射上限 + 结构可达）、`domain/acceptance.py`（按独立测量判定，不用 merit）。
- 错误家族 `gate` 增加 G1：`optimize`/`hammer` 必须存在且已过可行性的 brief。

### 改动

- `mtf` / `first_order` 有 brief 时附带 `against_brief`（实测 vs 目标 vs 达标）。
- `set_variables` 未显式给 authority 时自动取活动 brief 的授权面。
- `optimize` / `hammer` 增加可选 `task` 参数。

工具 33 → 38 个。

## 3.2.0 — 2026-12-06（P1：评价函数体检 + 批量变量 + 知识层）

### 新增

| 工具 | 作用 |
|---|---|
| `check_merit` | 吸收 `preflight` 并补全：变量数、merit 可算、负权重、目标项权重占比、逐项失效条件（MTFT/MTFS target=0 / Param2≠0、MNCT/MXCT 符号、OPDX 主光线单点）、操作数数量、追迹死亡哨兵 |
| `set_variables` | 面区间 × `{radius,thickness,conic,parm1..8}` × `{variable,fixed}` 一次设完；G3 授权门（面号/字段越界即拒） |
| `capture_state` / `restore_state` | 内存快照与回滚，覆盖 R/T/K + 非球面 PARM1-8（LDE 列 12..19），不落盘 |

- `zemax_mcp/knowledge/operands.json`：操作数语义/失效条件/推荐权重（数据，非散文），`check_merit` 与 `operand_schema` 都读它。用 JSON 而非 YAML，保持主链零依赖（CI 只装 pytest）。
- `domain/merit.py`（体检纯逻辑）、`domain/variables.py`（字段归一 + G3）、`tools/_gate.py`（G2/G3 集中实现）。
- 错误家族 `gate`：门拒绝有稳定 `code` + `fix`，agent 可按 code 分支。

### 改动

- `set_solve` 的 `field` 枚举扩到 `parm1..parm8`（非球面系数作变量，§6.4 的表达力缺口）。
- `optimize` / `hammer` 前置从后端 `preflight` 换成完整 `check_merit`（G2 + G10）。
- `operand_schema` 附上 `knowledge`（推荐值/失效条件/坑）。
- `state.py` 的快照/冻结支持非球面系数。

### 删掉的

- 后端 `preflight()`：已被 `domain/merit.py` 完全取代，工具层不再调用；同时补了 PARM 单元格读写（`set_surface`/`set_solve`/`read_parms`），后端净增 18 行。

工具 29 → 33 个。

## 3.1.0 — 2026-12-06（死代码清理 + 事实型诊断）

### 删掉的

| 项 | 原因 |
|---|---|
| 6 个工具：`restore_checkpoint` `merit_value` `preflight` `set_all_variables` `plan_campaign` `diagnose_lens` | 前四个与别的工具是同一个后端调用或与授权面冲突；后两个是写死的阶段教条 |
| `domain/campaign.py`（1013 行）+ `tools/campaign.py` + `skills/recipes/campaign.py` + `tests/test_campaign.py` | 评价函数由领域代码代写（`build_merit` 按视场×波长铺 `OPDX`，实测 1199 个操作数把 merit 撑爆），agent 看不见自己被塞了什么 |
| 后端 11 个方法（`wizard` `prune_merit` `new` `scale` `set_all_radii_variable` `set_all_thicknesses_variable` `distortion` `encircled_energy` `relative_illumination` `analyze_raw` + wizard 枚举表）| 全仓零调用者；`wizard`/`prune_merit` 是 merit 失控的来源 |
| `docs/tools.md` | 声称自动生成但没有生成器，且列着已删工具 |

后端 1378 → 1116 行，工具 35 → 29 个。

### 拆出来的

- `domain/diagnose.py`：从 campaign 拆出的**事实型诊断**，只报测量到的状态，不给建议。
  `tools/diagnose.py` 是它的唯一工具入口。
- `domain/state.py`：内存快照 / 回滚 / 冻结求解标志（probe 档每轮都要回滚，落盘往返会让求解标志漂）。

### 修掉的

| bug | 影响 |
|---|---|
| `diff_prescription.py` 按首个 token 建字典，同一个键只留最后一条 | `CONI`（圆锥）不在比较键里、38 条 `PARM` 只比最后一条、24 条 `WAVM` 只比最后一条——非球面系数与波长改动全部隐形，"只改了授权面"无法被证明 |
| `gates.py` 的 fix 提示指向已删工具（`set_all_variables` / `preflight`）| 质量门让 agent 去调不存在的工具 |
| `.github/workflows/ci.yml` 冒烟 `describe run_campaign` | CI 必挂 |
| `staged_optimize.py` / `build_lib_eyepiece.py` 硬编码个人绝对路径 | `check_public.py` 会拦 |

### 验证

`python -m pytest tests -q` 91 通过；`--selftest` OK；`verify.py --quick` EXIT 0；
`tools/check_public.py` PASS。

## 3.0.0 — 2026-12-06（找到总根源：MTFT 采样不足返回假 0）

### 核心发现

**`MTFT`/`MTFS` 用 `Param1=1`（32×32）时，像差大的视场返回假 0。**

| Param1 | field6 @35 返回 |
|---|---|
| **1** | **0.0（假）** |
| 3 | 0.4044 |
| 4 | 0.4040 |
| 8 | 0.4037 |

而 `be.mtf()` 对同一视场给 0.403。假 0 在 merit 里变成「目标 0.42 / 实际 0」，
单项贡献 14/100，**主导 merit 把优化器带偏** —— 这就是之前所有优化失败的总根源。

### 修完后第 1 轮就全面提升

| 指标 | 修前 | **修后** |
|---|---:|---:|
| MTF@30 | 0.3252 | **0.3510** |
| **MTF@35** | 0.3412 | **0.3560** |
| MTF@40 | 0.2909 | **0.3010** |
| 上升处 | 21 | **19** |
| 最大上升 | 0.0619 | **0.0581** |
| 点列 | 4.2–34.0 | **8.2–35.7（更均匀）** |
| 目镜玻璃 | 11.80mm | 11.92mm |

**MTF@35 全视场达标（最低 0.356），MTF@40 0.301 接近目标。曲线仍 19 处上升。**

### 本轮修复的 4 个 bug

| # | bug | 修法 |
|---|---|---|
| 1 | MTFT 采样不足返回假 0 | Param1 ≥ 3 + 幽灵项自检 |
| 2 | `list_operands` 用 0-based | 改 `range(1, N+1)` |
| 3 | `optimize()` 工具泄漏 | finally Close |
| 4 | 超时后后台仍在跑 | Cancel + WaitForCompletion 再 Close |

### 剩余问题

19 处上升集中在 f5t/f6t（边缘视场切向像散）。12mm 三面结构力臂不足。
**现在评价函数终于可信，可以重做之前因幽灵目标失败的所有尝试**（26–30 非球面、三片式、长时优化）。

## 2.7.0 — 2026-12-05（26–30 面探索：找到改进点 + 修两个优化器 bug）

### 结果：v2 四项指标全部改善

| 指标 | 原 dub12 | **v2** |
|---|---:|---:|
| MTF@30 | 0.3252 | **0.3420** |
| MTF@35 | 0.3399 | **0.3412** |
| MTF@40 | 0.2738 | **0.2909** |
| 上升处 | 24 | **21** |
| 最大上升 | 0.0650 | **0.0619** |
| 目镜玻璃 | 11.80mm | 11.80mm |

改进来自 **s26 厚度 ×1.1 + s27 厚度 ×1.2**（敏感性扫描 + 二维扫描找到）。

### 敏感性扫描（26–30 逐参数）

| 面 | 参数 | 效果 |
|---|---|---|
| s27 | 厚度 | **最安全**：×1.5 时 min35 0.331→0.343 |
| s26 | 厚度 | **最有效**：×1.2 时 f5t 0.509→0.544，但 min35 掉 |
| s26/s27/s28/s29/s30 | 半径 | 多数 ±40% 就丢光（悬崖边）|

### 26–30 改偶次非球面

s26/s28/s29/s30 从 STANDARD 改成 EVENASPH（各加 PARM1-8）。
PARM=0 时系统完全不变（已验证），32 个新自由度可用。
但一放开优化，MTF 就崩（0.3412→0.0134），权衡依然存在。

### 修复两个后端 bug

**bug 3**：`optimize()` 没在 finally 里 Close → 一次异常后优化器永久打不开；
**bug 4**：`RunAndWaitWithTimeout` 超时后后台仍在跑，Close 释放不掉，
必须先 `Cancel()` + `WaitForCompletion()` 再 `Close()`。

两个 bug 都写进 `skills/gotchas.md`。另记录「单次优化变量控制在 20–30 个以内」。

### 结论

26–30 确实有自由度（s26T/s27T 有效），但**不能解决 f5/f6 切向像散**。
所有方案仍落在同一条权衡曲线：压曲线必掉 MTF。

## 2.6.0 — 2026-12-05（单调性攻坚：定位到边缘视场切向像散）

### 关键进展

| 文件 | MTF@35 | 上升处 | 位置 |
|---|---:|---:|---|
| asph2_o5（原始）| 0.4009 | **66** | f3t,f4t,f5t,f6t |
| **dub12_118mm_mtf35_034** | **0.3399** | **24** | **f5t,f6t** |
| dub12_monotonic_tradeoff | 0.2169 | **9** | f5t,f6t |

双胶合把非单调曲线从 4 条压到 2 条、上升处从 66 降到 24。

### 根因不是色差，是边缘视场切向像散

```
f5 tangential [0.827, 0.606, 0.391, 0.31, 0.34, 0.432, 0.511, 0.495, ...]  ← 先降后升
f5 sagittal   [0.946, 0.900, 0.840, 0.791, 0.732, 0.686, 0.631, ...]        ← 单调
```

切向先降后升 = 离焦/像散签名；弧向完全正常。

### 排除人眼模型

把人眼模型换成 f=17 理想透镜后，f5t/f6t **仍然非单调**（且更差）。
→ 像散在目镜里，不在眼睛模型。

### 单调性与 MTF 是明确对抗关系

| 方案 | MTF@35 | 上升处 |
|---|---:|---:|
| 保 MTF | 0.3399 | 24 |
| 折中 | 0.2169 | 9 |
| 几乎单调 | 0.0547 | 3 |

### 结论

12mm + 2 片元件的约束下，「全 12 条单调」与「MTF@35≥0.33」不能同时满足。
真实目镜（Erfle 4 片、Nagler 6–7 片）之所以多片，就是为了修边缘像散。

要真正单调必须四片以上（18–25mm 玻璃），或放宽视场到 17.6°，
或接受 f5/f6 切向的轻微上升。

## 2.5.0 — 2026-12-05（12mm 双胶合：MTF@35 0.34 达标，但曲线仍非单调）

### 结果

`03_results/dub12_118mm_mtf35_034.zmx`：

| 项 | 值 |
|---|---|
| 目镜玻璃 | **11.80 mm**（H-ZK3A 5.99 + N-SF6 5.81）|
| MTF@35 最低 | **0.3400**（全视场 ≥0.33）|
| MTF@30 / @40 | 0.3250 / 0.2740 |
| 点列 | [4.1, 4.3, 5.0, 7.5, 15.2, 33.8] µm |
| 曲线单调 | ❌ 24 处上升，最大 0.0650 |

### 单色表现（根源）

| 波长 | 双胶合 | 单片（对比）|
|---|---:|---:|
| w1 0.546µm | 0.4577 | 0.714 |
| w2 0.644µm | **0.3740** | 0.248（**大幅改善**）|
| w3 0.480µm | **0.0814** | 0.225（**恶化**）|
| w4 0.436µm | 0.1167 | 0.014 |

**色差被「挪」了位置而非消除——二级光谱。**

### 两个致命 bug（修完后 MTF@35 从 0.006 跳到 0.34）

**bug 1：MNCT/MXCT 在 −Z 系统里符号写反**

厚度是负数，想约束 [2,8]mm 必须写 `MNCT(-8)` / `MXCT(-2)`。
写成 `MNCT(2)` 时单项误差 8、贡献 1920，merit 被撑到 3.29（真实值 0.015），
优化器一直在跟幻影约束搏斗。

**bug 2：验收分支写反**

passing/not-passing 两个分支写反，导致 MTF@35=0.3362 的达标解被 0.008 的不达标解淘汰。

两个 bug 都写进了 `skills/gotchas.md`。

### 试过但失败的路径

| 方法 | 结果 |
|---|---|
| 等权 4 波长 RWCE 抛光 | mtf35 → 0.3107，回滚 |
| 标量评分（rise + 罚分）| 方案 score 0.359 vs 起点 0.062 |
| 逐波长 MTFT（w3/w4 各 12 操作数）| mtf35 → 0.174 |
| 玻璃压到 11.5 / 11.0mm | MTF@35 → 0.217 / 0.183 |

### 结论

12mm 双胶合只有 6 个自由度，不足以同时满足「MTF@35≥0.33」和「全波长平衡」。
要真正单调必须上**三片式消色差**（apochromat，用 CaF₂ / H-FK95N 特殊色散玻璃）。

## 2.4.0 — 2026-12-05（双胶合目镜尝试：未成功，记录三条硬结论）

用户要求：删掉 31 面平板，把单片换成胶合双片。

### 结论一：31 面确实可以删

H-TF3L 平板（R=inf）几乎不参与成像，删掉不影响。

### 结论二：32.9mm 厚度在做真实的光学工作

原元件是**厚弯月负透镜**（f=-18.4mm），厚度贡献了 **17% 的光焦度**：

```
φ = (n-1)(1/R1-1/R2) + (n-1)²t/(n·R1·R2)
  = -0.0451 + (-0.0093) = -0.0544
```

减薄到 9mm 后系统减少约 19mm 等效光程，无法通过调整间隔/后焦找回焦点
（扫 s30 100–200mm、后焦 1–30mm，最好 spot 仍有 429 µm）。

### 结论三：负光焦度元件的消色差方向是反的

对 φ_total < 0 的元件，消色差要求：

| 玻璃 | Vd | 光焦度 | 焦距 |
|---|---:|---:|---:|
| H-ZK3A（冕牌）| 61.2 | **-0.1010** | -9.9 mm |
| N-SF6（火石）| 25.4 | **+0.0419** | +23.8 mm |

**冕牌负、火石正** —— 与正光焦度双片（冕牌正、火石负）相反。
第一次做反了，导致双胶合完全没有消色差效果。

### 实测结果（等厚双胶合 16.5+16.4mm，胶合面 R=32）

| | 单片 asph2_o5 | 双胶合 |
|---|---:|---:|
| MTF@35 | **0.4009** | 0.2982 |
| MTF@40 | **0.4091** | 0.2866 |
| w1 (0.546µm) | **0.714** | 0.533 |
| w2 (0.644µm) | **0.248** | **0.009** |
| 多色上升 | 87 | 81 |

**双胶合全面更差，色差反而恶化。**

### 为什么没做成

1. 只扫胶合面半径一个自由度**调不出消色差**——需要三个面按 φ1:φ2 分配光焦度；
2. 优化器不收敛：MTF 评价 202s/轮太慢；多波长 RWCE 的约束权重（150）稀释了 RWCE 项，
   merit 发散到 2.50；
3. 32.9mm 厚度的内部像差校正不可替代。

### 下一步（2–3 小时完整流程）

1. 按消色差条件直接算三半径：φ1=-0.101、φ2=+0.042，选 RB=20 → RA=-10.5、RC=+28.6；
2. 先 RSCE 纯几何优化压点列；
3. 再加多波长 RWCE，约束权重降到 20 以内；
4. 最后 MTFT 收尾。

详见 `03_results/报告_双胶合尝试.md`。

## 2.3.0 — 2026-12-05（定论：MTF 曲线振荡是色差，不是采样）

用户质疑「除思路1外 MTF 曲线都振荡，是采样不行还是设计问题」。做了三步判定实验。

### 决定性证据

| 波长组合 | 上升处 | 最大上升 | MTF@35 最低 |
|---|---:|---:|---:|
| 只 w1 (0.546µm) | **0** | 0.0000 | 0.545 |
| 只 w2 (0.644µm) | **0** | 0.0000 | 0.096 |
| **w1 + w2（等权）** | **88** | **0.1518** | 0.228 |
| **w1 + w4 (0.436µm)** | **102** | **0.1225** | 0.277 |
| 四波长（原始权重）| 80 | 0.0732 | 0.379 |

**单色 0 处上升，混合立刻 88–102 处上升。采样无法解释。**

### 轴向色差量级

| 文件 | 轴向色差 | 各波长最佳焦点处的 spot |
|---|---:|---|
| thin12_31_32_lens | **4.75 mm** | 主波长 4.0 µm，其余 51–98 µm |
| asph2_o5 | **5.50 mm** | 主波长 2.8 µm，其余 58–123 µm |
| p2_real_lens | **6.25 mm** | 主波长 2.2 µm，其余 49–95 µm |

### 机理

多色 MTF = Σwᵢ·MTFᵢ/Σwᵢ。对焦波长曲线平缓下降；离焦波长曲线先降到零附近再回升；
两者加权相加 → 低频被撑着、中频被拖低、高频回升 → 局部上升。

### 根因

目镜只有一片 **N-SF6**（Vd=25.4，极高色散），完全没有消色差。
单片理论轴向色差 f/V ≈ 0.47mm，实测 4.75mm，前组也贡献约 4mm。

### 修法

必须消色差：胶合双片（N-SF6 + H-ZK3A）或低色散玻璃；非球面可放在双片外表面，
仍满足「最多 2 个非球面」。调非球面系数/加采样/加权重都压不平。

### 为什么思路1 不振荡

思路1 原始所有波长都一样差（0.147/0.102/0.146/0.003），曲线形状相近所以单调。
**低性能掩盖了色差**，不是它色差小。

### 新增文档

- `skills/gotchas.md`：MTF 振荡三步判定法 + 实测数据表
- `docs/zos_api_notes.md` §25：多色 MTF 振荡的归因方法与代码
- `cases/.../03_results/报告_MTF振荡归因.md`：完整证据链

### 反面教训

**不要用「换玻璃」验证色差**——换玻璃同时改变 nd（焦距），系统立刻离焦，
MTF 全部掉到 0.001，看不出色差改善。要用「波长组合」法。

## 2.2.1 — 2026-12-05（思路1 穷举搜索：确认 field6 已达该结构极限）

### 三个思路结果归档（2026-12-05）

| 思路 | 结果文件 | MTF@30 | MTF@35 | MTF@40 | 玻璃最厚 |
|---|---|---:|---:|---:|---:|
| 1 | `work/p1_input.zmx`（原始即最优）| 0.1465 | 0.122 | 0.097 | 11.20 |
| 2 | **`03_results/p2_real_lens_mtf35_031.zmx`** | 0.2830 | **0.3130** | 0.2400 | 12.81 |
| 3a | `03_results/asph2_o5.zmx` | 0.4252 | **0.4009** | **0.4091** | 32.94 |
| 3b | `03_results/p3b_eyepiece_plus_fieldlens.zmx` | 0.4230 | **0.4075** | 0.4063 | 32.94 |
| 3c | **`03_results/thin12_31_32_lens.zmx`** | 0.3614 | **0.3794** | 0.3174 | **12.00** |

思路2 的结果文件此前在清理临时文件时被误删，已重跑恢复（519s，4 轮接受，
数字与首次完全一致，可复现），并归档为 `p2_real_lens_mtf35_031.zmx`。

详见 `03_results/三个思路结果汇总.md`。

### 思路1 穷举搜索（2026-12-05 下午）

用户指出原文件「只差 22° 一条 MTF」。确认属实：field1–5 切向 0.355–0.394 全过，
只有 field6(22°) 切向 0.122 不达标（弧向 0.363 达标）。

**穷举了 34/35/36 的所有参数与前后间距**：

| 变量 | 范围 | 结果 |
|---|---|---|
| s35 R1 | −10 … −30 | 只有 −14.03 能算 MTF |
| s36 R2 | 15 … 100 | 只有 25.39 能用 |
| s35 PARM2 | ×0.2 … ×20 | 只有 ×1.0 能用 |
| s34 厚度 | 0.5 … 10 | 只有 2.527 能用 |
| s36 厚度 | −8 … −50 | 只有 −18.35 能用 |
| R1×T34 网格 | 55 点 | 最好 spot_max 49.8，但 MTF min 掉到 0.005 |
| T34×T36 网格 | 36 点 | 只有原配置 MTF 可用 |
| 优化器（MTF 重权/全视场/RWCE）| 23 变量 | 0 轮接受 |
| **纯 field6 评价函数** | 23 变量 | merit 降 82%，f6t 反而 0.122→0.115 |

**结论：系统在 T34=2.527 / R1=−14.03 / R2=25.39 处是尖锐局部最优，
这组自由度不足以在保住其余 5 个视场的同时修 field6。**

物理解释：field6 切向 0.122 vs 弧向 0.363 = **边缘像散**；像散需要在远离光阑处
有另一个带光焦度的面提供校正力臂，而 34/35/36 三面间距仅 2.5/9.1mm，没有力臂。

**已验证有效的方向**：在交付文件里把 31/32 从平板改成曲面（中间像之前引入光焦度面），
field6 从 0.026 → 0.274。→ 加镜片必须在中间像之前，不是 34 之后。

## 2.2.0 — 2026-12-05（交付修复：玻璃 32.9→12mm + 思路1 重做记录）

### 交付修复（按用户要求：不动 26–30，允许动 31/32）

**问题**：`asph2_o5.zmx` 的 N-SF6 玻璃厚 32.94mm（应 ≤12mm），曲线 2–50 lp/mm 有大量上升。

**做法**：把 31（H-TF3L）和 32（空气）从**平面改成真实曲面**——平板变透镜；
s33 厚度约束 ≤12mm；变量 22 个（31/32 曲率厚度 + 33/34 曲率圆锥 PARM1-6 厚度）；
分级优化 RSCE → RWCE，MTF 优先验收。

| 项 | 原 asph2_o5 | **thin12_31_32_lens** |
|---|---:|---:|
| N-SF6 玻璃厚度 | **32.94 mm** | **12.00 mm** |
| 31 / 32 面 | 平面 R=inf | R=340.05 / R=277.78（真实透镜）|
| MTF@30 | 0.4252 PASS | 0.3614 PASS |
| **MTF@35** | 0.4009 PASS | **0.3794 PASS** |
| MTF@40 | 0.4091 PASS | 0.3174 FAIL |
| 曲线最大上升（2–50）| 0.0911 | 0.0732 |

**结论**：玻璃厚度达标、MTF@35 仍全过；MTF@40 掉到 0.3174，单调性只改善 20%。
12mm 玻璃下两片非球面自由度不足以同时压平场曲与修球差。抛光 12 轮 0 接受（局部最优）。

### 思路1 重做（两片式、最多 2 非球面）

试了 **7 种新增透镜位置/形式**（34 后零光焦度弯月、双凸 f=21/f=50、平凸、光焦度分配；
36 后弯月/双凹），**全部无法改善 field 6**（最好 0.1235 vs 基线 0.122）。
三种评价函数（RWCE / MTFT target=0.35 / MTF+自适应加权）均 0 轮接受。

**关键发现**：在交付文件里把 **31/32 从平板改成透镜**（等价于在**中间像之前**加一片），
field 6 从 **0.026 提升到 0.274**，各视场变均匀（0.21–0.48）。
→ **加镜片的位置应该在中间像之前，不是之后**。这是思路1 的下一条路径，但需改 31/32。

### 新增实测知识

- **MTFT target 语义**（已在 2.1.0 更正）：target=期望值，merit=|v−target|；
- **RWCE 与 MTF 在本像差量级下不相关**：spot 从 53.7 降到 37.7 µm，MTF@35 反而从 0.12 掉到 0.02；
- **平板给曲率是有效的自由度**：31/32 从 R=inf 改成真实曲面后，field 6 提升 10 倍；
- **加玻璃必须按 t/n 补偿空气间隔**，否则起点离焦；
- **厚玻璃（33mm）是原设计修 field 6 的手段**：减薄到 12mm 后 field 6 从 0.40 掉到 0.03，
  必须靠 31/32 补回来。

### 交付文件

| 文件 | 说明 |
|---|---|
| `03_results/thin12_31_32_lens.zmx` | **玻璃 12mm，MTF@35 全过（0.3794）**，31/32 为真实透镜 |
| `03_results/asph2_o5.zmx` | 玻璃 32.9mm 超限，仅作参考 |
| `03_results/p3b_eyepiece_plus_fieldlens.zmx` | 加场镜版（玻璃仍 32.9mm）|

## 2.1.1 — 2026-12-05（思路3 加场镜成功 + 镜头库尝试记录）

### 2026-12-05 上午补充（加镜片 + 镜头库）

**思路3 + 1 片球面场镜：成功**

在 34 面后插零光焦度等半径弯月（R=−150，H-ZK3A，2.5mm），按 t/n 补偿空气间隔保总后焦：

| | 不加 | 加场镜 |
|---|---:|---:|
| MTF@35 最低 | 0.4009 | **0.4075** |
| MTF@30 / @40 | 0.4252 / 0.4091 | 0.4230 / 0.4063 |

三频全过 0.33。交付：`cases/ZMX01_.../03_results/p3b_eyepiece_plus_fieldlens.zmx`。

**镜头库（ZEBASE 517 个 .zmx）：找到并选好了，但共轭匹配未完成**

- 筛出目镜类：C_028 ERFLE 30°（EFL 25.07）、C_004 ERFLE 5-lens 30°（25.42）、
  C_026 CANZEK 55°（25.00，spot 1.2µm 最优）；
- 选 C_028，用 `LDE.RunTool_ReverseElements(1, n-2)` 反转 + OpenScale 缩放到 f=16.667；
- 反转结构正确（面序 SF12/SK3/SSK4A/BK7/F4，半径已取负），但**后焦距始终有限**，
  没找到"BFL→∞"的准直点；d=7.0mm 的 BFL=786mm 是**第一片**的焦点，不是整个目镜的；
- **后续把共轭解出来了**：反转系统 BFL 扫描发现物距 **8.1mm** 时 BFL=10000（准直），
  缩放后 5.386mm；验证目镜后接像面扫 1→300mm，spot **恒定 13.12µm** —— 输出确实是平行光；
- 但装进系统后**视网膜 spot 恒定 500µm**，对 t32（100–250mm）和眼距（5–30mm）都不敏感；
- 排除性诊断：口径放大到 40mm → spot 不变；入瞳 1.125→8mm → spot 变差（512→2408）；
- **根因**：① 33 面 PARAXIAL 是**贴在中间像上的场镜**，不是准直镜，真正准直的是后面那片非球面；
  把场镜换成准直目镜 = 换系统功能；② 库目镜是 F/5、入瞳 5mm 设计，我们是 F/24.9、1.125mm，
  反过来装后出射光束只有 13µm 粗，人眼没法用。
- 正确做法（超出本轮）：保留场镜作用，把库目镜放在**非球面元件的位置**，按 F/24.9 重缩放光瞳。
- 工具链已提升为 `skills/recipes/build_lib_eyepiece.py`（含准直物距自动搜索）。

**新增可复用脚本**：`skills/recipes/staged_optimize.py`（支持非球面系数变量 + 自适应加权 + flat/mtf 两种验收口径）。

## 2.1.0 — 2026-12-05（三条思路实战：修 3 个后端 bug + 更正 MTFT 结论）

### 后端 bug 修复（都是"静默失败"型）

| bug | 表现 | 修法 |
|---|---|---|
| `load()` 未转绝对路径 | 传相对路径时"加载成功"但系统为空（44 面 → 3 面，F/#=10000）| `resolve()` + `LoadFile` 返回值检查 + SURF 块数校验 |
| `save()` 未转绝对路径 | `SaveAs` 写到别处，报"未产生有效文件" | 同上 resolve |
| `checkpoint()` 目录未 resolve | 相对目录落到 OpticStudio 工作目录 | 同上 |

### 结论更正：MTFT/MTFS 的 target

**旧文档写"target 必须设 0，否则会牺牲最差视场"——实测证明写反了。**

merit = `sqrt(Σw(v−t)²/Σw)`，即 **|v − target|**。单操作数实测（v=0.122）：

| target | 0.00 | 0.10 | 0.20 | 0.33 | 0.50 | 1.00 |
|---|---:|---:|---:|---:|---:|---:|
| merit | 0.2492 | 0.1492 | **0.0492** | 0.0808 | 0.2508 | 0.7508 |

**设 target=0 会把 MTF 压向 0**。正确用法：target = 需求值（略高留余量）+ 最差视场加权。
已更正 `docs/merit_function_cookbook.md` §8.1、`docs/zos_api_notes.md` §24、`skills/gotchas.md`，
并修正 `domain/campaign.py` 的 `build_merit`（原用 0.0）。

### 新增实测知识

- `OPDX` 用 Px=Py=0 等于没约束（只采主光线）→ 必须用 `RWCE` 做全光瞳波前。
- MTFT 操作数昂贵（每个一次 FFT），24 个可达 200+ 秒/轮；主力用 RSCE/RWCE。
- 光沿 −Z 传播时球面半径取负号（同一平凸镜 R=+13.43 全丢光，R=−22 正常）。
- 不锁 EFFL 时优化器用改焦距换 MTF（实测 28→37）。
- `EFLY` 在跨 PARAXIAL/坐标折转的子区间恒为 nan，只能截断法测子组焦距。
- 插入玻璃后必须按 t/n 补偿空气间隔，否则起点离焦。

### 三条设计思路的实测结果

| 思路 | 起点 MTF@35 | 最好 MTF@35 | 结论 |
|---|---:|---:|---|
| 1（只动 34/35/36）| 0.122 | **0.23** | 未达 0.33；两片非球面在 22° 视场下能力不足 |
| 1b（+1 片球面场镜）| 0.103 | 0.185 | 未达；场镜未能补偿边缘像差 |
| 2（真实球面替换理想面 + 26-32 可动）| 0.056 | **0.3128** | 差 0.017；接近但未达 |
| 2b（+1 片球面场镜）| 0.317 | 0.3169 | 未改进 |
| 3（只动最后两片，起点已达标）| **0.4009** | 0.4009 | **已达标**（30/35/40 全 ≥0.33）；曲线非单调未能改善 |

详见案例报告 `cases/ZMX01_.../03_results/报告_三思路.md`。

## 2.0.0 — 2026-12-04（按"是否真被用过"重构：54 工具 → 28，删除 30 项死重）

### 动因

审计发现：今天 160 个案例脚本只 import 了两个包内模块（`backends.zos` 160 次、
`domain.limits` 27 次），`dispatch()` 调用 **0 次**。仓库 516KB 里真正承担过职责的约 80KB。

### 删除（30 项）

| 项 | 原因 |
|---|---|
| `domain/loop.py`（design_loop, 293 行）| 从没在真机跑通完整一轮；折转系统上每轮必回滚 |
| `domain/{spec,merit,metrics,report}.py`（1089 行）| 只服务 `design_loop` 与已删工具 |
| `tools/workflow.py`（7 工具）、`tools/merit.py`（8 工具）、`tools/_common.py` | 全部依赖上面这些 |
| `templates/case/`、`tools/new_case.py` | 零代码引用；建案例一直是手写的 |
| `examples/forms/` 10 个 .zmx、`examples/briefs/` 4 个、`run_demo.py` | 从没用于真实设计 |
| `env/`、`config/`、`skills/{zemax-design,optimize-loop,lens-review}/` | 没有任何加载机制 |
| `docs/{methodology,design_workflow,source_projects}.md`、`adr/0002` | 与 `campaign.md` 重复或无人读 |
| 6 个引用已删模块的测试 | 随模块一起删 |

### 工具层 54 → 28

只留真会用的原语：会话 9、编辑 7、测量 5、优化 4、战役 3。
删掉的都是"只包装一次后端调用"或"从没被任何路径需要"的（`playbook`、`parse_brief`、
`list_starting_points`、`capability_probe`、`select_engine`、`new_design`、`insert_surface`、
`remove_surface`、`scale_lens`、`merit_wizard`、`prune_merit`、`build_merit`、`distortion`、
`encircled_energy`、`relative_illumination`、`analyze_raw`、`design_loop`、`optimize_until`、
`review_lens`、`check_spec`、`run_gates`、`make_report` 等）。

新增 `mtf_curve`（一次读出整条曲线，判断单调性）。

### 重写文档

| 文件 | 变化 |
|---|---|
| `ARCHITECTURE.md` | 重写为**完整工作流 10 步** + 分层真实职责 + 目标实现路径 + 手段清单 + **诚实清单**（哪些是空的、为什么、怎么修）|
| `CONTRIBUTING.md` | 按新结构重写文件边界表与落位决策树 |
| `README.md` | 去掉案例内容，改为"能做什么 + 快速开始 + 工具一览 + 三条最贵教训" |

### 修复

- `diffraction_limit` 参数顺序错误（`limits.headroom` 是 `(wavelength, f_number, freq)`），
  之前会抛 `TypeError`；现已修正并透传 `measured_mtf`。
- `envelope.as_float` 增加 `optional=True`，支持"可选且缺省为 None"。
- `server.py` 冒烟清单换成仍存在的工具；`cli.py` 去掉 `playbook`/`probe` 残留。
- 工具描述被拆成多行字符串导致 `tool() got multiple values for 'tags'`，已改为单行生成。

### 规模

文件 109 → 79；仓库 796KB → 约 420KB；工具 54 → 28；测试 57 → 34（删掉的都是已删模块的）。

## 1.3.0 — 2026-12-04（新增阶段化设计战役 campaign）

### 新增能力

把"每轮先诊断成像状况、再决定换什么评价函数和放哪些变量"固化成可复用引擎：

| 文件 | 作用 |
|---|---|
| `zemax_mcp/domain/campaign.py` | 阶段推导 + 诊断 + 决策（纯函数）+ 主循环 |
| `zemax_mcp/tools/campaign.py` | 三个工具：`plan_campaign` / `diagnose_lens` / `run_campaign` |
| `skills/recipes/campaign.py` | 命令行入口，可直接跑 |
| `docs/campaign.md` | 方法论：阶段目标怎么反推、验收口径为什么单调 |
| `tests/test_campaign.py` | 21 个离线用例（决策是纯函数，不需要 Zemax）|

### 核心设计

1. **阶段目标从最终目标反推**：structure → geometry → wavefront → contrast@目标 → stretch@拉伸 → polish。
   顺序不能换，跳过任何一步都会拿到不可信的结果。
2. **每轮先诊断再决策**：诊断产出追迹是否活着、每视场点列、目标/拉伸频率 MTF、
   曲线是否单调、结构门致命项；决策是纯函数，优先级 = 可信度 > 结构 > 几何 > 波前 > MTF > 曲线形状。
3. **验收口径单调**：字典序元组 `(丢光视场数, 追迹失败, 符号错, -MTF@目标, -MTF@拉伸, 最大点列)`，
   只接受变好的解，变差立即回滚。merit 只作内部工具，不参与判断。
4. **按当前成像状况选入口**（`route()`）：已达标的设计直接跳到还差的阶段，
   不回头重优化几何/波前——实测回头重优化会把 0.4009 的 MTF 打到 0.25。

### 实测验证（真机，42 面折转系统）

- 起点 MTF@35 = 0.4009（已达标但曲线非单调）；
- campaign 正确识别"已达标"，直接进入 polish 阶段，跳过几何/波前；
- 第 1 轮优化：MTF@35 **0.4009 → 0.4096**，被接受；
- 第 2 轮优化失败 → **自动回滚**，不影响最优解；
- 结论 **PARTIAL**：目标频率达标，但曲线在 17.5–40 lp/mm 内仍非单调（最大上升 0.0595）。

### 过程中修掉的 6 个真实 bug

| bug | 后果 | 修法 |
|---|---|---|
| 平面（R=∞）给了圆锥变量 | 优化器推到 1e72，整个系统追迹崩掉 | 平面不加圆锥变量 |
| polish 阶段漏加圆锥约束 | 同上 | 约束条件补上 polish |
| 优化失败后不回滚 | 保存的是坏状态 | 失败即回滚 |
| `best` 记的是优化**前**的 checkpoint | 存的是起点不是最优 | 改成验收通过后立即落盘 |
| verdict 分支提前 `return` | 跳过保存 | 去掉提前返回 |
| 删 `return` 后 `if` 覆盖判定 | 曲线非单调也报 PASS | 改成 if/elif，PASS 必须曲线单调 |

### 同时修复

- `gates.py` 的 `ray_quality` 只在**确实传入点列数据**时检查，避免只做结构门时误报。
- `check_public.py` 把 `candidates/` 也视为 local-only（与 `.gitignore` 对齐）；
  对 local-only 文件跳过绝对路径/密钥扫描（它们永远不会上传，且 `tracked_cases()` 会拦住 `git add -f`）。
- 新增 `backends/zos.py: mtf_curve()`：一次分析读出整条 MTF 曲线，支持采样档位，
  比逐频率各开一次分析快得多。

### 已知限制

`--save` 出来的 .zmx 重新加载后数值可能变（半口径/边缘厚度自动求解会重算）。
报告里的指标是内存态、真实测过的；保存文件必须重载复核（recipe 已自动做并打印对比）。
详见 `docs/campaign.md` §9。

## 1.2.0 — 2026-12-04（质量门修复：折转系统误判 + 新增追迹有效性门）

### 修复：质量门把合法折转系统判成 38 个致命错误

**现象**：对一个正确的折转系统（10 面反射镜 + 11 面 COORDBRK，之后厚度全负）跑 
`run_gates`，返回 `passed=false, critical_count=38`。

**后果**：不只是报错——`design_loop._catastrophic()` 只要看到 `critical > 0` 就判定退化，
于是**每一轮优化都被回滚**，`design_loop` / `optimize_until` 在折转系统上完全不可用。

**根因**：厚度检查假定"正号 = 合法"。但折转系统里光沿 −Z 传播，负号才是对的。

**修法**：

- 新增 `_thickness_directions()`：按面序给出每面**期望符号**，遇到 `material == MIRROR` 翻转；
- 玻璃厚度/空气间隔改为与**逐面期望符号**比较，而不是与全局正号比较；
- `"-"`（占位符）与 `MIRROR` 不再当成玻璃元件；
- 零厚度面：COORDBRK / PARAXIAL 跳过（天生零厚度），其余降为 warning（退化面）；

**效果**：同一系统 `critical_count` 38 → **0**，`passed=true`，剩余 10 条 warning 均为真实提示。

### 新增：三个"追迹是否真的跑起来"的门

| code | 触发条件 | 为什么需要 |
|---|---|---|
| `tracing_dead` | `F/# >= 1e4` | 10000 是哨兵值，代表追迹全失败（多为玻璃目录缺失）|
| `merit_invalid` | `merit >= 1e8` | 9e9 是错误哨兵，代表评价函数有非法项 |
| `ray_quality`（增强）| 部分视场 `rms_um == 0` | 0 不是"像质完美"，是**没有光线到达像面** |

另外 `ray_quality` 只在**确实传入了测量数据**时才检查，避免只做结构门时误报。

### 新增测试

`tests/test_gates_folded.py`（6 个用例）锁住以上行为：

- 反射镜之后符号翻转；
- 合法折转系统不报 critical；
- 折转之后写成正厚度**必须**被报出来（这正是上一版真实发生的错误）；
- 三个新门的触发与不触发。

测试总数 30 → **36**。

## 1.1.1 — 2026-12-04（使用审计：清死代码 + 明确三层定位）

### 审计结论（诚实版）

对 160 个案例脚本（约 40 万字符）做调用统计，结果：

| 层 | 是否被案例代码使用 | 说明 |
|---|---|---|
| `backends/zos.py` | **是**，23/44 个公开方法 | 案例直接持有 `ZosBackend` 对象 |
| `domain/limits.py` | **是**（`diffraction_mtf`）| 算衍射上限 |
| `tools/`（51 个工具）| **否**，0 次 `dispatch()` | 全部走 backend，未经过工具层 |
| `domain/{spec,merit,metrics,gates,loop,report}` | **否** | 只被工具层调用，工具层没用则也没用 |

**这不是"写了没用"，而是分工没写清**：真实迭代需要逐轮回滚、厚度符号复核、评价函数重建，
高层 `design_loop` 封装不了，所以案例脚本直接下到 backend。
已在 `ARCHITECTURE.md` §7 写明三层定位与代价。

### 清理的死代码（4 处，均已确认零调用）

| 位置 | 内容 | 判定依据 |
|---|---|---|
| `backends/zos.py` | `rms_spot_radii()` | 完整实现但从未暴露为工具、也未被 domain 调用；与 `spot()` 功能重叠 |
| `backends/zos.py` | `enum_values()` | `enum_members()` 的别名，零调用 |
| `envelope.py` | `never_raise()` 装饰器 | 从未使用；`dispatch()` 内部已用 try/except 兜底，功能重复 |
| `tools/_common.py` | `measured_for()` | `domain.metrics.measure` 的薄包装，零调用 |

同时修正文档：ARCHITECTURE / CONTRIBUTING 里把 `never-raise` 说成"装饰器"，
实际是 `dispatch()` 的内联行为，措辞已改。

### 保留但确认在用

- `base.py:default_name` —— `tools/session.py:87` 读取
- `domain/spec.py:ready` —— `tools/workflow.py:35` 读取
- `backends/zos.py:is_open` —— `open()` 内部判断

## 1.1.0 — 2026-12-04（项目整理：职责归位 + 错误修正）

### 结构性调整

- **`CONTRIBUTING.md` 重写为「文件职责与边界」规范**：逐个文件写清放什么、不放什么，
  并给出「新增内容该放哪」的决策树。原来的贡献流程说明并入该文件第 8 节。
- **README 移除具体案例内容**：删除 ZMX01 的指标表、结论段、前后对比；
  README 只保留定位、概览、目录地图、工具清单、许可证。案例一律留在 `cases/`（不入库）。

### 错误修正

- **`docs/tools.md` 中文乱码**：生成时控制台按 GBK 解码导致整页乱码。改为脚本内
  `encoding="utf-8"` 重新生成，并注明「自动生成、不要手改」。
- **`skills/recipes/README.md` 列了不存在的脚本** `baseline_metrics.py`：已删除该行。
- **`verify.py` 的 `--tests` 参数未注册**：`quick(with_tests=...)` 永远拿不到 True。已补 argparse 参数。
- **文档内失效路径**：`recipes/diff_prescription.py` → `skills/recipes/…`；`gates.py` → `zemax_mcp/domain/gates.py`；
  `run_optimize.py` → `templates/case/02_code/…`；`vendor/` 下两处路径补全前缀。
- **`docs/verification.md` 中英混排**：`基线 and 结果` → `基线与结果`。

### 新增中性知识（本轮实测）

| 内容 | 落在 |
|---|---|
| 玻璃目录缺失 → F/#=10000、追迹静默失败 | `docs/zos_api_notes.md` §18、`docs/troubleshooting.md` C8 |
| PARAXIAL 理想面不能直接换真实镜片（口径放大无效）| §19、C11 |
| EFLY 结构不合法时返回 nan 且不报错；改用截断法测子组焦距 | §20 |
| 评价函数单元格 DataType 可能是 String | §21 |
| MTFT/MTFS 的 Param2：0=多色、1=主波长 | §22、`merit_function_cookbook.md` §8 |
| MTFT 做 merit 时 target 必须为 0，否则牺牲最差视场 | `merit_function_cookbook.md` §8.1、C12 |
| RSCE 优化 + MTF 验收 → MTF 跳动（两者脱钩）| §8.3 |
| 优化前 30 秒四项自检（F#/有光线/nan/merit<1e8）| `docs/verification.md` §4b |

### 案例状态说明

- 本轮 Zemax 设计探索（替换理想目镜为真实镜片、30° 视场、MTF@35 目标）**未达成最终目标**，
  所有中间结论、失败尝试、结构文件留在 `cases/ZMX01_…/`（本地，不入库）。
  已达成且可复用的部分（`asph2_o5.zmx`：MTF@30/35/40 最低 0.4252/0.4009/0.4091）仅作为本地记录，
  **不写入 README 或 docs**——那属于具体案例，不属于中性项目内容。

## 1.0.4 — 2026-12-04

- 目标提高到 MTF@35 lp/mm 全视场 ≥0.33，**未达成**：最好 0.3086（5/6 视场已过，仅 22° 差 0.021）。
- 同期 30 lp/mm 提升到最低 0.3928（全部 ≥0.33），优于上一版 0.3514。
- 查明 MTFT/MTFS 的 Param2：0=多色、1=主波长；此前用单色优化导致验收偏乐观。
- 尝试并排除：厚度下限 0.5 mm、圆锥 |k|≤8、每轮重对焦、Hammer、多色 OPDX、边缘加权 12 倍、放开 34 面、改变 EFLY。
- 结论：26–32 面内实际只有 2 片真实玻璃 + 1 片 nd=1 平板，自由度不足以把 22° 视场场曲压到 0.33。

## 1.0.3 — 2026-12-04

- **修复严重几何错误**：上一版把 27/32 面厚度优化成正值。系统在 10 面反射镜 + 11 面 COORDBRK 之后
  光沿 −Z 传播，26..32 厚度必须为负；正厚度等于光路折回，物理不成立。该版本已作废删除。
- 实测确认 `MXCT/MNCT` 比较的是**有符号厚度**，因此用 `MXCT target=−3` 可强制负厚度。
- 优化脚本加入：每面 `MXCT=−3`、`MNCT=−190` 边界 + 每轮厚度符号复核 + 不合格立即回滚。
- 重新优化结果：MTF@30 最低 0.3514（12 条全部 ≥0.33），EFLY=200.00，厚度全部为负，结构 diff PASS。
- 文档补充"折转系统厚度符号"的坑与验证方法。

## 1.0.2 — 2026-12-04

- 修正波前向导的实际用法：只保留 OPDX/OPDY/RWCE，删除向导生成的假厚度约束；EFLY 作为硬约束加入。
- 修正 EFLY 读取：先 CalculateMeritFunction，并按类型与面号精确筛选，避免把 EFFL 混入。
- 案例 ZMX01 最终按 MTF@30、六视场切/弧全部≥0.33 验收通过：最低 0.3657，EFLY=199.99999。
- 最终 zmx 由原文件仅替换 26..32 面块重建，结构 diff PASS。

## 1.0.1 — 2026-12-04

- 新增 `diffraction_limit` 工具与 `domain/limits.py`：优化前先检查判据是否超过衍射上限。
- 新增受控 `vendor/`：optical-design（MIT）与 optivibe（Apache-2.0）的零依赖、已验证代码，各带来源与测试。
- 新增 `docs/source_projects.md`：逐项说明下载的 16+ 个项目哪些收录、哪些只借鉴、哪些不适用。
- 修复 `verify.py --quick` 在 Windows 下 spawn pytest 触发 .NET 冲突的问题。
- 修正 README 工具名/数量，`docs/tools.md` 改为从注册表实际输出生成。
- 新增 6 个衍射极限与 vendor 回归测试（30 passed）。
- 案例 ZMX01 新判据更新为 MTF@45 lp/mm ≥0.33；复测并记录物理可行性约束。

## 1.0.0 — 2026-12

首个"跑通过真机"的完整版本。相对早期草稿的变化：

### 新增

- 完整的方法论文档 `docs/methodology.md`（需求→判据→变量→评价函数→验收→复现）。
- 操作数手册 `docs/merit_function_cookbook.md`（含 `EFLY` 面区间参数的实测口径）。
- 验收标准 `docs/verification.md`（三层证据、假成功识别、交付检查表）。
- 技能卡 `skills/zemax-design`、`skills/optimize-loop`、`skills/lens-review`。
- 可运行配方 `skills/recipes/`：连接/基线/变量/对焦扫描/结构 diff。
- 案例模板 `templates/case/` + `tools/new_case.py`。
- 发布卫生检查 `tools/check_public.py`（个人路径/私有文件/密钥/大文件）。
- 环境自检 `env/_smoke_env.py`。
- 离线测试 4 组（模板、骨架、结构 diff、卫生检查）。

### 修复 / 修正

- **Zemax 路径必须 ASCII**：中文目录下 DLS 会卡死（进程存活但无进展、引擎消失）。
  案例目录统一改为 `01_input / 02_code / 03_results`。
- **pythonnet 沙箱限制**：受限沙箱里 `OpenProcess` 被拒，pythonnet 起不来。
  文档与自检都加了明确提示。
- **结构 diff 的假差异**：Zemax 保存会重写为 UTF-16LE、重排数字、自动重算半口径。
  `diff_prescription.py` 改为语义比较（数值容差 + 头部前缀比较 + 忽略非序列默认项）。
- **"先跑飞再钳制"的教训**：DLS 跑出不可制造厚度后硬钳制会让解崩掉（merit 0.05→8，
  MTF 归零）。改为"操作数约束 + 只在小幅度时钳制"。
- **强敏感系统对焦**：目镜/望远系统物方移动 5 mm 就能让 MTF 归零；对焦必须放外层循环。

### 已知限制

- 公差分析尚未提供工具（TDE 枚举已可查，但没有封装）。
- 非序列模式、多配置（zoom 多状态）未提供高层工具。
- `RelativeIllumination` 在本机某些设置下返回空序列 → 标 `INDETERMINATE`。
