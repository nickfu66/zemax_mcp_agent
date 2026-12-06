# 设计：agent 驱动的 Zemax 设计回路架构

日期：2026-12-06
状态：待评审
范围：`zemax_mcp_agent` 的架构重构与工具面重整

---

## 1. 目标与范围

### 1.1 要支持的工作方式

使用者（光学工程师）给出**一个镜头 + 一个目标**，或**只给目标**；使用者只提供方向与思路，
agent 负责具体手段：**不断修改评价函数、增添镜片、修改玻璃、改变镜面**，并**根据每一轮的
测量结果决定下一步怎么改**，直到目标达成或证明不可达。

### 1.2 三条已确认的边界

| 边界 | 决定 |
|---|---|
| 权限 | 连续量（曲率/厚度/圆锥/非球面系数/评价函数/变量集）agent 全自动；结构量（加片/删片/换玻璃/改面型/移光阑）必须先在对话里提案、获批后执行 |
| 判据载体 | agent 从自然语言起草 `brief`，使用者确认一次后即为唯一真相；之后可修订，但修订必须留痕 |
| 提案通道 | 每次都在对话里提案，不做持久化提案库与审批状态机 |

### 1.3 不在范围内

- 多策略插件接口、并行分支账本、自动化结构搜索（等动作集稳定后再议）
- 玻璃数据库（不引入厂商 `.agf`；玻璃属性从 OpticStudio 已加载目录查询）
- 公差分析（`vendor/optivibe/mc_stats.py` 保留但本期不接入回路）

---

## 2. 诊断摘要：为什么现在做不到

以下每条都有实测证据（案例 `cases/ZMX01_eyepiece_zoom60D_EFL200_MTF`）。

| # | 断裂点 | 证据 |
|---|---|---|
| D1 | 起点是尖锐局部最优，局部优化必然失败 | 思路1 穷举单变量/二维网格/三种评价函数×23 变量/纯最差视场评价函数，merit 降 82% 而最差视场 0.122→0.115 |
| D2 | 第一次优化就毁了设计并被存盘 | merit 7.1579→1.0382（降 7 倍），但 EFLY 141.6→132.7、MTF@50 六视场全归 0、spot 12.9→168.9 µm；厚度被硬钳位（27 面想要 −92.03 被钳到 −10.0） |
| D3 | 评价函数从根上错 | 1199 个 OPDX（波前向导产物）+ 1 个权重 1.0 的 EFLY，EFL 约束权重占比约 0.03%；后来生效的配方是 EFLY 权重 1000 + 每面 MXCT=−3/MNCT=−190 |
| D4 | 目标在给定结构下不可达，且口径被中途换掉 | `EFLY(26,32)` 跨 PARAXIAL/坐标折转返回 nan，无法用子组焦距做约束，需截断法；最终判定 PARTIAL，报告结尾让使用者选"放弃 EFL=200"或"改用等物方分辨率验收" |
| D5 | 真正有效的动作全在工具层之外 | 换掉 PARAXIAL 为真实 N-SF6（−Z 半径取负）、二维扫描 R×t 找起点、插零光焦度场镜并按 t/n 补偿空气间隔、平板改真实曲面 + 非球面 PARM1-6 |
| D6 | 回路延迟不可承受 | 1199 操作数 → 165 s/轮；每个新脚本重连 + 加载 18 s |
| D7 | 回路没有出口 | `decide()` 只有 continue/advance，没有"这一类动作没得试了"，agent 在同一死胡同里穷举 |
| D8 | 结构 diff 工具不可用 | 存盘文件是 UTF-16LE 且头部被重写（`VERS 181119`/`MODE SEQ`/`LANG 2`，原文件 `VERS 160720`），脚本按 latin1 逐行 diff 报 449 个假违规 |
| D9 | 环境坑每个脚本重踩 | GBK 控制台 `UnicodeEncodeError`；中文路径使 Zemax 失败；长任务只能 `tasklist` 轮询 |
| D10 | 返回结构靠猜 | 探针脚本撞 `KeyError: 'surface_count'`、`AttributeError: 'ILDERow' object has no attribute 'SurfaceType'`，只能 `print(KEYS)` 反推 |
| D11 | 知识在散文里且自相矛盾 | 同一事实四个版本（MTFT target 到底 0 还是期望值），`operand_schema` 不返回失效条件 |

---

## 3. 分层架构

```
入口层   server.py (MCP stdio, instructions=回路契约) / cli.py
           ↓  全部只调 dispatch(name, params)
工具层   tools/{env,brief,measure,diagnose,move,merit,optimize,accept,ledger,verify}.py
           ↓  参数校验 + 统一信封 + 回读校验 + 门（拒绝逻辑集中在 _gate.py）
领域层   domain/{brief,feasibility,gates,acceptance,recipes,moves,loop,ledger,diff,limits,campaign}.py
           ↓  纯逻辑，不 import ZOSAPI，可离线单测
知识层   knowledge/{operands.yaml, glass_rules.yaml, recipes/*.yaml}
           ↓  数据；被 domain 与 tools 读；docs 对应章节从它生成
后端层   backends/zos.py（唯一 import ZOSAPI 的地方）+ base.py
           ↓
引擎     OpticStudio
```

