# ADR 0001：只保留 ZOS-API 单一真实后端

- 状态：已采纳
- 日期：2026-12-03

## 背景

上一轮项目同时提供 `zos`（ZOS-API）和 `python`（ABCD 近轴 + 坐标下降）两个后端，以便在无 Zemax 环境也能"跑出结果"。实测 `python` 后端：

- EFL 57.45 mm，而真实 Zemax 为 50 mm；
- spot / MTF / 波前不可用；
- 优化 verdict 基于近似 merit，容易让 agent 误以为设计成功。

## 决策

只保留 `zos` 真实后端。无 Zemax / 无 pythonnet / 无 API 授权时，明确返回 `backend_unavailable`，不提供替代引擎。

## 后果

- 正面：所有数字都可追溯到 OpticStudio，报告可信；agent 不会在假引擎上"成功"。
- 负面：无 Windows/Zemax 环境不能做真实设计；教学/演示需要本机安装。
- 未来若要跨平台，新增后端必须是**显式 ESTIMATE、只做一阶量**的窄后端，不能复用"全能近似"。

## 备选方案

1. 保留双后端，用 `backend=` 切换 —— 否决，近似结果误导风险大于便利。
2. 用 Optiland 作为 fallback —— 否决，折射率/面型/优化模型与 Zemax 不完全一致，仍会误导。
