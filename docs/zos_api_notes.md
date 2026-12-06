# ZOS-API 实测笔记

> 本文件记录的是**本机 OpticStudio 18.9.0.0（2024 R1）** 的真实行为，不是官方文档摘抄。
> 版本不同可能变化；遇到差异用 `list_enum_members` / `capability_probe` 重新确认。

## 0. 2026-12 补充实测（真实设计任务中踩出来的，最重要）

这一节是跑真实优化时踩出来的，优先级高于后面的通用笔记。

### 0.1 pythonnet 在受限沙箱里起不来

现象：

    Failed to initialize pythonnet: System.TypeInitializationException ...
    System.ComponentModel.Win32Exception: 拒绝访问。
    at System.Diagnostics.ProcessManager.OpenProcess(...)

原因：pythonnet 的 WindowsLoader 要枚举进程模块，受限沙箱拒绝 OpenProcess。
对策：在**完整权限**的终端/进程里运行（本项目在 DSH 里用 full-access 执行）。
这**不是** pythonnet 或 Zemax 的安装问题。

### 0.2 OpticStudio 对非 ASCII 路径不稳定

把工作文件放在 `cases/.../02_过程代码/work.zmx` 时，优化会在 DLS 阶段**卡死**
（进程还在、日志停在 "variables=N"、OpticStudio 进程消失）。
换成 `02_code/work.zmx` 后同一脚本 23 秒跑完一个 cycle。

**结论：给 Zemax 的文件路径一律用 ASCII**（目录名、文件名都不要中文/空格）。
文档、报告可以用中文，机器路径不要。

### 0.3 单实例 + 超时要能收尸

- `CreateNewApplication()` 每次起一个新实例；上一个没关干净会互相干扰。
- 卡死时先 `taskkill /F /IM OpticStudio.exe`，再重跑。
- 用 `RunAndWaitWithTimeout(seconds)`，不要用无超时的 `RunAndWaitForCompletion`。
- 后台跑长任务时，**不要用 `| tail`** 之类的管道看进度（会缓冲到进程结束），
  改成写日志文件再读文件。

### 0.4 EFLY/EFLX 的面区间参数（关键）

`EFLY` 的 Param1 / Param2 就是**起始面 / 结束面**。实测 `EFLY 26 32` 返回
26..32 面组的焦距（基线 141.65 mm）。想约束"某几面组成的子组焦距"，这是正确做法；
`EFFL` 只能算全系统。

### 0.5 操作数值要算过才有

`operand.Value` 在 `CalculateMeritFunction()` 之前可能是 0。读值前先算一次：
`mfe.CalculateMeritFunction()`（本项目 `merit_value()` 内部会做）。

### 0.6 性能基线（本机，1262 个操作数 / 15 个变量）

| 操作 | 耗时 |
|---|---|
| 启动 + LoadFile | 18~23 s |
| DLS 1 cycle | ~23 s |
| DLS 10 cycles | 165~185 s |
| FFT MTF 一次 | 2~4 s |
| Spot 一次 | 2~3 s |

规划优化预算时按这个估：**10 cycles ≈ 3 分钟**。

### 0.7 目镜/望远系统的对焦敏感度是"针尖"

实测：物方空气间隔改 5 mm，轴上 MTF 从 0.26 掉到 0.00。
所以这类系统不能指望 DLS 自己找焦点，必须**外层做对焦扫描**（见
`ARCHITECTURE.md` 4.2）。判断依据：轴上 MTF 全视场一起归零 = 离焦；
只有边缘视场差 = 像差/场曲。

### 0.8 模型玻璃 nd=1 的平板

有些系统的平板面写成 `H-TF3L` 但 nd=1（模型玻璃），光学上等于空气平板。
对这种面：**改曲率没有光学意义**（只改几何），优化时会白送一个自由度。
处理：只放开它的厚度，曲率固定为平面。

---

# ZOS-API 实测笔记