**新增的是"知识层"**。它是本次重构唯一的结构性新增层：把 `skills/gotchas.md` 与
`docs/merit_function_cookbook.md` 里机器可判定的部分变成数据，由工具直接返回。
一条事实只有一个家，`docs/` 的对应章节从数据生成，矛盾随之消失。

硬约束不变：`domain/` 与 `tools/` 里出现 `import clr` 或 `ZOSAPI` 视为违规。

---

## 4. 回路（核心）

```
brief ──feasibility──► 可达？ ──否──► 报告"需要加片/换玻璃/放宽哪一条"，停
  │是
  ▼
resume  恢复到 best 节点（.zmx + solve 标志 + merit 配方 + 变量集）
  │
  ▼
┌─ 一轮 ─────────────────────────────────────────────────┐
│ 1. diagnose()        事实：丢光视场 / nan 操作数 / 撞边界厚度 /│
│                      最差视场及切弧向 / 曲线单调性 / 变量数    │
│ 2. 选动作类          continuous / surface_type / glass /   │
│                      element / start_search                │
│ 3. 应用动作          move 工具（含补偿与 old→new 面号映射）  │
│ 4. 应用 merit 配方   apply_merit_recipe + check_merit 门   │
│ 5. optimize(probe)   快（≤20 s）                           │
│ 6. 看诊断事实        明显变差 → rollback，换动作             │
│ 7. evaluate_round(accept)  独立测量 + 重载复核 + 结构 diff   │
│      ├─ 变好 → 写入 best（账本记一条）                      │
│      └─ 没变好 → rollback                                  │
│ 8. 动作类计数        同类连续 N 轮无改善 →                   │
│                      move_class_exhausted → 必须走结构提案   │
└──────────────────────────────────────────────────────────┘
```

### 4.1 两档回路

| 档 | 用途 | 约束 | 能否写 best |
|---|---|---|---|
| probe | 根据结果决定下一步 | 操作数 ≤ 60、cycle ≤ 1、超时 ≤ 20 s | **否** |
| accept | 决定这一轮是否成为 best | 操作数 > 200 告警；完整口径、独立测量、**落盘后重载复测**、结构 diff | 是 |

D2 的直接对策：probe 档的数字永远不参与验收。本案第一轮"merit 7.16→1.04"就是被
当成进展的。

accept 档必须包含"落盘后重载复测"：Zemax 的半口径/边缘厚度是自动求解，`LoadFile`
时会重算，存盘再读数值会变（已知问题，见 `ARCHITECTURE.md` §5.2）。若重载后不达标，
该节点不得成为 best——否则 best 会是一个"存盘即失效"的设计。

### 4.2 回路的三条硬规则

1. **probe 档永不写 best**（G5）。
2. **gates 只报事实，不报建议**。现有 `gates.py` 的 fix 提示有的指向不存在的工具、
   有的建议是错的。诊断给"哪个视场丢光 / 哪个操作数 nan / 哪个厚度撞边界 / 最差视场
   是哪个、切向还是弧向"，动作由 agent 选。
3. **跨进程可恢复**。`resume` 必须恢复 solve 标志 + merit 配方 + 变量集，
   现有 `restore_state` 只恢复半径/厚度/圆锥——这是 40 个一次性脚本的由来。

### 4.3 回路的出口

账本记录每一轮用的动作类。当同一类连续 N 轮（默认 3）`acceptance` 无改善，
`diagnose` 返回 `move_class_exhausted` 并列出尚未尝试的类。此时 agent 必须走
结构提案路径（对话内批准），不得在同一类里继续打转。

D7 的直接对策：思路 1 穷举四种做法全部无改善时，正确动作是"连续量已耗尽 →
提案换掉 PARAXIAL / 加场镜"。

---

## 5. 门：禁令从散文变成强制拒绝

`开工指令.md` 的 7 条禁令全部改成工具层硬拒绝，另加 3 条本案暴露的门。

| 门 | 位置 | 拒绝条件 | 对应 |
|---|---|---|---|
| G1 可行性 | `optimize` 前置 | brief 未过 `feasibility` | 禁令1 |
| G2 merit 体检 | `optimize` 前置 | `check_merit` 有 critical | D3 |
| G3 授权面 | `set_variables` / move 工具 | 越出 `brief.authority`：连续量的**面号**越界或**字段种类**越界（如未授权面给 `parm1..8`）；结构量不在 `authority.structure` 清单内 | 禁令5 |
| G4 平面禁 conic | `set_solve` | 平面（R=inf）给 conic 变量 | gotchas |
| G5 probe 不成 best | `evaluate_round` | `tier=probe` | D2 |
| G6 独立测量 | `evaluate_round` | 不得用 merit 判定 | 禁令2 |
| G7 丢光 | `evaluate_round` | 任一视场 `rms==0` | 禁令3 |
| G8 全视场 | `evaluate_round` | 用最差视场判定 | 禁令4 |
| G9 结构 diff | `evaluate_round` | 越出授权面 | 禁令5 |
| G10 追迹死亡 | `optimize` / `check_merit` | F#≥1e4 或 merit≥1e8 | 开工指令第3步 |

拒绝逻辑集中在 `tools/_gate.py`，不散落在各工具里。G6/G7/G8/G9 由 `evaluate_round`
自己执行测量与判定，agent 无法伪造。

