# vendor/ — 受控的第三方脚本副本

这里只放**零依赖、已验证、许可清晰**的第三方代码，每个文件都带来源注释。
不放：需要 numpy 的、许可不清的、C# 的、只作参考的。

## 已收录

| 路径 | 来源 | 许可 | 用途 | 验证 |
|---|---|---|---|---|
| `vendor/optical_design/_lib/optics.py` | tangericm/optical-design | MIT | 闭式光学公式；本项目用 `mtf_cutoff_cyc_per_mm` / `mtf_diffraction` 算衍射上限 | `tests/test_limits.py` 对齐解析值（F/17.555@50 lp/mm → 0.414） |
| `vendor/optivibe/mc_stats.py` | chuang44-tiff/optivibe-mcp | Apache-2.0 | Wilson 置信区间；公差良率统计（后续 tolerance 阶段） | `tests/test_limits.py` 校验 `wilson_interval(45,50).point == 0.9` |

## 明确没有收录（以及原因）

| 项目 | 内容 | 为什么没进 vendor |
|---|---|---|
| optiland | zmx IR、色散、圆锥求交 | 主体依赖 numpy；本项目主链要求零依赖 |
| DCC-Lab/RayTracing | ABCD 矩阵追迹 | 绘图与部分模块依赖 numpy/matplotlib |
| optiforge | SQLite 工作流状态机 | 与现有 `domain/loop.py` 职责重叠，引入会出现两套状态机 |
| kicad-mcp-pro | 质量门 / 错误契约 | **AGPL-3.0**，只借鉴模式，不复制代码 |
| webworn/zemax-mcp-server | 设计 SOP 文档 | 仓库无许可证，不复制 |
| zym / jaruiz OpticStudioMCPServer | C# 实现 | 语言不兼容，只读算法思路 |
| pyoptools | 光学库 | GPL-3.0，与 MIT 不兼容 |
| 3doptix/skills、MCP-CodeV | 云端 / Code V | 与本项目目标不同 |

完整清单与逐项结论见 `docs/source_projects.md`。

## 使用规则

1. **加文件前先验证**：能在本机跑、结果对得上已知值，才进来。
2. **必须带来源头注释**（项目名 + 原路径 + 许可）。
3. **必须同步更新本表**与 `docs/source_projects.md`。
4. 许可不兼容（GPL/AGPL）的代码**一律不复制**，只借鉴思路并注明。
