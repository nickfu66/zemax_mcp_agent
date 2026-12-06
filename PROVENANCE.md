# 来源与合规

## 1. 代码来源

- 本项目的 ZOS-API 适配层（`zemax_mcp/backends/zos.py`）与领域层，是在前几轮
  AI 整理稿基础上**逐条对照本机 OpticStudio 18.9.0.0 实测**后重写/修订的。
  只有实测通过的调用才保留在代码与文档里。
- `examples/forms/*.zmx` 来自公开教学资源（optical-design，MIT），仅作起点示例。
- `skills/recipes/` 全部为本项目新写并实测。

## 1b. 直接收录的第三方代码（vendor/）

| 文件 | 来源 | 许可 | 用途 |
|---|---|---|---|
| `vendor/optical_design/_lib/optics.py` | tangericm/optical-design | MIT | 衍射截止/MTF 上限（`domain/limits.py`、工具 `diffraction_limit`） |
| `vendor/optivibe/mc_stats.py` | chuang44-tiff/optivibe-mcp | Apache-2.0 | Wilson 区间（公差良率） |

每个文件头部都写了来源与许可；收录标准与未收录原因见 `vendor/README.md`。

## 2. 明确未引入的内容

- 不含任何 Ansys/Zemax 厂商数据：玻璃目录（.agf/.bgf）、用户手册、SDK、许可文件。
- 不含客户处方：`cases/` 默认不入库。
- 不含从其他仓库整段拷贝的代码；参考过开源项目的**架构思路**（见下），未拷贝实现。

## 3. 参考过的开源项目（只学思路）

| 项目 | 学到什么 |
|---|---|
| optivibe-mcp | 工具契约、统一信封、never-raise、checkpoint |
| optiforge | 工作流状态机、里程碑、质量门 |
| optical-design | 起点镜头、闭式光学公式的组织方式 |
| kicad-mcp-pro | 五层分离、验证门、发布前检查 |
| itasca-mcp | 多引擎统一工具面 |
| TFStudio | "设计完成 = spec 全过，而非 merit 低" |

## 4. 合规

- 本项目 MIT。引用上述项目的思路不构成代码复制；如后续引入其代码，需在文件头标注来源与许可。
- 发布前跑 `python scripts/check_public.py`，确保没有个人路径/私有数据/密钥。