---

## 6. 工具清单（51 个，按回路阶段分组）

### 6.1 现有 35 个工具逐个审计

审计方法：读 `zemax_mcp/tools/*.py` 全部实现 + `backends/zos.py` 全部公开方法 + 全仓
grep 每个后端方法的调用点（含 `skills/recipes/` 与 `cases/`）。判定依据三条：
(1) agent 通过 MCP 能不能用到；(2) 有没有第二个工具做同一件事；(3) 它表达的能力
是否被"真正跑通的方法"需要。

**不动（15）**

| 工具 | 它干什么 | 为什么留 |
|---|---|---|
| `list_backends` | 列出后端并**实际连接**确认可达性 | D9：环境问题要能自证，不能靠猜 |
| `load_design` | 载入 + 自动 `UpdateStatus` | 一切的前提 |
| `save_design` | 另存 | 落盘 |
| `describe_lens` | 逐面类型/半径/厚度/材料/圆锥/半口径/求解 + 视场/波长/孔径/光阑 | 改任何东西前必读 |
| `first_order` | EFL/F#/后焦/入瞳 | F#≥10000 是玻璃目录缺失的信号 |
| `add_material_catalogs` | 加载玻璃目录 | 本次新增；不加载则追迹静默全失败 |
| `list_enum_members` | 查本机枚举成员 | 枚举名随版本改，不能抄文档 |
| `set_surface` | 改单面字段 + 回读校验 | 连续量动作的基本单位 |
| `clear_merit` `add_operand` `remove_operand` `list_operands` | 评价函数逐项增删查 | 本次新增；显式逐项是设计决策，不做向导 |
| `checkpoint` | 快照到 `candidates/` | best 的存储机制 |
| `hammer` | 全局-局部混合优化 | 局部最优卡死时的跳坑手段 |
| `quick_focus` | 快速对焦 | 结构改动后 refocus |

**改造（12）**

| 工具 | 改什么 |
|---|---|
| `describe_tool` | 返回 `returns`（结果结构 schema），消灭"猜返回结构"（D10） |
| `set_solve` | G4：平面给 conic 变量 → 硬拒绝；**field 枚举加 `parm1`..`parm8`**（见 §6.4） |
| `set_aperture` `set_fields` `set_wavelengths` `set_stop` | 属"变更验收口径"，执行后 brief 标记失效，强制 `revise_brief` |
| `operand_schema` | 读 `knowledge/operands.yaml`，返回失效条件与推荐值 |
| `spot` `mtf` `mtf_curve` `wavefront` | 返回 `measured` / `spec` / `pass`；口径默认取 brief；传了不同口径要标"非验收口径" |
| `optimize` | 加 `tier=probe\|accept`；加 G1/G2/G10 |

**重写（1）**：`diagnose_lens` → `diagnose`。现在它返回 `suggested_action` /
`suggested_reason`（`tools/campaign.py:74`），这正是"照着建议走把镜头优化坏"的东西。
改成只报事实 + 动作类耗尽状态。

**删除（7）**

| 工具 | 为什么删 |
|---|---|
| `restore_checkpoint` | 与 `load_design` 是**同一个后端调用**（`tools/session.py:100` 就是 `backend.load(path)`）。零信息量，纯粹多一个名字 |
| `merit_value` | `preflight` 已返回 merit（`zos.py:1045`），`check_merit` 会给权重占比。工具层无人调用；recipes 与 case 脚本直接用后端方法，不受影响 |
| `preflight` | 它的 4 项检查（无变量 / 空 merit / merit 不可算 / 负权重）是 `check_merit` 的真子集。`optimize` 内部仍调后端 preflight |
| `diffraction_limit` | 要手工传 `f_number`/`wavelength`/`frequency`，而系统自己就有；`feasibility` 从已加载系统算。纯计算器，能力留在 `domain/limits.py` |
| `plan_campaign` | 输出写死的 6 阶段教条，把 agent 往"按阶段走"上带，与"根据结果改"冲突 |
| `run_campaign` | **改判：删，不是降级。** 见 §6.5 |
| `set_all_variables` | 它是"全开"，与 G3 授权面根本冲突。`set_variables` 是全新工具（显式面区间 × 字段种类），不是它的改名——留着旧名会让 agent 以为新工具也是全开 |

### 6.2 新增（23）