> 本文件记录的是**本机 OpticStudio 18.9.0.0** 的真实行为，不是官方文档摘抄。版本不同可能变化；遇到差异用 `list_enum_members` / `capability_probe` 重新确认。

## 1. 连接

```python
import pythonnet
pythonnet.load("netfx")
import clr
clr.AddReference(r"C:\Program Files\Zemax OpticStudio\ZOSAPI.dll")
clr.AddReference(r"C:\Program Files\Zemax OpticStudio\ZOSAPI_Interfaces.dll")
from ZOSAPI_Connection import ZOSAPI_Connection
app = ZOSAPI_Connection().CreateNewApplication()
```

- `pythonnet.load("netfx")` 必须在 `clr.AddReference` 之前；否则可能加载失败。
- `ZOSAPI_NetHelper.dll` 不是必需；直接引用安装目录 DLL 即可。
- `app.IsValidLicenseForAPI` 必须为 `True`。
- `app` 没有 `ZemaxVersion` / `Version` / `ApplicationVersion` / `SerialNumber` 属性；版本从 `OpticStudio.exe` 文件版本读。

## 2. 面表 / 光阑

- `LDE.StopSurface` **只读**。设置光阑必须：

```python
for i in range(1, LDE.NumberOfSurfaces - 1):
    LDE.GetSurfaceAt(i).IsStop = (i == stop_index)
```

回读 `LDE.StopSurface` 校验。

- `surface.Material`、`surface.Coating` 可写。
- 改面型：`ChangeType` 接受 `ISurfaceTypeSettings`，**不是枚举**。正确用法（实测）：
  `surf.ChangeType(surf.GetSurfaceTypeSettings(enum))`。枚举名以
  `list_enum_members("SurfaceType")` 为准（如 `EvenAspheric`，不是 `EvenAsphere`）。
  改完 `UpdateStatus()`，再回读 `TypeName` 校验。工具：`set_surface_type`。
- `LDE.InsertNewSurfaceAt(index)` / `RemoveSurfaceAt(index)` 存在；插入/删除后所有面号可能移动，必须重建 merit。

## 3. 视场 / 波长

- `Fields.DeleteAllFields()` 会保留 1 个视场；`AddField(0, y, weight)` 正常。
- `Fields.SetFieldType(enum)` 正常。
- `Wavelengths` **没有** `DeleteAllWavelengths`。要：

```python
while Wavelengths.NumberOfWavelengths > 1:
    Wavelengths.RemoveWavelength(Wavelengths.NumberOfWavelengths)
Wavelengths.GetWavelength(1).Wavelength = ...
Wavelengths.GetWavelength(1).Weight = ...
```

- 波长单位 μm。

## 4. 一阶量

`LDE.GetFirstOrderData()` 返回 5 个 float 的 tuple：

```text
(EFL, F#, BFL, 前焦距/像距, 0.0)
```

Cooke 实测：`(49.99998, 4.99999, 4.9782, 18.1985, 0.0)`。没有命名属性，按位置解释。

## 5. 点列图

```python
analysis = system.Analyses.New_Analysis(AnalysisIDM.StandardSpot)
analysis.WaitForCompletion()
results = analysis.GetResults()
spot = results.SpotData
rms = spot.GetRMSSpotSizeFor(field, wave)   # 1-based
geo = spot.GetGeoSpotSizeFor(field, wave)
```

- 返回单位 μm。
- **多波长时**：对每个 `wave` 返回同一个复合 RMS（不是单波长值）。本项目 `spot` 在 `NumberOfWavelengths > 1` 时只报一个 `composite=True`，不伪造逐波长数据。
- 单波长时逐波长有意义。

## 6. FFT MTF

```python
analysis = system.Analyses.New_Analysis(AnalysisIDM.FftMtf)
results = analysis.GetResults()
for i in range(results.NumberOfDataSeries):
    series = results.GetDataSeries(i)
    x = list(series.XData.Data)      # 频率，长度 300
    y = series.YData                 # IMatrixData
    # y.Rows = 频率点数，y.Cols = 曲线数（0=切向，1=弧向）
    value = y.GetValueAt(freq_index, 0)
```

