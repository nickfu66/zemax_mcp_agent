# cases/ — 具体设计任务

每个子目录是一个真实任务（含客户处方/图纸），**默认不入库**（见 `.gitignore`）。
公开仓库里只保留本说明与 `_模板/`。

## 命名

`ZMX<序号>_<短描述>`，例如 `ZMX01_eyepiece_zoom60D_EFL200_MTF`。

## 结构

    <case>/
      任务书.md            人话需求 + 判据 + 约束
      quality_spec.json    机器可读判据
      01_input/            原始文件只读副本
      02_code/             优化脚本 + logs/
      03_results/          结果 zmx + metrics.json + 报告.md

## 新建

    python tools/new_case.py --name ZMX02_xxx --source path/to/lens.zmx

## 公开某个案例

如果确认可以公开（无客户数据、无厂商授权内容）：

    git add -f cases/<case>

其余情况保持默认忽略。
