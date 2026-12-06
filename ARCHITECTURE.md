# 架构：一个完整的 Zemax 设计优化工作流

> 这份文件回答四个问题：**流程是什么、每步怎么判、有哪些手段、哪些是空的。**
> 操作数细节见 `docs/merit-operands-guide.md`，API 坑位见 `docs/zos_api_notes.md`，
> 阶段方法论见 `docs/design-methodology.md`，文件边界见 `CONTRIBUTING.md`。
> 目标架构（brief / 账本 / 两档回路 / 结构执行器）见
> `docs/superpowers/specs/2026-12-06-agent-design-loop-architecture.md`，尚未实施。

---

## 1. 完整工作流（11 步）

每一步都写明：**做什么 / 用什么 / 通过判据 / 不通过怎么办**。
跳步会得到不可信的结果——这是实测代价换来的顺序。

| # | 步骤 | 用什么 | 通过判据 | 不通过怎么办 |
|---|---|---|---|---|
| 1 | **确认环境** | `python verify.py`、`list_backends` | 引擎可达、工具契约通过 | 见 `docs/troubleshooting.md` A 段 |
| 2 | **写 brief（判据）** | `draft_brief` / `check_brief` | 每个指标有数值 + 口径，授权面已列 | 口径含糊 → 先测基线再定 |
| 3 | **算可行性** | `feasibility` | `feasible=true`（目标 ≤ 衍射上限、结构可达）| **停止**，改孔径/波段/目标（G1 门）|
| 4 | **读结构** | `describe_lens`、`first_order` | F# 不是 10000、面数/视场/波长正常 | F#=10000 → 查玻璃目录（见 §5.1）|
| 5 | **测基线** | `spot`、`mtf`、`wavefront` | 每个视场 `rms_um > 0` | 有 0 → 修结构，不要优化 |
| 6 | **体检** | `diagnose` | 结构门无 critical、系数不失控、曲线形状已知 | 有 critical → 按 `critical_findings` 修 |
| 7 | **定变量** | `set_variables`（面区间×字段）| 只在 `authority.continuous` 内 | 越界 → G3 拒绝 |
| 8 | **搭 merit + 体检** | `clear_merit`/`add_operand`/`check_merit`（或 `apply_merit_recipe`）| `check_merit` 无 critical | 有 critical → 按 `fix` 修（G2 门）|
| 9 | **优化** | `optimize` / `hammer` | 前置 G1/G2 通过 | 被拒 → 回到第 3/8 步 |
| 10 | **独立验收 + 账本** | `evaluate_round` | accepted（G5–G9），best 更新 | 被拒 → `rollback` 到账本节点 |
| 11 | **结构验证 + 归档** | `diff_prescription` | 只改了授权面 | 改了别处 → 重做 |

> 第 7–9 步**没有引擎替你跑**。评价函数必须由 agent 逐项 `add_operand` 写出来：
> 曾经有一层领域代码替 agent 拼评价函数，结果是 1199 个 `OPDX` 操作数把 merit 撑爆，
> 而 agent 看不见自己被塞了什么。

---

## 2. 分层：每层的真实职责

```
  入口层   server.py (MCP stdio) / cli.py (命令行) / Python API
              ↓  全部只调 dispatch(name, params)
  工具层   tools/{brief,session,edit,merit,merit_check,recipes,variables,measure,optimize,ledger,structure,scan,diff,diagnose}.py   55 个工具
              ↓  参数校验 + 统一信封 + 回读校验 + 质量门（_gate.py）
  领域层   domain/{brief,feasibility,acceptance,limits,gates,diagnose,state,merit,variables,ledger,loop,moves,diff,recipes}.py + knowledge/
              ↓  纯逻辑，不 import ZOSAPI，可离线单测
  后端层   backends/zos.py（唯一 import ZOSAPI 的地方）+ base.py
              ↓
  引擎     OpticStudio
```

