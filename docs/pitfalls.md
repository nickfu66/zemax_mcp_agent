# 坑清单（agent 速查）

> 每条都是实测踩出来的。详细证据见 `docs/zos_api_notes.md`。
> 新踩的坑请追加到这里，并写清"现象 / 原因 / 对策"。

## 环境

- 受限沙箱里 pythonnet 起不来（`OpenProcess 拒绝访问`）→ 用完整权限跑。
- 给 Zemax 的**路径必须 ASCII**；中文目录会让 DLS 卡死。
- 单实例：跑之前 `taskkill /F /IM OpticStudio.exe` 清残留。
- 后台看进度**不要用 `| tail`**（会缓冲到进程结束），写日志文件再读。
- `pythonnet.load("netfx")` 必须在 `clr.AddReference` 之前。

## 写入

- `LDE.StopSurface` 只读；设光阑用 `surface.IsStop=True` 再回读。
- `surface.ChangeType(...)` 在本机报 `No method matches`；不要用工具改面型。
- 材料名必须存在；写错材料可能不报错但值不变 → 一定回读校验。
- 插入/删除面后所有面号会移动 → 必须重建评价函数。
- `Wavelengths` 没有 `DeleteAllWavelengths`；保留一个再逐个删。
- 折转系统的厚度是**负的**；钳制时保持符号。

## 优化

- `optimize` / `hammer` 内部先做 preflight（变量数/评价函数/merit 可算/负权重），未就绪会直接拒绝并把 issues 放在 `error.details` 里——不要绕过它硬优化。
- `opt.Cycles` 是**枚举**（`OptimizationCycles.Fixed_10_Cycles`），传 int 会报错。
- `AirEdgeThickness/GlassEdgeThickness <= 0.1` 会静默失败；钳到 ≥0.11。
- `MXCA` 会把长后焦当超厚空气；用前确认面号。
- Hammer 慢、可能超时、会生成 `*_HAMMER.ZMX`；先 DLS 收敛再 Hammer。
- 优化完必须**外层钳制**（厚度/半径），否则拿到不可制造解。

## 测量

- `StandardSpot.GetRMSSpotSizeFor(field, wave)` 是 1-based；多波长返回复合值。
- `FftMtf.YData` 是 `[频率行, 曲线列]`；列 0=切向、1=弧向。
- `WavefrontMap` 的 `Values` 是 `double[,]`；Strehl 是 Marechal 近似（ESTIMATE）。
- 每个 `New_Analysis` 必须 `Close()`，否则长循环累积窗口。
- 读 `operand.Value` 前先 `CalculateMeritFunction()`。

## 判断

- merit 降低 ≠ 像质变好；必须独立 spot/MTF。
- 全视场 MTF 一起归零 = 离焦；只有边缘差 = 像差。
- `EFLY` 才是子组焦距；`EFFL` 是全系统。
- nd=1 的模型玻璃平板改曲率没有光学意义，别放开。
- `INDETERMINATE` 不是 0；报告里写"无证据"。

## 2026-12-04 新增

- **波前项不要用向导生成的边界项**：折转/长间隔系统上它们会把 merit 压成 `9e9`。只用 `RWCE`（全光瞳）+ 自己显式加的 `MNCT/MXCT`。
- `list_operands()` 默认没有 `cells`，要 `with_cells=True`；EFLY 读取前先算 merit，并精确匹配 EFLY + 面号。
- MTFT/MTFS 操作数 ≠ FFT MTF 分析值；验收以分析曲线为准。
- 不要用正数 MNCT/MXCT 边界直接约束负 DISZ；先验证操作数贡献，出现 `9e9` 立即停。
- 30 lp/mm 与 45 lp/mm 是不同问题，不能互相替代验收。

## 折转系统的厚度符号（2026-12-04，重要）

- 反射镜/COORDBRK 之后光沿 −Z 传播，**后续所有厚度必须为负**。正厚度 = 光路折回 = 物理不成立。
- 优化器不知道这件事：只把厚度设为变量时，它会为了降 merit 直接把符号翻过来。
- 必须显式约束。实测 `MXCT/MNCT` 比较的是**有符号厚度**：
  `MXCT target=−3` 表示"厚度 ≤ −3"，可强制负值并给出最小厚度。
- 每轮优化后**重新读取全部厚度并检查符号**，出现非负立即回滚，不要相信 merit。
- 验收时也要查：只看 MTF 会漏掉这类几何错误。

## 2026-12 第二轮新增（结构 / 材料 / 评价函数）

