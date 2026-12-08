<!-- 自动生成，请勿手改。
     来源：zemax_mcp/knowledge/operands.json
     重新生成：python scripts/gen_operands_doc.py -->

# 操作数参考（自动生成）

本文件由 `knowledge/operands.json` 生成，是操作数结构化事实的唯一来源。
`check_merit` 与 `operand_schema` 读的是同一份数据；两者不会漂移。
手写的方法论与实测故事见 `merit-operands-guide.md`。

## COGT

圆锥系数上限（有符号）。

| 参数 | 含义 |
|---|---|
| Param1 | 面号 |
| Param2 | 目标上限 |

**推荐**：推荐权重 200；通常配 COLT 成对使用，界 ±k_lim

**坑**：

- 与 COLT 成对：只设一侧等于没约束。

## COLT

圆锥系数下限（有符号，约束优化器别把 K 推到天文数字）。

| 参数 | 含义 |
|---|---|
| Param1 | 面号 |
| Param2 | 目标下限 |

**推荐**：推荐权重 200；通常配 COGT 成对使用，界 ±k_lim

**坑**：

- 与 COGT 成对：只设一侧等于没约束。

## EFFL

系统有效焦距（全系统，含所有面）。

| 参数 | 含义 |
|---|---|
| Param1 | 波长号 |

**推荐**：推荐权重 20；target 填当前 EFL，锁住焦距

**坑**：

- 不锁 EFL 时优化器会改焦距换 MTF（实测 28→37 mm），整机规格静默失效。

## EFLX

指定面区间的 X 向有效焦距。

| 参数 | 含义 |
|---|---|
| Param1 | 起始面 |
| Param2 | 终止面 |

**推荐**：推荐权重 1000

**失效条件**：

- 当 子区间跨 PARAXIAL 理想面或 CoordinateBreak：value 返回 nan → 用 isolate_group 截断法

**坑**：

- 与 EFLY 对称；像散系统里 X/Y 焦距不同。

## EFLY

指定面区间的 Y 向有效焦距（子组焦距）。

| 参数 | 含义 |
|---|---|
| Param1 | 起始面 |
| Param2 | 终止面 |

**推荐**：推荐权重 1000；权重需 ~1000 量级才不被像质项淹没

**失效条件**：

- 当 子区间跨 PARAXIAL 理想面或 CoordinateBreak：value 返回 nan，约束无法表达 → 用 isolate_group 把子组截成独立系统优化，再 splice_back

**坑**：

- 权重 1.0 会被像质项淹没（1199 个 OPDX 时权重占比约 0.03%）。

## ETGT

最小边缘厚度（比 MNCT 更贴近可加工性）。

| 参数 | 含义 |
|---|---|
| Param1 | 面号 |
| Param2 | 边缘厚度下限 |

**推荐**：推荐权重 100

**坑**：

- 边缘厚度考虑半口径，是真实加工约束；中心厚度用 MNCT/MXCT。

## MNCT

最小中心厚度（有符号）。

| 参数 | 含义 |
|---|---|
| Param1 | 面号 |
| Param2 | 厚度下限 |

**推荐**：推荐权重 1

**失效条件**：

- 当 −Z 系统中 target 填正值：约束方向反了，厚度被推向 0 或负 → −Z 系统 target 填负值（如 MNCT=-190）

**坑**：

- 有符号：折转/负厚度系统必须填负值。

## MTFS

弧向 MTF，在指定频率取期望值。

| 参数 | 含义 |
|---|---|
| Param1 | 采样(1 低/2 高) |
| Param2 | 波长号(0=多色) |
| Param3 | 视场号 |
| Param4 | 频率 lp/mm |

**推荐**：推荐权重 4；target 填期望 MTF 值(如 0.35)，不要填 0

**失效条件**：

- 当 target == 0：优化器把 MTF 压向 0 → target 改为期望值，如 0.35
- 当 Param2 != 0：只优化单色，与多色 FFT MTF 验收口径不一致 → Param2 填 0（多色）
- 当 Param1 采样 < 3（边缘视场）：value 返回假 0（实测 field6 @35 真实 0.403 却读到 0.0），merit 变 9e9、优化器 FailedToStart → Param1 提到 >= 3；建完 merit 用 check_merit 查 ghost_operand
- 当 该视场/波长没有光线（value=0）：单项恒 0，merit 变 9e9，DLS 拒启动 → 先确认 spot 该视场 rms>0，修结构再优化