| 层 | 文件 | 行数 | 真实职责 |
|---|---|---:|---|
| 后端 | `backends/zos.py` | 1358 | 消化全部 ZOS-API 差异与坑（含截断法/改面型/子组焦距）|
| 后端 | `backends/base.py` | 91 | 协议 + 注册表 |
| 领域 | `domain/limits.py` | 72 | 衍射上限（判"还能不能优化"）|
| 领域 | `domain/gates.py` | 252 | 结构/数值体检（4 类哨兵 + 符号约定）|
| 领域 | `domain/diagnose.py` | 280 | 事实型诊断：只报测量到的状态，不给建议 |
| 领域 | `domain/state.py` | 71 | 内存快照 / 回滚（R/T/K + PARM1-8）|
| 工具 | `tools/*` | 1705 | 55 个工具：给 agent / MCP 客户端的稳定契约 |
| 入口 | `server.py` `cli.py` | 297 | MCP / CLI 适配 |

**为什么诊断必须"只报事实"**：一旦诊断里混进"下一步该做什么"，调用方就会照着做，
而建议本身无法被验收口径检验。决策权在 agent + 判据，不在诊断函数。

---

## 3. 优化目标怎么一步步实现

以"全视场 MTF@35 ≥ 0.33"为例，阶段阶梯是**方法论**（`docs/design-methodology.md` §2），
由 agent 逐步推进，不是引擎自动路由：

```
最终目标  MTF@35 全视场 ≥ 0.33
   │
   ├─ structure   追迹活着、符号对、每视场有光线     ← 不可信就别往下走
   │              判据: rms_um>0 全部, F#<1e4, 无 critical
   │
   ├─ geometry    点列 < 3×目标                      ← 几何先收敛
   │              评价函数: RSCE(多色, 全视场)  变量: 曲率
   │
   ├─ wavefront   点列 < 目标                        ← 波前项此时才有意义
   │              评价函数: RWCE（全光瞳）      变量: +厚度
   │
   ├─ contrast@35 MTF@35 全视场 ≥ 0.33               ← 目标频率
   │              评价函数: MTFT/MTFS target=期望值  变量: +圆锥
   │
   ├─ stretch@40  MTF@40 全视场 ≥ 0.33               ← 拉伸频率（有就更好）
   │
   └─ polish      曲线在验收频段单调不升             ← 残留像差的签名
                  评价函数: 频率阶梯(高端重权)
```

**三条铁律**：

1. **merit 下降不算成功**，验收指标变好才算。验收口径是字典序元组：
   `(丢光视场数, 追迹失败, 符号错, -MTF@目标, -MTF@拉伸, 最大点列)`
2. **丢光视场时任何 merit 都不可信**，先修结构。`rms_um == 0` 不是"像质完美"。
3. **目标超过衍射上限就停**。F/24.96 在 45 lp/mm 的上限是 0.287，要求 0.33 物理不可达。

---

## 4. 手段清单：按"能解决什么问题"组织

### 4.1 判断该不该优化

| 手段 | 文件 | 解决什么 |
|---|---|---|
| 衍射上限 | `domain/limits.py`、`diffraction_limit` | 目标是否物理可达 |
| 结构体检 | `domain/gates.py` | 面数/孔径/视场/光阑/厚度符号是否成立 |
| 数值体检 | `domain/diagnose.py: sanity_check` | 优化器有没有把参数推到无意义量级 |

### 4.2 让优化器真的在改进

| 手段 | 关键点 | 踩过的坑 |
|---|---|---|
| 评价函数选型 | 几何→波前→MTF 分级 | 用 RSCE 优化、MTF 验收 → 指标跳动 |
| `MTFT/MTFS` 做 merit | **target 是期望值，不是 0** | 设 0 会把 MTF 压向 0 |
| `Param2` | 0=多色（与验收一致）| 用 1 会乐观约 0.03 |
| 视场加权 | 边缘视场加重（1.0→4.0）| 等权时优化器只照顾中间视场 |
| 变量分级 | 曲率→厚度→圆锥 | 一次全开会互相打架 |
| 符号约束 | `MXCT/MNCT` 按**有符号**厚度 | 折转系统正厚度 = 光路折回 |
| 全光瞳波前 | 用 `RWCE` 而不是 `OPDX` | `OPDX` 用 Px=Py=0 只约束主光线 |

### 4.3 跳出局部极小