- **F/# = 10000 不是系统慢，是追迹完全没跑起来。** 先查材料目录（`AddCatalog("SCHOTT")`），再查光阑，最后才怀疑几何。
- **玻璃目录缺失不报错**：材料解析失败只会让 spot/MTF 全空、F/# 变 10000。换材料后第一件事就是看 F/#。
- **`spot RMS = 0` 表示没有光线到达像面**，不是像质极好。验收前必须确认每个视场 `rms_um > 0`。
- **PARAXIAL 理想面不能直接换真实镜片**：它没有几何，真实球面接不住大视场。放大口径无效（实测放大 6 倍无变化），必须改偶次非球面并**实际优化系数**（系数全 0 = 球面）。
- **EFLY 可能返回 nan 而不报错**，merit 仍是 0。要测子组焦距用**截断法**：删掉后面所有面，剩下的 EFFL 就是它。
- **MTFT/MTFS 的 Param2**：0 = 多色（与 FFT 分析一致），1 = 仅主波长（乐观约 0.03）。验收口径是多色就必须用 0。
- **MTFT 的 target 是"期望 MTF 值"，不是 0**。merit = |v−target|，设 0 会把 MTF 压向 0（实测 0.122 的系统 target=0 时 merit 0.2492，target=0.20 时 0.0492）。要留余量就设得比需求略高。
- **用 RSCE 优化、用 MTF 验收 → MTF 会跳**。两者在大像差时脱钩，不是优化器坏了，是目标函数选错了。
- **merit 恒为 9e9** = 评价函数里有非法项（通常是某视场无光线、或约束区间写反）。逐项单独加、逐个 `CalculateMeritFunction()` 才能定位。
- **插入/删除面后必须重新核对 DIAM 与面号**：整段平移时容易多偏一位，导致人眼模型口径错位、边缘视场丢光。
- **评价函数单元格 DataType 可能是 String**，此时只能写 `.Value = str(...)`，写 `IntegerValue` 会抛 ArgumentException。
- **工具清单不落文档**：`python -m zemax_mcp.cli list` 从注册表直接读，手写一份必然和真实 schema 漂移（曾经有一份，删掉了）。
## 2026-12-05 新增（多思路实战）

- **`load()` 必须把路径转绝对**。传相对路径时 `LoadFile` 按 OpticStudio 自己的工作目录解析，结果是"加载成功但系统还是空的"（44 面的文件读进来只有 3 面，F/#=10000）。已在后端加 `resolve()` + 返回值检查 + SURF 块数校验。
- **`save()` 同样必须转绝对**。否则 `SaveAs` 把文件写到别处，Python 侧看到"未产生有效文件"。
- **MTFT/MTFS 的 target 是期望值**，不是 0。merit = |v−target|，设 0 会把 MTF 压向 0。
- **`OPDX` 用 Px=Py=0 只约束主光线**（参考点自身），等于没约束，会把系统优化崩。要全光瞳用 `RWCE`（环数采样，一个操作数覆盖整个光瞳）。
- **MTFT 每个操作数都要做一次 FFT**，24 个 MTF 操作数单轮优化可达 200+ 秒。主力用 `RSCE`/`RWCE`（秒级），MTF 只做最后收尾。
- **光沿 −Z 传播时球面半径要取负号**。同一个平凸镜，R=+13.43 时视场 4-6 全丢光（F/#=33），R=−22 时全部有光线。
- **不锁焦距优化器会用"改焦距"换 MTF**。实测 EFL 从 28 漂到 37。加 `EFFL` 目标后收敛正常。
- **`EFLY(26,32)` 在本系统恒返回 nan**（子区间跨过 PARAXIAL/坐标折转）。要测子组焦距只能用**截断法**：删掉后面所有面，剩下的 EFFL 就是它。
- **加镜片会改变总光程**。插玻璃必须按 `t/折射率` 补偿空气间隔，否则起点就严重离焦，优化器救不回来。

## MTF 曲线「振荡」到底是采样问题还是设计问题（2026-12-05 实测定论）

**先给结论：本项目的振荡是色差，不是采样。**

### 判定方法（三步，按顺序做）

1. **看单色**：把多色 MTF 拆成逐个波长分别算（把其它波长权重设 0）。
   - 若单色曲线平滑、只有多色振荡 → **色差**（真设计问题）
   - 若单色也振荡 → 采样/混叠
2. **看组合**：只留两个波长，看振荡是否立刻出现。
3. **量色差**：对每个波长扫后焦找最佳焦点，比较焦点偏移量。

### 本项目的实测数据（thin12_31_32_lens.zmx）

| 波长组合 | 上升处 | 最大上升 | MTF35min |
|---|---:|---:|---:|
| 只 w1 (0.546µm) | **0** | 0.0000 | 0.545 |
| 只 w2 (0.644µm) | **0** | 0.0000 | 0.096 |
| **w1 + w2（等权）** | **88** | **0.1518** | 0.228 |
| **w1 + w4（0.436µm）** | **102** | **0.1225** | 0.277 |
| 四波长（原始权重）| 80 | 0.0732 | 0.379 |

