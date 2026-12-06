# 排障手册

> 按"症状 → 先查什么 → 怎么修"组织。每条都尽量给出可执行的检查命令。

## A. 连不上 / 起不来

### A1 `Failed to initialize pythonnet` / `拒绝访问`

    Failed to initialize pythonnet: System.TypeInitializationException
    System.ComponentModel.Win32Exception: 拒绝访问。

- **原因**：受限沙箱拒绝 pythonnet 枚举进程模块（`OpenProcess`）。
- **修**：在完整权限的终端运行；或在 DSH 里用 `sandbox_permissions=danger-full-access`。
- 与 Zemax 安装无关，别去重装。

### A2 `CreateNewApplication()` 返回 None 或卡住

- 先确认没有残留实例：`taskkill /F /IM OpticStudio.exe`
- 再确认许可：`app.IsValidLicenseForAPI` 必须为 True。
- 单座位：不要并发跑两个脚本。

### A3 `Initialize()` 无参返回 False

用安装目录初始化：`Initialize(r"C:\Program Files\Zemax OpticStudio")`。

### A4 退出时打印 `由于 Exception.ToString() 失败，因此无法打印异常字符串`

- **无害**。这是 .NET/CLR 在进程退出时清理异常对象的框架级提示，不是项目错误。
- 只要前面的 `EXIT 0` / `SELFTEST OK` / `N passed` 正常，忽略即可。

## B. 文件与路径

### B1 优化到一半卡死、日志停住、OpticStudio 进程消失

- **先查路径是否含中文/空格**。实测中文目录会让 DLS 阶段卡死。
- 修：把工作文件放到纯 ASCII 路径（如 `cases/X/02_code/work.zmx`）。

### B2 `LoadFile` 成功但 `describe` 数据不对

- 确认加载的是**副本**不是原件；确认 `system.UpdateStatus()` 已调用。
- 面号从 0 开始；`LDE.NumberOfSurfaces` 是面数（最大索引 = 面数-1）。

### B3 保存后重新打开，结果不一样

- 检查是否只 `SaveAs` 了内存态但没关分析窗口（不影响数值，但会残留）。
- 检查是否有 `*_HAMMER.ZMX` 之类的副产物被误当成结果。

## C. 优化

### C1 `optimize` 报 `gate`（G2：check_merit 未通过）

`optimize` / `hammer` 前置跑完整 `check_merit`，有 critical 会**直接拒绝、不碰设计**，
明细在 `error.details.critical` 里。先调 `check_merit` 看每条 finding 的 `fix`：
常见 critical 是空评价函数、无变量、MTFT/MTFS target=0、OPDX 主光线单点、
merit≥1e8、F#≥1e4（追迹已死）。修完再优化。

### C2 merit 降了但 MTF 没变好

- 看操作数 `Contribution` 排序：是不是边界项在主导。
- 看变量是否到了边界（钳制后 merit 反弹 = 变量在"用不可制造的自由度"）。
- 看是不是只有中心视场变好（边缘权重不够）。

### C3 优化后厚度为负 / 面相交 / 元件薄如纸

- 缺边界约束。加 `MNCT`/`ETGT`/`ISNA`，或在外层钳制。
- 折转系统（厚度为负）钳制时要**保持符号**。

### C4 DLS 一动不动

- 变量数为 0（忘了 MakeSolveVariable）。
- 评价函数不可达（target 太理想）。
- 所有变量都在边界上。

### C5 Hammer 超时 / 没效果

- Hammer 很慢，且只在 DLS 收敛点附近有效。先确保 DLS 已收敛。
- 无变量时 Hammer 直接 `FailedToStart`。

### C6 全视场 MTF 一起归零

**先怀疑离焦**，不是像差：

- 在目镜/望远系统里，物方移动 0.1 mm 就能让 MTF 归零。
- 做一次对焦扫描（改目镜前空气间隔，看轴上 MTF），找到峰值再继续。
- 若峰值仍然低 → 才是像差问题。

### C7 只有边缘视场差

- 场曲/像散/彗差；看场曲图、看边缘视场的点列图形状。
- 加视场权重、加场曲补偿、或改结构（例如调整光焦度分配）。

### C8 换材料后 F/# 变成 10000，所有分析返回空