| 手段 | 何时用 |
|---|---|
| 对焦扫描 | 全视场 MTF 一起归零（多半是离焦）|
| Hammer | 连续多轮 merit 不再下降 |
| 换起点 | 改结构（加片/换玻璃/移光阑）后重跑 |
| 放开约束 | 确认当前解贴着某个边界（看 `sanity_check` 与结构 diff）|

### 4.4 验证

| 手段 | 文件 | 证明什么 |
|---|---|---|
| 结构 diff | `diff_prescription` | 只改了授权面 |
| 独立复测 | 重新 `load_design` 再 `diagnose` | 数字不是内存态幻觉 |
| 单调性 | `mtf_curve` / `diagnose.curve_monotonic` | 曲线不是采样噪声 |
| 内存回滚 | `domain/state.py` | probe 档每轮回滚不落盘（求解标志往返会漂）|

---

## 5. 诚实清单：哪些是空的、为什么、怎么修

### 5.1 已经从没跑过变成真用过的

| 项 | 之前 | 现在 |
|---|---|---|
| 玻璃目录缺失 | 表现为 F#=10000，查了很久 | `gates.tracing_dead` 自动报 |
| 视场丢光 | 表现为 merit=9e9，查了很久 | `gates.ray_quality` 报出具体视场号 |
| merit 非法 | 同上 | `gates.merit_invalid` 报 |
| 折转系统符号 | 质量门误判 38 个 critical | 逐面符号判定，0 误判 |

### 5.2 保存文件的求解语义（2026-12-06 复核）

**历史现象**：内存里 F/#=10.65、spot=38.7µm；`save_design` 的文件重新打开变成 F/#=10.15、spot=53µm。
原因是 Zemax 的半口径/边缘厚度是自动求解，`LoadFile` 时会重算。

**复核结论（2026-12-06）**：在 cooke 与 ZMX01 折转系统上 save→reload，spot/EFL/F#/变量数均与内存态一致，
此前的漂移未复现（可能是早期版本或特定半口径 solve 设置所致）。因此删掉了未被调用、
且"保存前冻结"会破坏 resume（变量被固化成 fixed）的 `freeze_solves`。

**建议**：保存后仍按 `save_design` 的提示重新加载复核；若个别系统确见漂移，
在 OpticStudio 里把半口径 solve 改 Fixed 再存——不在工具层自动冻结。

### 5.2b 已修：三个"静默失败"型后端 bug（2026-12-05）

| bug | 表现 | 修法 |
|---|---|---|
| `load()` 未转绝对路径 | 传相对路径时"加载成功"但系统为空：44 面的文件读进来只有 3 面、F/#=10000 | `resolve()` + 检查 `LoadFile` 返回值 + 校验 SURF 块数 |
| `save()` 未转绝对路径 | `SaveAs` 写到别处，Python 侧报"未产生有效文件" | 同上 resolve |
| `checkpoint()` 目录未 resolve | 快照落到 OpticStudio 工作目录 | 同上 |

这三个都属于"不报错但结果全错"，是最难查的一类。修完后 `load()` 会显式校验面数，
加载不完整直接抛错，不再让空系统继续往下跑。

### 5.3 已补齐：工具层曾缺"真正跑通的方法"需要的能力（P1/P5）

`skills/recipes/staged_optimize.py` 曾是真机把 MTF@35 从 0.0103 做到 0.3130 的唯一方法，
它需要四样工具层没有的能力。现已全部补进工具层，脚本已删除：

| 能力 | 现状 |
|---|---|
| 非球面 PARM1-8 作变量 | ✅ `set_solve`/`set_variables` 支持 `parm1..8`（LDE 列 12..19）|
| 面区间 × 字段批量设变量 | ✅ `set_variables`（面区间 × 字段 × variable/fixed，带 G3 授权门）|
| 带非球面系数的状态快照 | ✅ `capture_state`/`restore_state` 覆盖 R/T/K + PARM1-8 |
| 非球面/圆锥的数值体检阈值 | ✅ `sanity_check` 同时查圆锥与非球面系数（PARM > 1e3）|