- **不要**把 `YData` 当成 `[曲线, 频率]`；本机是 `[频率行, 曲线列]`。
- `series.Description` 是视场描述（如 "视场: 14.00 (度)"）。
- Cooke 实测 MTF@50：轴上 0.385/0.385，14° 0.063/0.202，20° 0.087/0.147（切/弧）。

## 7. 波前

`WavefrontMap`：

```python
grid = results.GetDataGrid(0)
values = grid.Values          # double[,]，本机 64x64
Nx, Ny = grid.Nx, grid.Ny
Dx = grid.Dx                  # 0.031746
MinX = grid.MinX              # -1
```

- 本项目直接统计网格 RMS/PV；单位标 `waves`。
- Strehl 用 Marechal 近似 `exp(-(2π RMS)^2)`，标 `ESTIMATE`，不是引擎的 Strehl。
- 实测 Cooke：RMS≈0.1832、PV≈0.6433 waves（不同归一化设置可能变化，报告以当次为准）。

## 8. 场曲/畸变

`FieldCurvatureAndDistortion` 的 `YData`：Rows=101、Cols=5；第 5 列（index 4）是"畸变"百分比。取每行最大绝对值。

Cooke 实测最大 |畸变|≈0.0642%。

## 9. 包围能量

`GeometricEncircledEnergy`：`YData.Rows=396`、`Cols=1`；`XData` 是半径，`GetValueAt(row,0)` 是能量比例。按目标 fraction 线性插值半径。

## 10. 相对照度

`RelativeIllumination` 在 Cooke 上返回 0 个 series（本机/本设置不可用）。本项目返回：

```json
{"per_field": [], "min": null, "value_basis": "INDETERMINATE"}
```

不要把它当成 0 或 100%。

## 11. 评价函数

- `MFE.GetOperandValue(i)` 在本机签名不匹配（`No method matches`）；读 `operand.Value` / `operand.Contribution`。
- `MFE.DeleteAllRows()` 可用。
- `MFE.RemoveOperandAt(i)` 可用；倒序删安全。
- `MFE.AddOperand()` 后 `operand.ChangeType(enum)`；`Target`/`Weight` 可写。
- 操作数列标题（Param1..8 含义）随操作数变化，用 `operand_schema` 动态查：插入临时操作数 → 读 `operand.GetOperandCell(...)` / 表头 → 删除。

## 12. 优化向导（已从后端删除）

`SEQOptimizationWizard2` 曾被封装成 `wizard()` + `prune_merit()`，2026-12-06 删除：
它一次塞进几百个默认操作数，其中 `MXCA` 把最后一片玻璃到像面的后焦当成超厚空气
（Cooke 后焦 42.2 mm 被判 42 mm > 8 mm，contrib≈100），压住真正的像质项；
`AirEdgeThickness`/`GlassEdgeThickness ≤ 0.1` 还会静默回退到 20 环。
**不要重新封装它**——评价函数必须用 `add_operand` 逐项写出来。

## 13. 优化工具

```python
tool = system.Tools.OpenLocalOptimization()
tool.Algorithm = OptimizationAlgorithm.DampedLeastSquares
tool.Cycles = OptimizationCycles.Fixed_10_Cycles
status = tool.RunAndWaitWithTimeout(180)
succeeded = tool.Succeeded
tool.Close()
```

- `OptimizationCycles` 成员：`Automatic`、`Fixed_1_Cycle`、`Fixed_5_Cycles`、`Fixed_10_Cycles`、`Fixed_50_Cycles`、`Infinite`。
- `Hammer`：`OpenHammerOptimization()` 没有 `Cycles`，只有 `RunAndWaitWithTimeout`；无变量时 `FailedToStart`；Cooke 11 变量 378 操作数 120 s 超时；会自动生成 `*_HAMMER.ZMX`。
- `OpenQuickFocus()` 可用。
- `OpenScale()`：`ScaleFactor`、`RunAndWaitForCompletion`（没有 `Factor`）。
- `OpenRMSSpotRadiusCalculator()`：`RMSSpotRadii` 是 `System.Double[,]`；`NumberOfRings/Arms` 可能只读，赋值要 try/except。

