# 已验证脚本（recipes）

这里的脚本都在**真机跑通过**，可以直接复制改参数用。
每个脚本顶部写清：干什么、前置条件、怎么跑、输出什么。

| 脚本 | 用途 | 需要 Zemax |
|---|---|---|
| `build_lib_eyepiece.py` | 把 ZEBASE 目镜反转+缩放后装进目标系统（含准直物距自动搜索）| 是 |
| `staged_optimize.py` | **分级优化引擎**：RSCE→RWCE→MTF 收尾，支持非球面系数变量，按最差视场自适应加权 | 是 |
| `connect_and_load.py` | 连接 OpticStudio、加载副本、打印结构摘要 | 是 |
| `set_variables.py` | 只在授权面区间内设变量，越界即报错 | 是 |
| `focus_scan.py` | 一维对焦扫描（强敏感系统必备）| 是 |
| `diff_prescription.py` | 结构 diff：验证"只改了授权面" | 否 |

> `staged_optimize.py` / `build_lib_eyepiece.py` / `set_variables.py` / `focus_scan.py`
> 直接操作 `backend.system`（ZOS-API 原生对象），**绕过工具层**。这是历史遗留：
> 它们验证过的能力（尤其非球面 PARM1-8 变量）当时工具层没有。
> 新工作优先走 MCP 工具；等 `set_variables` 补齐非球面能力后这些脚本应被淘汰。

约定：

- 所有脚本都要 **先复制再改**，绝不直接改原始镜头文件。
- 路径用 ASCII。
- 需要 Zemax 的脚本在受限沙箱里跑不了（pythonnet 被拦），要完整权限。
