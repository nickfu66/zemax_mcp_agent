# 可复用方法 → 已迁入工具层

原来的 `skills/recipes/` 脚本大多直接操作 `backend.system`（原始 ZOS-API），
agent 通过 MCP 一个都调不到。它们验证过的能力已经补进后端 + 工具，脚本本身删除。

| 原脚本 | 能力去哪了 |
|---|---|
| `staged_optimize.py` | `domain/recipes.py` + `apply_merit_recipe` + `set_variables` + `capture_state`/`restore_state` + `scan_start` |
| `set_variables.py` | `set_variables`（G3 授权门）|
| `focus_scan.py` | `scan_start`（一维/二维 probe 扫描）|
| `diff_prescription.py` | `diff_prescription` 工具 + `domain/diff.py` |
| `connect_and_load.py` | `load_design` + `describe_lens` |
| `build_lib_eyepiece.py` | 案例专用，已移入 `cases/ZMX01_.../work/`（私有，不入库）|

## 硬规则

**`skills/recipes/` 与 `cases/**/work/` 里不得出现 `be.system` / `backend.system`。**

凡需要原始 ZOS-API 的操作，要么补进 `backends/zos.py` 并暴露成工具，要么这个脚本删掉。
这条规则由 `tests/test_no_raw_zosapi.py` 强制。

约定：所有脚本都 **先复制再改**，绝不直接改原始镜头文件；路径用 ASCII。