- **不是系统太慢，是追迹完全没跑起来。** 10000 是 Zemax 的"无效"哨兵值。
- 先查玻璃目录：`system.SystemData.MaterialCatalogs.GetCatalogsInUse()`。
- 材料在未加载的目录里（例如 N-SF6 属于 SCHOTT）时，解析失败**不报错**，只让追迹全失败。
- 修：`AddCatalog("SCHOTT")` + `UpdateStatus()`，再确认 F/# 不再是 10000。

### C9 某些视场的 `spot RMS = 0`

- **0 不是"像质完美"，是"没有光线到达像面"。**
- 逐视场检查：`spot()["per_field"][i]["rms_um"] > 0`。
- 有视场为 0 时，任何 merit 都不可信（该视场要么算 9e9、要么被跳过）。
- 常见原因：真实镜片替代理想面后接不住大视场；面号/口径错位；光阑位置不合理。

### C10 merit 恒为 9e9，变量完全不动

- 评价函数里有**非法项**。9e9 是 Zemax 的错误哨兵。
- 定位法：清空 merit → 逐个 `AddOperand` → 每加一个 `CalculateMeritFunction()`。第一个让值变 9e9 的就是它。
- 高频原因：某视场无光线（见 C9）；约束操作数区间写反（如 `MXCT -1.5` 与 `MNCT -60` 顺序错）；
  折转系统里用正数约束负厚度（见 C3）。

### C11 把 PARAXIAL 理想面换成真实镜片后，边缘视场丢光

- 理想面（`TYPE PARAXIAL`）**没有真实几何**，光线按薄透镜公式数学偏折，不受口径与球差限制。
- 真实球面接不住大视场：实测口径放大 6 倍（8.5→50 mm）**毫无改善**，渐晕因子为 0。
- 修：改偶次非球面（`TYPE EVENASPH`）并**实际优化系数**——系数全 0 等价于球面，不会有任何改善。
- 若仍不够，考虑加一片（场镜）把大角度光线先拉回来。

### C12 用 MTFT 做 merit，merit 降了但 MTF 反而崩

- **target 设错了。** MTFT 的 target 必须设 **0**（表示越大越好）。
- 设成目标值（如 0.40）时，优化器会牺牲最差视场换取其余视场超标：
  超过 target 只按平方计罚，比把 0.03 拉到 0.33 便宜。
- 实测：target=0.40 的一轮，merit 0.0324→0.0213（看着变好），实际 MTF@35 最低值 0.4009→0.0322。

### C13 折转系统上 `design_loop` 每轮都回滚、什么都不改

- 先跑 `run_gates` 看 `critical_count`。折转系统（反射镜后光沿 −Z）的厚度**合法值就是负的**。
- 老版本质量门假定正号合法，会把整条光路判成 38 个 critical，`design_loop` 因此判定每轮都退化。
- 1.2.0 起质量门按**逐面期望符号**判断（遇 MIRROR 翻转），此问题已修。
- 自查：`F/#` 是不是 10000、`merit` 是不是 9e9、每个视场 `rms_um` 是否 > 0。

## D. 测量

### D1 MTF 曲线读出来是 0

- 频率超过截止频率（`1/(λ·F/#)`）。
- 系统严重离焦或光线追迹失败（看 spot 是否也爆掉）。

### D2 Spot 的逐波长数据全都一样

多波长时 `GetRMSSpotSizeFor(field, wave)` 返回的是复合值，本机无法拆分。
报告里标 `composite=True`，不要伪造逐波长数据。

### D3 波前 Strehl 和 Zemax 界面对不上

我们用的是 Marechal 近似（`exp(-(2π·RMS)²)`)，标 `ESTIMATE`。以 Zemax 的
Strehl 分析为准。

### D4 MTFT 操作数读数与 FFT 分析对不上

- 先看 **Param2**：`0` = 多色加权（与 FFT 分析一致），`1` = 仅主波长（乐观约 0.03）。
- 即使都用多色，操作数与分析仍可能差 0.01 量级（采样不同）。
- **验收一律以 FFT MTF 分析曲线为准**，操作数只作优化代理。

## E. 报告与验收

### E1 "EFL 200 达标"但全系统焦距不是 200

确认用的是 `EFLY(起,止)` 而不是 `EFFL`。前者是子组焦距。

### E2 结构 diff 发现改了不该改的面

- 变量设置时把区间外的面也 MakeSolveVariable 了。
- 或者优化器改动了孔径/视场/波长（不该发生，但要 diff 验证）。

### E3 数字对不上

以你自己落盘的验收记录为准；报告里的每个数字都要能追溯到一次 `diagnose` 测量。