**坑**：

- 与 MTFT 成对使用，否则像质在某个方向单边。

## MTFT

切向 MTF，在指定频率取期望值。

| 参数 | 含义 |
|---|---|
| Param1 | 采样(1 低/2 高) |
| Param2 | 波长号(0=多色) |
| Param3 | 视场号 |
| Param4 | 频率 lp/mm |

**推荐**：推荐权重 4；target 填期望 MTF 值(如 0.35)，不要填 0

**失效条件**：

- 当 target == 0：优化器把 MTF 压向 0 → target 改为期望值，如 0.35
- 当 Param2 != 0：只优化单色，与多色 FFT MTF 验收口径不一致 → Param2 填 0（多色）
- 当 Param1 采样 < 3（边缘视场）：value 返回假 0（实测 field6 @35 真实 0.403 却读到 0.0），merit 变 9e9、优化器 FailedToStart → Param1 提到 >= 3；建完 merit 用 check_merit 查 ghost_operand
- 当 该视场/波长没有光线（value=0）：单项恒 0，merit 变 9e9，DLS 拒启动 → 先确认 spot 该视场 rms>0，修结构再优化

**坑**：

- 验收口径是 FFT MTF；优化口径必须同样多色，否则两边对不上。

## MXCT

最大中心厚度（有符号）。

| 参数 | 含义 |
|---|---|
| Param1 | 面号 |
| Param2 | 厚度上限 |

**推荐**：推荐权重 1

**失效条件**：

- 当 −Z 系统中 target 填正值：约束方向反了 → −Z 系统 target 填负值（如 MXCT=-3）

**坑**：

- 有符号：折转/负厚度系统必须填负值。

## OPDX

X 向光程差（需指定光瞳点）。

| 参数 | 含义 |
|---|---|
| Param1 | Px |
| Param2 | Py |
| Param3 | 波长号 |
| Param4 | 视场号 |

**推荐**：推荐权重 1

**失效条件**：

- 当 Px == 0 且 Py == 0：只采主光线，等于没约束，会把系统优化崩 → 改用 RWCE 覆盖全光瞳

**坑**：

- 波前向导一次会产生上千个 OPDX（实测 1199 个），不可用；用 RWCE 代替。

## OPDY

Y 向光程差（需指定光瞳点）。

| 参数 | 含义 |
|---|---|
| Param1 | Px |
| Param2 | Py |
| Param3 | 波长号 |
| Param4 | 视场号 |

**推荐**：推荐权重 1

**失效条件**：

- 当 Px == 0 且 Py == 0：只采主光线，等于没约束 → 改用 RWCE 覆盖全光瞳

**坑**：

- 同 OPDX：不要用主光线单点约束整个光瞳。

## RSCE

RMS 点列半径（几何像质）。

| 参数 | 含义 |
|---|---|
| Param1 | 环数采样 |
| Param2 | 波长号(0=多色) |
| Param3 | 视场号或 Hx |
| Param4 | 视场号或 Hy |

**推荐**：推荐权重 1；target 填 0（越小越好）

**失效条件**：

- 当 value=0（该视场无光线或采样不足）：merit 变 9e9、优化器 FailedToStart（ZMX01 实测卡 3 轮） → check_merit 的 ghost_operand 会拦；先修该视场追迹

**坑**：

- 几何像质；MTF 收尾阶段应改用 RWCE 或 MTFT/MTFS。

## RWCE

RMS 波前（全光瞳，环数采样）。

| 参数 | 含义 |
|---|---|
| Param1 | 环数采样 |
| Param2 | 波长号(0=多色) |
| Param3 | 视场号或 Hx |
| Param4 | 视场号或 Hy |

**推荐**：推荐权重 1；target 填 0

**坑**：

- 一个操作数覆盖整个光瞳，优于只用主光线的 OPDX。