**单个波长 0 处上升，一混合立刻 88–102 处上升** —— 采样无法解释这个现象。

### 色差量级

对每个波长扫后焦找最佳焦点（相对主波长）：

| 文件 | w2 偏移 | w3 偏移 | w4 偏移 | 轴向色差 |
|---|---:|---:|---:|---:|
| thin12_31_32_lens | +4.75 mm | +3.25 mm | +4.75 mm | **4.75 mm** |
| asph2_o5 | +5.50 | +5.50 | +5.50 | **5.50 mm** |
| p2_real_lens | +6.00 | +5.50 | +6.25 | **6.25 mm** |

即使把后焦调到各波长自己的最佳位置，spot 仍是 51–123 µm（主波长 2.8–4 µm），
说明还有**球色差**。

### 为什么思路1 的原始文件没有振荡

因为它**所有波长都一样差**（w1=0.147 / w2=0.102 / w3=0.146 / w4=0.003），
各波长曲线形状相近，加权和自然单调。**低性能掩盖了色差**，不是它色差小。

### 根因与修法

- 根因：目镜只有一片 **N-SF6**（Vd=25.4，高色散），**完全没有消色差**；
  单片镜的轴向色差 ∝ f/V，f≈12mm、V=25.4 → 理论 0.47mm，实测 4.75mm（还叠加了前组的色差）。
- 修法：**必须消色差** —— 用胶合双片（如 N-SF6 + H-ZK3A）或低色散玻璃；
  光靠调非球面系数、加采样、加视场权重都压不平。
- 约束「最多 2 个非球面」仍可满足：把非球面放在双片的两个外表面。

### 一个容易误判的点

Zemax 的 `FftMtf` 分析在像差大时确实可能因采样不足而出现数值振荡，
但**那种振荡在单色下也会出现**。只要单色平滑，就别再怀疑采样了。

## MNCT/MXCT 在 −Z 系统里必须写负值（2026-12-05，害了一整天）

光沿 −Z 传播的系统里，**厚度是负数**。想约束「玻璃厚 2–8mm」时：

```python
# 错误写法：MNCT(2) 的误差是 2-(-6)=8，单项贡献 30×64=1920
# merit 从 0.015 被撑到 3.29，优化器一直在跟幻影约束搏斗
op.add('MNCT', target=+2.0, weight=30)
op.add('MXCT', target=+8.0, weight=30)

# 正确写法：正区间 [lo, hi] 映射成 MNCT(-hi) / MXCT(-lo)
op.add('MNCT', target=-8.0, weight=30)
op.add('MXCT', target=-2.0, weight=30)
```

**判据**：加完约束后先单独评估一次 merit。如果约束本该满足、merit 却很大（>0.1），
就是符号写反了。修完后本项目 MTF@35 从 0.006 直接跳到 0.34。

## 验收函数分支写反会静默丢解

「达标优先」的排序函数里，passing / not-passing 两个分支写反，
会导致**达标解被不达标解击败**，最后保存的是垃圾。
本项目实测：MTF@35=0.3362 的解被 MTF@35=0.008 的解淘汰。

**防御**：每次优化后打印前 3 名的 (mtf35, rise, spot)，肉眼确认排序方向。

## 优化器工具没关闭 → 之后所有优化永久失效（2026-12-05）

`Tools.OpenLocalOptimization()` 返回的对象如果没 `Close()`，
**下一次调用会返回 None**，然后 `tool.Algorithm` 抛 AttributeError，
之后所有优化调用全部失败，直到重启 OpticStudio。

```python
# 正确写法：finally 里关闭，且超时后先 Cancel
tool = None
try:
    tool = system.Tools.OpenLocalOptimization()
    if tool is None:
        raise ToolError('optimization', '优化器打不开（上次没正常关闭）')
    tool.Algorithm = ...
    tool.Cycles = ...
    status = tool.RunAndWaitWithTimeout(timeout_s)
finally:
    if tool is not None:
        if bool(tool.IsRunning):     # 超时后后台还在跑
            tool.Cancel()
            tool.WaitForCompletion() # 必须等它真停下
        tool.Close()
```

**两个坑叠在一起**：① 不写 finally → 异常时漏关；② 只写 Close 不够 ——
`RunAndWaitWithTimeout` 超时后**后台优化仍在跑**，Close 只断句柄，工具仍被占用。
必须先 `Cancel()` + `WaitForCompletion()` 再 `Close()`。

## 变量太多时单轮优化会慢到不可用

63 个变量（7 个面 × 9 个参数）时单轮优化要 **4 分钟**，且极易失败。
经验值：**单次优化控制在 20–30 个变量以内**，需要更多自由度就分阶段放开。