| 阶段 | 工具 | 作用 |
|---|---|---|
| brief | `draft_brief` | 从自然语言参数起草 brief |
| | `check_brief` | 校验口径完整性（频率/视场/波长/采样/方向）与授权范围 |
| | `brief_status` | 当前 brief 版本、口径、是否已过 feasibility |
| | `revise_brief` | 修订并产生新版本，记录理由（口径漂移留痕）；结构改动批准也记在这里 |
| | `feasibility` | 衍射上限 + 结构性可达；不可达时给出"需要加片/换玻璃/放宽哪条" |
| merit | `check_merit` | 吸收 `preflight`；权重占比、失效操作数（nan/0/9e9）、数量告警、约束有效性、符号一致性 |
| | `list_merit_recipes` | 列出可用配方与参数 |
| | `apply_merit_recipe` | 应用命名配方（应用前强制过 `check_merit`） |
| | `save_merit_recipe` | 把当前评价函数提升为命名配方，写到**案例目录** `cases/<task>/recipes/`（包内 `knowledge/recipes/` 只读）|
| move:continuous | `set_variables` | **面区间 × {radius,thickness,conic,parm1..8} × {variable,fixed}**，一次调用；G3 校验面与字段两类越界 |
| | `capture_state` | 捕获指定面的 R/T/K/PARM1-8 到内存（probe 档快速回滚用，不落盘） |
| | `restore_state` | 从内存态恢复 + `UpdateStatus` |
| move:structure | `set_surface_type` | 平板→球面→非球面 + 系数变量；改类型会重置变量，必须显式声明 |
| | `replace_glass` | 换玻璃；同时提示"焦距会变，需重优化" |
| | `glass_query` | 从已加载目录查 nd/vd/替代牌号 |
| | `insert_element` | 复合动作：插片 + **t/n 补偿空气间隔** + 返回 old→new 面号映射 |
| | `remove_element` | 删片 + 返回映射 |
| | `isolate_group` | **截断法**：把子组截成独立系统（让 EFLY 类约束从 nan 变可表达） |
| | `splice_back` | 把优化后的子组接回原系统 |
| move:search | `scan_start` | 二维网格 probe 扫描找可行起点（本案 R×t32 扫描是唯一破局手段） |
| accept | `evaluate_round` | 独立测量 + brief 判定 + 结构 diff + 写账本 + 决定是否成为 best |
| ledger | `ledger` `rollback` `resume` | 查账本 / 回滚到任意节点 / 跨进程恢复现场（.zmx + solve + merit 配方 + 变量集）|
| verify | `diff_prescription` | 重写：编码探测 + 解析 SURF 块 + 按面身份比对 + 区分格式重写与处方变更 |

合计：15 + 12 + 1 + 23 = **51**。

### 6.3 MCP 层面的适配

- **`server.instructions` 承载回路契约**：`开工指令.md` 的执行顺序写进 MCP server 的
  instructions 字段，客户端连接时自动下发，不依赖 agent 记得去读 markdown。
  `开工指令.md` 保留为人类可读版。
- **tags 按回路阶段分组**：`env` / `brief` / `measure` / `diagnose` / `move:continuous` /
  `move:structure` / `move:search` / `merit` / `optimize` / `accept` / `ledger` / `verify` /
  `reference`。agent 按阶段发现工具，而不是按文件名猜。
- **每个工具声明 `returns`**：`describe_tool` 一并返回。

### 6.4 关键缺口：工具层表达不了"真正跑通的方法"

`skills/recipes/staged_optimize.py` 是本案唯一跑通的方法（MTF@35 0.0103 → 0.3130）。
它需要的四件事，**当前工具层一件都做不到**：

| 它需要的 | 现在的工具层 | 后果 |
|---|---|---|
| 非球面 PARM1-8 设为变量（`staged_optimize.py:96`，LDE 列 12..19） | `set_solve` 的 field 枚举只有 `radius`/`thickness`/`conic` | 思路 3a/3c 的 22 个变量无法表达 |
| 按面区间 × 字段种类批量设/清变量（`:83` `set_variables(be,cfg,level)`） | `set_all_variables` 全开；`set_solve` 单面单字段 | 22 个变量要调 22 次，且无法限定范围 |
| 捕获/恢复含非球面系数的状态（`:118` `capture` / `:134` `restore`） | `domain/campaign.py:restore_state` 只恢复 R/T/K；`checkpoint`+`load` 全量但 18 s | probe 档没有快速回滚，只能落盘 |
| conic / 非球面系数 sanity 阈值（`:261` `sanity`，K 超 `k_lim×3`、PARM 超 1e3） | `gates.py` 里没有 | 系数被推到天文数字只能事后发现 |

**这就是"工具如何发挥作用"的答案：不是加更多工具，而是把 recipe 里已经跑通的能力
补成后端方法 + 工具。** 对应新增 `set_variables` / `capture_state` / `restore_state`
三个工具、`set_solve` 扩 field 枚举、`gates.py` 补系数 sanity。

### 6.5 `run_campaign` 与 `domain/campaign.py`：删，不是降级

原计划把它降级成"参考策略"。审计后改判为删，理由是它本身就是 D3 的发生地：

- `domain/campaign.py:633` 的 `build_merit` 用 `_add(backend,"OPDX",0.0,...)` 按
  视场 × 波长循环塞操作数——**1199 个 OPDX 就是这么来的**，不是 agent 干的。
  评价函数被藏在领域代码里，agent 看不见也改不了。
- `plan` / `route` / `decide`（`:84` / `:436` / `:458`）是写死的 6 阶段教条。
- 它只接受连续量动作，无法接受结构动作；结构改动一出现它就失效。
- 有了 brief + recipes + `evaluate_round` + ledger 之后，"agent 自己跑回路"才是设计意图；
  留一个硬编码回路只会让 agent 走捷径绕过所有门。

处置：`domain/campaign.py`（1013 行）拆解——删 `plan`/`route`/`decide`/`acceptance_key`/
`ceiling_check`/`build_merit`/`apply_variables`/`run`；留 `diagnose`/`mtf_curve_monotonic`/
`sanity_check`/`capture_state`/`restore_state` 搬到 `domain/diagnose.py` 与 `domain/state.py`。