## 14. 分析关闭

每个 `New_Analysis` 后必须 `Close()`，否则 OpticStudio 会累积分析窗口，长循环可能变慢/崩溃。本项目所有测量都在 `finally` 里 `Close()`。

## 15. 版本

```text
OpticStudio.exe 文件版本：18.9.0.0
ZOSAPI.dll：20480 B
ZOSAPI_Interfaces.dll：542720 B
ZOSAPI_NetHelper.dll：6144 B（Documents\Zemax\ZOS-API\Libraries）
```

目录名 `Zemax OpticStudio` 不含年份，不能靠目录名判断版本；用文件版本或 `help > about`。

## 16. 波前项的正确用法与 EFLY 持久性（2026-12-04 实测）

实测有效的组合（MTF@30 全视场≥0.33）：

1. `clear_merit()`，然后**逐项** `add_operand` 加 `RWCE`（全光瞳，一个操作数覆盖整个光瞳）。
   不要用 `OPDX` 配 Px=Py=0——那只约束主光线（参考点自身），等于没约束，会把系统优化崩。
2. 边界项自己按玻璃/空气显式加 `MNCT`/`MXCT`，并且**按有符号厚度**给 target
   （−Z 系统要写负值，区间 `[lo, hi]` 映射成 `MNCT(-hi)` / `MXCT(-lo)`）。
   长间隔与折转系统里写反的边界项会让 merit 固定为 `9e9`、变量完全不动。
3. 加 `EFLY(26,32)`，权重 1000；随后每轮独立读取并检查它。
4. 所有变量只在授权面 26..32 内设置，区间外先全部 `fixed`。

注意：`list_operands()` 的 `cells` 只在 `with_cells=True` 时返回；默认调用没有 `cells` 键。
读取 EFLY 前先 `CalculateMeritFunction()`，并精确筛选 `type == "EFLY"` 与 Param1/Param2，
不要用 `startswith("EFL")`（会混入 EFFL），也不要用未经计算的 `Value`。

OPDX 的真实列：Param1 为空，Param2=波长，Param3=Hx，Param4=Hy，Param5=Px，Param6=Py。
不要凭记忆把视场写到 Param2。MNCT/MXCT 的真实列是 Param1=面1、Param2=面2；
目标值通过 Target 设置，不能用正数边界去约束折转系统的负 DISZ。

MTFT/MTFS 操作数与 FftMtf 分析曲线读数不同。优化器可以用操作数作快速代理，
但最终验收必须用独立的 FFT MTF 分析，并固定频率、视场、波长与采样。

## 17. 厚度约束操作数的有符号语义（2026-12-04 实测）

在折转系统（厚度为负）里实测：

| 操作数 | target | 该面厚度 | merit 贡献 | 结论 |
|---|---:|---:|---:|---|
| MXCT | −2.0 | −30.754 | 0.0000 | 满足：−30.754 ≤ −2 |
| MXCT | −100.0 | −30.754 | 69.2464 | 违反：−30.754 > −100 |
| MXCT | −2.0 | +7.178 | 9.1776 | 违反：+7.178 > −2 |
| MNCT | −100.0 | −30.754 | 0.0000 | 满足：−30.754 ≥ −100 |
| MNCT | −10.0 | −30.754 | 20.7536 | 违反：−30.754 < −10 |

**结论：MXCT/MNCT 按有符号厚度比较，不是绝对值。** 因此在负厚度系统中：

- `MXCT target = −t_min` → 强制 |t| ≥ t_min 且符号为负；
- `MNCT target = −t_max` → 限制 |t| ≤ t_max。