## MTFT/MTFS 采样不足会返回假 0（2026-12-06，害了两天）

`MTFT`/`MTFS` 的 `Param1` 是采样档位。**用 1（32×32）时，像差较大的视场会返回 0**，
而不是真实 MTF。实测同一个视场：

| Param1 | 返回值 |
|---|---|
| **1** | **0.0（假）** |
| 3 | 0.4044 |
| 4 | 0.4040 |
| 8 | 0.4037 |

而 `be.mtf()` 的 FFT 分析对同一视场给出 0.403 —— 完全正确。

**危害**：这个假 0 在评价函数里变成「目标 0.42、实际 0」的巨大误差，
单项贡献 14/100，**主导整个 merit 并把优化器引向错误方向**。
表现是：merit 一直在降，但实测 MTF 一路掉到 0.01，全部回滚。

**修法**：

```python
# 错误：field 6 会返回假 0
op.add('MTFT', target=0.42, weight=10, cells={'Param1':1,'Param2':0,'Param3':6,'Param4':35.0})

# 正确：采样 >= 3
op.add('MTFT', target=0.42, weight=10, cells={'Param1':3,'Param2':0,'Param3':6,'Param4':35.0})
```

**防御性检查**：建完评价函数后，遍历所有 MTF 操作数，
任何 value <= 1e-9 的都是可疑的（真实 MTF 不会精确为 0）：

```python
ops = backend.list_operands()['operands']
ghosts = [o for o in ops if str(o['type']).startswith('MTF') and (o['value'] or 0) <= 1e-9]
assert not ghosts, '有幽灵 MTF 操作数，检查采样设置'
```

本项目修完后，同一套变量和 merit，第 1 轮就让 MTF@35 从 0.3412 升到 0.3557。

## list_operands 必须用 1-based 索引

Zemax 的 `MFE.GetOperandAt(i)` 是 **1-based**。写成 `range(NumberOfOperands)` 会：
- 漏掉最后一个操作数；
- 读到索引 0（无效），返回 BLNK/nan。

正确：`for i in range(1, mfe.NumberOfOperands + 1)`。

**症状**：读操作数值全是 None/nan，误以为操作数没生效。

## 任一视场 value=0 → merit 9e9 → 优化器 FailedToStart（2026-12-06，ZMX01 卡了 3 轮）

MTFT/MTFS/RSCE 这类像质操作数，只要**某一项 value=0**（该视场没光线，或 MTF 采样不足返回假 0），
`CalculateMeritFunction()` 就返回 **9e9**，DLS 直接 `FailedToStart`，**所有变量一个都不动**
（表现：连续多轮 `verdict=stable`、merit 纹丝不动）。

- 别把它当"已经到局部最优"——先看 `list_operands` 里有没有 value=0 的项。
- 修复：恢复阶段**排除死光视场**（先 f1-f5 恢复，再纳入 f6）；MTF 采样 Param1 提到 >=3。
- 工具：`check_merit` 现在会报 `ghost_operand`（critical），`optimize` 的 G2 门会据此拒绝。

## 长优化会把 OpticStudio 的 IPC 连接跑死（2026-12-06）

单进程连续优化次数多了（约 >6 次长 `RunAndWaitWithTimeout`），pythonnet 的 IPC 管道会断：
`管道已结束` / `连接到的 IPC 端口失败`。之后同一进程内所有 API 调用都失败。

- 后端 `optimize` 的 `finally` 已做 Cancel+Wait+Close（防优化器泄漏），但**防不住 IPC 本身崩**。
- 正确做法：**短周期 + 存盘 + 跨进程续跑**。每次调用只跑 1 个 `Fixed_50_Cycles`（<=130s），
  用 `optimize(..., save_after="work.zmx")` 一步存盘退出；下一次进程 `load_design` 续跑、
  重跑同一 merit 配方。**不需要裸调后端**——`optimize` 的 `save_after` 就是为此加的。
- 别指望"一个大 timeout 跑完"——`timeout_s` 越大，IPC 崩的概率越高。

## 拆分/加片会丢胶合界面光焦度，必须先"恢复"再优化（2026-12-06）

把胶合双片拆成「场镜 + 空气 + 目镜」，或插入第三片，会改变光焦度：
- 胶合界面 `(n2-n1)/R` 的光焦度在拆开后变成两个 glass-air 面，光焦度翻倍；
- 直接插面会让系统严重离焦（spot 从 9µm 跳到 90µm），**优化器从离焦态收敛不回来**。

正确顺序：**先 flatten 新面 + 只优化 RSCE/后焦把系统拉回可追迹、EFL 锁定，再加 MTF**。
且恢复阶段要分级纳入视场（见上一条），否则死视场让 merit 9e9。