### 6.6 后端死代码（agent 够不到，也没人用）

| 方法 | 位置 | 处置 |
|---|---|---|
| `wizard` + `_configure_wizard` + `_wizard_enum` + `_wizard_enums` | `zos.py:73, 201-211, 665-717` | **删**（~110 行）。全仓无调用。它是"一次塞上百个默认操作数"的来源，留着就是绕过 G2 的后门 |
| `prune_merit` | `zos.py:719-742` | **删**。只为 wizard 配的清理工具，无调用 |
| `distortion` / `encircled_energy` / `relative_illumination` / `analyze_raw` | `zos.py:1228-1378` | **删**（~150 行）。工具层早已不暴露，全仓无调用；真要用再加 |
| `new` | `zos.py:310-322` | **删**。"从零设计"不在范围（用户给镜头或给目标+起点） |
| `scale` | `zos.py:584-601` | **删**。无调用；`build_lib_eyepiece.py` 直接改 `be.system` |
| `set_all_radii_variable` / `set_all_thicknesses_variable` | `zos.py:603-631` | 随 `set_all_variables` 删；`set_variables` 用逐面 `set_solve` 实现 |
| `insert_surface` / `remove_surface` | `zos.py:556-582` | **保留**——`insert_element` / `remove_element` 正是它们的上层 |

**执行结果（2026-12-06，已完成）**：后端 1378 → 1116 行，`FakeBackend` 已同步瘦身。

两处与上表不同，都是执行时改判的：

- **`diffraction_limit` 保留**（spec 原本把它并入 P2 的 `feasibility`）。P2 还没做，
  现在删掉会让仓库失去"目标是否物理可达"的唯一能力。P2 落地时再删。
- **`distortion` / `relative_illumination` 删了但可恢复**：它们是目镜的常规指标，
  各约 25 行、模式与 `spot`/`wavefront` 相同。brief 需要时按 `tools/measure.py`
  的现有写法加回即可，不要从 git 历史里翻。

### 6.7 recipes 必须停止绕开工具层

`skills/recipes/` 6 个脚本里 4 个直接操作原始 ZOSAPI：`build_lib_eyepiece.py:38`、
`set_variables.py:42`、`staged_optimize.py:84,105,119,135,262,299`、
`focus_scan.py:44` 全是 `be.system.LDE` / `be.system.MFE`。后果：

- agent 通过 MCP **一个 recipe 都调不到**；
- recipe 里验证过的方法（maximin 自适应加权、非球面变量、t/n 补偿）无法被 agent 复用；
- 工具层与"能跑通的方法"之间有一条断层——这正是"工具没发挥作用"的机制。

**硬规则（进 `CONTRIBUTING.md`）**：`skills/recipes/` 与 `cases/**/work/` 里不得出现
`be.system` / `backend.system`。凡需要原始 ZOSAPI 的操作，要么补进 `backends/zos.py`
并暴露成工具，要么这个 recipe 删掉。`staged_optimize.py` 的能力按 §6.4 补进工具层后，
该脚本本身删除（它的方法已进 `domain/recipes.py` + `set_variables`）。

**已修**：`staged_optimize.py` 与 `build_lib_eyepiece.py` 里硬编码的个人绝对路径
`ROOT = r"C:\Users\86176\..."` 已改成相对定位（`check_public.py` 会拦）。

---

## 7. 方法与知识：四类，各有一个家

| 方法 | 载体 | 文件 |
|---|---|---|
| 操作数语义、坑、失效条件、推荐值 | 数据 | `zemax_mcp/knowledge/operands.yaml` |
| 玻璃规则（t/n 补偿、换玻璃必重优化焦距、−Z 半径取负） | 数据 | `zemax_mcp/knowledge/glass_rules.yaml` |
| merit 配方 | 数据 + 纯函数 | `zemax_mcp/knowledge/recipes/*.yaml` + `domain/recipes.py` |
| 结构动作（前置/后置条件、补偿规则） | 纯函数 | `domain/moves.py` |
| 诊断规则（只报事实） | 纯函数 | `domain/gates.py` |
| 可行性（衍射 + 结构可达） | 纯函数 | `domain/limits.py` + `domain/feasibility.py` |
| 验收（brief 驱动） | 纯函数 | `domain/acceptance.py` |
| 回路（两档 + 动作类耗尽） | 纯函数 | `domain/loop.py` |
| 账本 | 纯函数 + JSONL | `domain/ledger.py` |
| 处方 diff | 纯函数 | `domain/diff.py` |

### 7.1 首批必须进 knowledge 的条目

来自本案实测，每条都曾导致失败：

- `EFLY`：子区间跨 PARAXIAL 理想面或坐标折转时返回 nan → 必须用 `isolate_group` 截断法；
  权重需 ~1000 量级才不被像质项淹没。