配方本身（三阶段 merit + maximin 加权）也已进 `domain/recipes.py` + `apply_merit_recipe`。
详见 spec §6.4、§6.7。

### 5.4 已删除的块（原因）

| 删除项 | 原因 |
|---|---|
| `domain/loop.py`（design_loop）| 从没在真机跑通完整一轮；折转系统上必回滚 |
| `domain/{spec,merit,metrics,report}.py` | 只服务 `design_loop` 与已删工具 |
| `tools/workflow.py`（7 个）| 全部依赖上面这些 |
| `tools/merit.py`（8 个）| 只有 `add_operand`/`list_operands` 被间接用过，其余是向导包装 |
| `templates/case/` + `tools/new_case.py` | 零代码引用；建案例一直是手写的 |
| `examples/forms/` 10 个 .zmx | 从没用于真实设计；只留 cooke-triplet 给 `verify --live` |
| `env/`、`config/`、`skills/*/SKILL.md` | 没有任何加载机制，纯装饰 |
| `docs/{methodology,design_workflow,source_projects}.md` | 与 `design-methodology.md` 重复，或无人读 |
| **2026-12-06**：6 个工具（`restore_checkpoint` `merit_value` `preflight` `set_all_variables` `plan_campaign` `diagnose_lens`）| 前四个与别的工具是同一个后端调用或与授权面冲突；后两个是写死的阶段教条 |
| **2026-12-06**：`domain/campaign.py`（1013 行）+ `tools/campaign.py` + `skills/recipes/campaign.py` + `tests/test_campaign.py` | 评价函数由领域代码代写，agent 看不见自己被塞了什么；诊断混进了建议 |
| **2026-12-06**：后端 11 个方法（`wizard` `new` `scale` `prune_merit` `set_all_radii_variable` `set_all_thicknesses_variable` `distortion` `encircled_energy` `relative_illumination` `analyze_raw` 及 wizard 枚举表）| 全仓库零调用者（`grep` 证据）；其中 `wizard`/`prune_merit` 还是 merit 失控的来源 |
| **2026-12-06**：`docs/tools.md` | 声称自动生成但没有生成器，且列着已删工具；`cli list` / `describe_tool` 从注册表直接读 |

---

## 6. 数据流（一轮优化）

```
  .zmx ──load_design──► 内存系统
                          │
                          ├─ describe ──► gates.run_gates ──► critical?  ──是──► 停，修结构
                          ├─ first_order ──► F# 哨兵?      ──是──► 停，查玻璃目录
                          ├─ mtf_curve ──► 目标/拉伸 MTF + 单调性
                          └─ spot ──► 每视场 rms ──► 有 0? ──是──► 停，修结构
                          │
                          ▼
     ┌───── 每一轮（阶段由 agent 选）────────────────┐
     │ checkpoint（记住本轮起点）                     │
     │ clear_merit + add_operand（逐项，符号感知）     │
     │ set_solve（逐面逐字段，只在授权面内）           │
     │ optimize（DLS）                               │
     │ diagnose → 验收口径变好? ──否──► load_design 回滚 │
     │            │是                                │
     │            ▼                                   │
     │        更新 best，继续下一阶段                  │
     └────────────────────────────────────────────────┘
                          │
                          ▼
     重载保存文件复核 ──► 结构 diff ──► 报告
```

---

## 7. 扩展点

| 想加 | 加在哪 | 约束 |
|---|---|---|
| 新分析（畸变/照度/包围能量）| `backends/zos.py` + `tools/measure.py` | 后端返回 `value_basis` |
| 新评价函数策略 | 不加在代码里——由 agent 用 `add_operand` 写 | 必须符号感知、约束只加授权面 |
| 新诊断字段 | `domain/diagnose.py` + 离线测试 | 只能是测量事实，不能是建议 |
| 新后端 | `backends/` 实现协议 + 注册 | 必须是真引擎，不做近似 |
| 新案例 | `cases/<名>/`（不入库）| 可复用经验要提炼回 `docs/` 或 `docs/pitfalls.md` |

**硬约束**：`domain/` 与 `tools/` 里出现 `import clr` 或 `ZOSAPI` 视为违规。