早期脚本用正数 target 去约束负厚度，导致边界永远处于违反状态，merit 被压成 `9e9`。

## 18. 玻璃目录缺失会让整个光线追迹静默失败（2026-12-04 实测）

**现象**：把一面材料设成 `N-SF6`（SCHOTT 目录），所有分析都返回空：

```
first_order  -> F# = 10000.0, BFL = 10000.0      # 10000 是"无效"哨兵值
spot         -> results.SpotData is None
mtf          -> NumberOfDataSeries = 0
```

**原因**：系统 `GCAT` 只加载了 CDGM 目录，`N-SF6` 无法解析。
材料解析失败不会报错，只会让所有光线追迹失败，表现为 F/#=10000。

**诊断**：

```python
cats = system.SystemData.MaterialCatalogs
print([str(x) for x in cats.GetCatalogsInUse()])     # 实际加载的目录
print([str(x) for x in cats.GetAvailableCatalogs()]) # 可加载的目录
```

**修复**：

```python
system.SystemData.MaterialCatalogs.AddCatalog("SCHOTT")
system.UpdateStatus()
```

**判据**：换材料后先看 `F#` 是否还是 10000。是 → 目录问题，不是几何问题。

> 教训：F/#=10000 不是"系统太慢"，而是"追迹完全没跑起来"。
> 遇到这个值，先查材料目录，再查光阑，最后才怀疑几何。

---

## 19. PARAXIAL 理想面不能直接换成真实镜片（2026-12-04 实测）

**背景**：某些设计用 `TYPE PARAXIAL` 面代表理想透镜（`PARM1` = 焦距）。
它**没有真实几何**：光线在它上面按薄透镜公式"数学地"偏折，不受口径、球差、通光范围限制。

**实测差异**（同一系统，只把 33 面从 PARAXIAL 换成真实球面）：

| | PARAXIAL | 真实球面 |
|---|---|---|
| 视场 1–3 | 正常 | 正常 |
| 视场 4–6 | 正常 | **光线全部丢失（spot RMS = 0）** |
| 口径放大到 50 mm | — | **无改善** |
| 渐晕因子 | 0 | 0（不是渐晕）|

**结论**：

1. 真实球面在极端视场下无法提供理想面那种"无限偏折能力"；
2. `spot RMS = 0` 表示**没有光线到达像面**，不是"像质极好"；
3. 口径不是瓶颈——放大 6 倍无任何变化；
4. 解决办法：改用偶次非球面（`TYPE EVENASPH`）并**实际优化非球面系数**。
   系数全 0 的非球面等价于球面，不会有任何改善。

**验证方法**：换面型后立刻跑 `spot()`，检查 `per_field[].rms_um > 0` 的视场个数。
个数少于视场总数就说明有视场丢光，此时任何 merit 都不可信。

---

## 20. EFLY 在结构不合法时返回 nan，且不报错（2026-12-04 实测）

**现象**：`EFLY` 操作数的 `Value` 是 `nan`，但 `CalculateMeritFunction()` 返回 0.0，
看起来"正常"，实际上这个操作数完全没起作用。

**实测**：在 33 面为 PARAXIAL 的原始系统里，`EFLY(26,32)` 返回 141.65（正常）；
把 33 面换成真实面后，`EFLY` 从 (26,32) 到 (33,34) **全部返回 nan**，而整系统 `EFFL` 仍然正常。

**判断**：

- `EFFL`（全系统）正常 ≠ `EFLY`（子区间）可用；
- 子区间跨越了"非标准面型"（PARAXIAL / 坐标折转 / 模型玻璃）时，近轴追迹可能失败；
- `nan` 不会让 merit 变 9e9，会静默失效——必须显式检查 `math.isnan(value)`。

**替代测量法：截断法**。要测 26..32 组的焦距，把 33 之后全部删掉，
剩下系统的 `EFFL` 就是该组焦距。比 EFLY 可靠。

---

## 21. 评价函数单元格的 DataType 不一定是数值（2026-12-04 实测）