- `MTFT` / `MTFS`：target 填**期望 MTF 值**（不是 0）；Param2=0 为多色，与 FFT MTF 验收一致。
- `MNCT` / `MXCT`：**有符号**，−Z 系统填负值；本案用 MXCT=−3 / MNCT=−190。
- `EFFL`：不锁则优化器会改焦距换 MTF（实测 28→37）。
- `OPDX`：Px=Py=0 无效，会把系统优化崩；波前向导一次产生 1199 个 OPDX 不可用。
- 插片必须按 `t/n` 补偿空气间隔（2.5/1.589=1.573 mm），否则起点立刻离焦。
- −Z 系统中球面半径取负号；R 取正时视场 4–6 全丢光。

### 7.2 `skills/recipes/` 归并

7 个脚本里 5 个直接操作 `be.system`（原始 ZOSAPI），agent 通过 MCP 一个都调不到。
归并规则：**能力补进后端 + 工具，脚本本身删除**。

| 脚本 | 去向 |
|---|---|
| `staged_optimize.py`（397 行） | **吸收进 `domain/recipes.py` + `set_variables`/`capture_state`/`restore_state`**：`maximin` 最差视场自适应加权、非球面 PARM 变量、系数 sanity。这是本案真正生效的方法，不能只留在脚本里。脚本本身删 |
| `diff_prescription.py` | 重写为 `domain/diff.py` + `diff_prescription` 工具 |
| `focus_scan.py` | 变成 `scan_start` 的一种（对焦扫描）；`quick_focus` 覆盖单次对焦 |
| `set_variables.py` | 删，被 `set_variables` 工具取代 |
| `connect_and_load.py` | 删，被 `load_design` + `describe_lens` 取代 |
| `campaign.py` | 删（`run_campaign` 已删，见 §6.5） |
| `build_lib_eyepiece.py` | 案例专用，移 `cases/`；它操作 `be.system` 的部分若要复用，得先补进后端 |

归并后 `skills/recipes/` 只留 `README.md`（指向工具层）+ `CONTRIBUTING.md` 里的硬规则：
**recipe 与 `cases/**/work/` 不得出现 `be.system`**。

---

## 8. 数据模型

### 8.1 `brief.yaml`

```yaml
version: 2
task: ZMX01
targets:
  - id: efl_group
    kind: first_order
    metric: EFLY
    surfaces: [26, 32]
    op: "=="
    value: 200.0
    tolerance: 0.5
  - id: mtf_target
    kind: image_quality
    metric: MTF
    frequency_lp_mm: 35
    field: worst            # worst | all | [0,1,2]
    wavelengths: polychromatic
    sampling: 64
    direction: both         # tangential + sagittal
    op: ">="
    value: 0.33
  - id: glass_thickness
    kind: structural
    metric: max_glass_thickness
    surfaces: [26, 32]
    op: "<="
    value: 12.0
authority:
  continuous: [26, 32]        # 授权连续量改动的面
  structure: []               # 已批准的结构改动；不在此列的必须走对话提案
  # 例：- {kind: glass_change, surfaces: [33], approved_at: "2026-12-06T21:40",
  #        rationale: "PARAXIAL 理想面换 N-SF6 实际球面"}
feasibility:
  checked: true
  feasible: true
  notes: ""
```

`authority.structure` 是**已批准清单**，不是能力开关。初始为空；每个结构性动作
（`element_add` / `element_remove` / `glass_change` / `surface_type_change` / `stop_move`）
在被采纳前，都由 agent 在对话里提案，用户同意后由 `revise_brief` 追加一条记录并升版本。
move 工具发现当前动作不在清单内 → 拒绝执行，返回提案 payload（改什么、为什么、
预计影响哪些面、预期代价），不写镜头文件。

这条是"每次都在对话里提案"的落点：不提供任何"brief 里预先授权结构改动"的口子。

口径一旦确认不可改；修订必须走 `revise_brief`，产生新版本并记录理由。

### 8.2 `ledger.jsonl`（每节点一行）

```json
{"node": 7, "parent": 6, "ts": "2026-12-06T22:05:29",
 "tier": "accept",
 "move": {"class": "continuous", "tool": "set_variables",
          "args": {"surfaces": [26, 32], "fields": ["radius", "thickness"]}},
 "merit_recipe": "efl_locked_maximin", "recipe_version": 1,
 "brief_version": 2,
 "measured": {"efl_group": 200.01, "mtf_target": 0.3794, "glass_thickness": 12.0},
 "spec":     {"efl_group": 200.0,  "mtf_target": 0.33,   "glass_thickness": 12.0},
 "verdict": "accepted", "accepted": true,
 "zmx": "candidates/node-0007.zmx",
 "diff": {"authorized_only": true, "changed": [26, 27, 28, 29, 30, 31, 32]}}
```

### 8.3 `knowledge/operands.yaml`（单条示例）

```yaml
EFLY:
  params:
    Param1: 起始面
    Param2: 终止面
  recommended:
    weight: 1000
  failure_conditions:
    - when: 子区间跨 PARAXIAL 理想面或 CoordinateBreak
      symptom: value 返回 nan，约束无法表达
      remedy: 用 isolate_group 把子组截成独立系统优化，再 splice_back
  pitfalls:
    - 权重 1.0 会被像质项淹没（1199 个 OPDX 时权重占比约 0.03%）
```

---

## 9. 文件规划