同一段代码在不同系统里表现不同：`GetOperandCell(col).DataType` 有时是 `Integer` / `Double`，
有时是 `String`。直接写 `IntegerValue` 会抛：

```
System.ArgumentException: Expected Integer, got 'String'
```

**稳妥写法**：

```python
def cell_set(row, enum_type, key, value):
    c = row.GetOperandCell(getattr(enum_type, key))
    dt = str(c.DataType)
    if "Integer" in dt:
        c.IntegerValue = int(value)
    elif "Double" in dt or "Real" in dt:
        c.DoubleValue = float(value)
    else:
        c.Value = str(value)   # String 单元格只能写字符串
```

---

## 22. MTFT/MTFS 的 Param2：0 = 多色，1 = 主波长（2026-12-04 实测）

同一视场、同一频率，两种设置的读数不同：

| 设置 | field6 MTFT | field6 MTFS |
|---|---:|---:|
| Param2 = 0（多色加权）| 0.3151 | 0.3132 |
| Param2 = 1（仅主波长）| 0.3394 | 0.3289 |
| FFT MTF 分析（多色）| 0.3035 | 0.3020 |

**结论**：

- 验收口径是 FFT MTF 分析（多色）→ 优化时必须用 `Param2 = 0`；
- 用 `Param2 = 1` 会乐观约 0.03，正好是"差一点点达标"的那种误差；
- 操作数与分析仍有小差异（0.315 vs 0.304），最终验收**必须**以分析曲线为准。

## 24. MTFT/MTFS 的 target 语义（2026-12 实测更正）

merit = sqrt(Σw(v−t)²/Σw)，即 **|v − target|** 的加权 RMS。**target 是期望值，不是 0。**

单操作数实测（field6 @35 lp/mm，实测 MTF v=0.122）：

| target | 0.00 | 0.10 | 0.20 | 0.33 | 0.50 | 1.00 |
|---|---:|---:|---:|---:|---:|---:|
| merit | 0.2492 | 0.1492 | **0.0492** | 0.0808 | 0.2508 | 0.7508 |

**设 target=0 会让优化器把 MTF 压向 0**（v=0 时 merit 最小）。
正确用法：`target = 需求值`（或略高于需求留余量），配合**最差视场加权**。

> 这条曾被写反（旧文档说"target 必须设 0"），已更正。

## 25. 多色 MTF 振荡的归因方法

多色 MTF 曲线出现局部上升时，先分清是**采样混叠**还是**色差**。

**最省事的判据**：把其它波长权重设 0，逐个波长算单色 MTF。

```python
wl = system.SystemData.Wavelengths
orig = [wl.GetWavelength(i).Weight for i in range(1, wl.NumberOfWavelengths + 1)]
for k in range(1, wl.NumberOfWavelengths + 1):
    for i in range(1, wl.NumberOfWavelengths + 1):
        wl.GetWavelength(i).Weight = 1.0 if i == k else 0.0
    system.UpdateStatus()
    payload = backend.mtf_curve(max_frequency=55.0)   # 单色曲线
for i in range(1, wl.NumberOfWavelengths + 1):
    wl.GetWavelength(i).Weight = orig[i - 1]
```

- 单色平滑、多色振荡 → **色差**。多色 MTF 是各单色曲线的加权和，
  而不同离焦量的单色曲线形状不同（对焦的是缓慢下降，离焦的是先降后升），
  加权和就会出现局部上升。
- 单色也振荡 → 采样不足（把 `FftMtf` 的 Sampling 调到 64/128）。

**再定量**：对每个波长扫后焦找最佳焦点位置，焦点偏移量之差就是轴向色差。
本项目实测 4.75–6.25 mm，而 f≈12mm 的单片镜理论值只有 0.47mm，
说明前组也贡献了色差。

**注意**：直接换玻璃不能验证色差——换玻璃会同时改变焦距，系统直接离焦，
必须重新优化才能比。要验证请用「波长组合」法，不要用「换玻璃」法。