```
zemax_mcp_agent/
├── README.md                     定位/快速开始/目录地图/工具分组（按回路阶段）
├── ARCHITECTURE.md               重写：分层 + 回路 + 门 + 诚实清单
├── CONTRIBUTING.md               更新：新增 knowledge/ 与 cases/_模板/brief.yaml 边界；
│                                 加硬规则"recipe 与 cases/**/work/ 不得出现 be.system"
├── 开工指令.md                    内容迁入 server.instructions；保留为人类可读版
├── CHANGELOG.md  PROVENANCE.md   修 PROVENANCE.md:19 指向已删 docs/source_projects.md 的断链
├── pyproject.toml  verify.py
├── zemax_mcp/
│   ├── server.py                 + instructions=回路契约
│   ├── cli.py  envelope.py  config.py
│   ├── knowledge/                【新】
│   │   ├── operands.yaml
│   │   ├── glass_rules.yaml
│   │   └── recipes/{rsce_geometry,rwce_wavefront,mtf_target,efl_locked_maximin}.yaml
│   ├── domain/
│   │   ├── brief.py              【新】判据解析/校验/版本
│   │   ├── feasibility.py        【新】衍射 + 结构可达
│   │   ├── acceptance.py         【新】brief 驱动验收（替代硬编码 acceptance_key）
│   │   ├── recipes.py            【新】配方应用与 diff（吸收 staged_optimize 的 maximin）
│   │   ├── moves.py              【新】补偿规则与 old→new 面号映射
│   │   ├── state.py              【新】含非球面系数的 capture/restore
│   │   ├── diagnose.py           【新】从 campaign.py 拆出的事实型诊断
│   │   ├── loop.py               【复活】两档 + 动作类耗尽
│   │   ├── ledger.py             【新】JSONL 账本
│   │   ├── diff.py               【新】编码探测 + 面身份比对
│   │   ├── gates.py              【改】只报事实，删 fix 建议；补 conic/非球面系数 sanity
│   │   ├── limits.py             不动
│   │   └── campaign.py           【删】拆解后不再存在（见 §6.5）
│   ├── backends/{base.py, zos.py}  瘦身 ~400 行死代码；补 子组截断/接回、面型、
│   │                              非球面系数读写、玻璃查询、扫描
│   └── tools/
│       ├── registry.py           + returns schema + 回路阶段 tags
│       ├── _backend.py  _brief.py【新】 _gate.py【新】
│       ├── env.py                【改名自 session.py】删 restore_checkpoint
│       ├── brief.py  diagnose.py  move.py  accept.py  ledger.py  verify.py  【新】
│       └── measure.py（删 diffraction_limit） merit.py（删 merit_value）
│           optimize.py（删 preflight） edit.py（删 set_all_variables）
│           campaign.py【删】
├── docs/
│   ├── loop.md                   【新】回路方法论（取代 campaign.md 的阶段教条）
│   ├── merit_function_cookbook.md 改为从 knowledge/operands.yaml 生成
│   ├── glass_rules.md            【新】从 knowledge 生成
│   ├── zos_api_notes.md  troubleshooting.md（+环境契约）  verification.md  quickstart.md
│   ├── tools.md                  由 tools/gen_tools_doc.py 真正生成
│   └── adr/
│       ├── 0001-single-backend.md  0003-three-entries.md
│       ├── 0004-brief-as-contract.md      【新】
│       ├── 0005-two-tier-loop.md          【新】
│       ├── 0006-gates-not-prose.md        【新】
│       └── 0007-knowledge-as-data.md      【新】
├── skills/
│   ├── gotchas.md                保留（人类可读）；机器可判定部分迁入 knowledge/
│   └── recipes/                  只留 README.md（指向工具层）；脚本全部归并删除
├── cases/
│   ├── README.md
│   └── _模板/{brief.yaml, ledger.jsonl, README.md}  【新】
├── examples/forms/cooke-triplet.zmx
├── vendor/                       不动
├── tests/                        见 §11
└── tools/{check_public.py, gen_tools_doc.py【新】}
```

---

## 10. 子项目顺序

| # | 子项目 | 交付 | 为什么这个顺序 |
|---|---|---|---|
| P0 | 仓库卫生 + 死代码清理 + 环境契约 | `git init`；清 12 个已删模块的 `.pyc`；修 `PROVENANCE.md:19` 断链；**删后端死代码 ~400 行（§6.6）并同步瘦身 `FakeBackend`**；**删 7 个冗余工具（§6.1）**；`tools/gen_tools_doc.py`；CI 跑契约测试；库层统一 stdout UTF-8 重编码、路径 ASCII 校验、保存后编码探测、长任务进度回报；`staged_optimize.py:40` 的硬编码 `ROOT` 改相对定位 | 一天；先删后建——不删掉死代码与冗余工具，后面每一层都在跟它们打架 |
| P1 | ✅ 已完成（2026-12-06） | `knowledge/operands.json` 最小集（9 个操作数）；`check_merit`（吸收 `preflight`）；`set_variables`（面区间 × 字段 × 含 `parm1..8`）；`capture_state`/`restore_state`（含 PARM）；G2/G3 门集中在 `tools/_gate.py` | 一天；直接堵住 D3 主因，并补上 §6.4 的表达力缺口 |
| P2 | ✅ 已完成（2026-12-06） | `domain/brief.py` `domain/feasibility.py` `domain/acceptance.py`；5 个 brief 工具（draft/check/status/revise/feasibility）；`mtf`/`first_order` 加 brief 对照；G1 | 判据是所有判定的唯一真相，必须先有 |
| P3 | ✅ 已完成（2026-12-06） | `domain/ledger.py` `domain/loop.py`；`ledger` `rollback` `resume` `evaluate_round`；`diagnose` 加动作类耗尽；`sanity_check` 加系数 sanity；G5–G9 | 结构改动需要回滚与验收门兜底 |
| P4 | ✅ 已完成（2026-12-06） | `domain/moves.py` `domain/diff.py`；`glass_query` `list_catalogs` `replace_glass` `insert_element` `remove_element` `set_surface_type` `isolate_group` `splice_back` `diff_prescription` `scan_start`（后三项在 P6 补 `scan_start`）。改面型经 `ChangeType(GetSurfaceTypeSettings(enum))` 实测可用；截断法经真机验证（子组 F#<1e4、接回 EFL 复原）| 提案需要可执行的去处 |
| P5 | ✅ 已完成（2026-12-06） | `domain/recipes.py`（吸收 staged_optimize 的 maximin + 三阶段 merit）；3 个配方工具；`knowledge/operands.json` 扩到 14 条；`tools/gen_operands_doc.py` 从知识生成 `docs/operands_reference.md`（`--check` 进 CI，测试防漂移）| 消灭"同一事实四个版本" |
| P6 | ✅ 已完成（2026-12-06） | `skills/recipes/` 清到只剩 README（5 个绕过脚本删除、`build_lib_eyepiece` 移入案例）；`scan_start` 吸收 `focus_scan`；`CONTRIBUTING.md` 与 `skills/recipes/README.md` 加 `be.system` 硬规则；`test_no_raw_zosapi.py` 强制 | 最后做：前五层稳了才知道该保留什么 |

---

## 11. 测试策略

| 层 | 测试 |
|---|---|
| 工具契约 | `test_tool_contract.py` 扩到全部 51 个工具；新增 `returns` schema 校验；**新增"删除清单"断言：7 个已删工具必须返回 `tool_param` 未知工具** |
| 领域纯函数 | `test_brief.py` `test_acceptance.py` `test_recipes.py` `test_moves.py` `test_state.py` `test_loop.py` `test_ledger.py` `test_diff.py` `test_gates.py` `test_diagnose.py` |
| 门 | 每道门一个"必须拒绝"的测试（G1–G10 各一） |
| 知识一致性 | `test_knowledge.py`：yaml 与生成的 docs 一致；每条 failure_condition 有对应 remedy |
| 分层约束 | `test_no_raw_zosapi.py`：`domain/` `tools/` 不得 import clr/ZOSAPI；`skills/recipes/` 与 `cases/**/work/` 不得出现 `.system` |
| 真机 | `test_live_zemax.py`：load / first_order / spot / mtf / merit / optimize / evaluate_round 端到端；含 `set_variables` 对 `parm1..8` 的往返 |

### 11.1 本案回归夹具（必须新增）

把本案两个关键场景做成离线夹具，保证不再发生：

| 夹具 | 断言 |
|---|---|
| `test_regression_efly_weight_drowned` | 1199 个 OPDX + 权重 1.0 的 EFLY → `check_merit` 必须报 critical，且 `optimize` 必须拒绝 |
| `test_regression_merit_drop_but_mtf_zero` | merit 7.1579→1.0382 而 MTF 六视场归 0 → `evaluate_round` 必须拒绝接受，best 不得更新 |

---

## 12. 明确不做

- 持久化的**待批**提案库与审批状态机（提案本身不落盘，只在对话里；批准结果记进 `brief.authority.structure`）
- 多策略插件接口（等动作集稳定）
- 并行分支账本（Zemax 单座位，无法并行）
- 玻璃数据库（不引入厂商 `.agf`）
- 自动化结构搜索 / 全局优化
- 公差分析接入回路

---

## 13. 风险与待真机验证

| # | 项 | 说明 |
|---|---|---|
| R1 | MFE 操作数序号基准 | `list_operands` 用 1-based（实测），`prune_merit` 用 0-based。`remove_operand` 保证与 `list_operands` 往返一致；`operand_schema` 已加双基准尝试 + 末尾行类型校验。**需真机确认后统一** |
| R2 | `isolate_group` / `splice_back` 的面号与求解语义 | 截断后子系统的光阑、视场、孔径如何继承；接回时坐标折转与 PARAXIAL 的处理。**需真机验证** |
| R3 | `insert_element` 的 t/n 补偿在折转系统上的符号 | 本案只在 −Z 无折转子组验证过 |
| R4 | probe 档 20 s 上限是否够 | 取决于系统规模；需在 42 面系统上实测 |
| R5 | 结构性可达模型 | "目标在给定片数/玻璃/厚度下是否可达"缺少闭式判据，首版只能用启发式（对比当前值与目标的量级差 + 已有案例经验），需要标注置信度 |
| R6 | `set_surface_type` 改类型后变量重置 | 需确认 ZOS-API 的行为 |
| R7 | 长任务进度回报 | ZOS-API 是否暴露优化进度；否则只能超时 + 轮询 |
