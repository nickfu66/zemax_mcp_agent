"""评价函数体检（纯函数，不碰引擎）。

把 ``check_merit`` 的判定从后端 ``preflight`` 里搬出来并补全：除了"有没有变量 /
merit 能不能算 / 负权重"，还按 ``knowledge/operands.json`` 检查每个操作数的
**已知失效条件**（MTFT/MTFS target=0、Param2≠0、MNCT/MXCT 符号、OPDX 主光线单点），
以及权重占比、约束是否真的随变量变化、追迹死亡哨兵。

只报事实 + 稳定 code + fix；severity=critical 会阻止 optimize（G2）。
"""
from __future__ import annotations

from ..knowledge import operand as knowledge_operand
from ._num import to_float as _num

TRACING_F_NUMBER = 1e4
MERIT_SENTINEL = 1e8

# 这些操作数的 value=0 一定意味着"没光线"或"采样不足的假 0"，不是"完美"
_GHOST_PRONE = {"MTFT", "MTFS", "RSCE", "RWCE", "OPDX", "OPDY"}


def measure_context(backend) -> dict:
    """从后端采集 check_merit 需要的运行上下文。

    这是 check_merit 的**唯一**取数入口：check_merit 工具、optimize/hammer 的 G2 门、
    apply_merit_recipe 都调它，避免三处各抄一遍同样的 dict（体检项一改就漏）。
    """
    return {
        "variable_count": backend.variable_count(),
        "merit": backend.merit_value(),
        "first_order": backend.first_order(),
    }


def run_check(backend) -> dict:
    """采集上下文并跑一次完整体检（G2 门与 check_merit 工具共用）。"""
    return check_merit(backend.describe(), backend.list_operands(with_cells=True),
                       measure_context(backend))


def _cell(cells: dict, name: str, header_aliases: tuple[str, ...] = ()) -> float | None:
    """按 Param 名或真实列标题取值。"""
    for key in (name, *header_aliases):
        if key in cells:
            return _num(cells[key])
    return None


def _operand_knowledge(name: str) -> dict:
    return knowledge_operand(name) or {}


def _failure_findings(row: dict) -> list[dict]:
    """把操作数的已知失效条件翻译成 findings。"""
    name = str(row.get("type") or "").upper()
    cells = row.get("cells") or {}
    target = _num(row.get("target"))
    findings: list[dict] = []
    index = row.get("index")

    def add(code, message, fix):
        findings.append({"code": code, "severity": "critical", "message": message,
                         "fix": fix, "evidence": {"operand": index, "type": name}})

    if name in ("MTFT", "MTFS"):
        if target is not None and abs(target) < 1e-12:
            add("mtf_target_zero",
                f"操作数 {index}（{name}）target=0：会把 MTF 压向 0",
                "target 改成期望 MTF 值，例如 0.35。")
        param2 = _cell(cells, "Param2", ("波长", "Wave"))
        if param2 is not None and int(param2) != 0:
            findings.append({
                "code": "mtf_not_polychromatic", "severity": "warning",
                "message": f"操作数 {index}（{name}）Param2={int(param2)}：只优化单色，"
                           "与多色 FFT MTF 验收口径不一致",
                "fix": "Param2 填 0（多色）。",
                "evidence": {"operand": index, "type": name}})

    if name in ("MNCT", "MXCT"):
        if target is not None and target > 0:
            findings.append({
                "code": "signed_thickness_positive", "severity": "warning",
                "message": f"操作数 {index}（{name}）target={target:g} 为正；"
                           "−Z/折转系统里厚度约束必须为负",
                "fix": "−Z 系统把 target 改成负值；+Z 系统忽略此条。",
                "evidence": {"operand": index, "type": name}})

    if name in ("OPDX", "OPDY"):
        px = _cell(cells, "Param1", ("Px",))
        py = _cell(cells, "Param2", ("Py",))
        if px is not None and py is not None and abs(px) < 1e-12 and abs(py) < 1e-12:
            add("wavefront_pupil_single_point",
                f"操作数 {index}（{name}）Px=Py=0：只采主光线，等于没约束",
                "改用 RWCE 覆盖全光瞳，或给 Px/Py 多点采样。")

    return findings


def check_merit(description: dict, operands: dict, measured: dict | None = None,
                spec=None) -> dict:
    """返回 {ready, findings, summary}。ready=False 当且仅当有 critical。

    description: describe_lens 的结构摘要（用于判断系统是否为 −Z / 折转）
    operands:    list_operands(with_cells=True) 的结果
    measured:    {variable_count, merit, first_order} 可选
    """
    measured = measured or {}
    rows = [row for row in (operands.get("operands") or [])
            if str(row.get("type") or "").upper() not in ("", "BLNK", "类型")]
    findings: list[dict] = []

    def add(code, severity, message, fix, **evidence):
        findings.append({"code": code, "severity": severity, "message": message,
                         "fix": fix, "evidence": evidence})

    # 变量
    variables = measured.get("variable_count")
    if variables is not None and variables == 0:
        add("no_variables", "critical", "没有任何变量，优化器无法改变设计",
            "set_variables(surfaces=[...], fields=['radius', ...]) 显式给。")
    elif variables is None:
        add("variables_unknown", "warning", "未读取变量数",
            "调用 variable_count 或 describe_lens 确认。")

    # 评价函数存在性
    if not rows:
        add("no_merit", "critical", "评价函数为空", "用 add_operand 逐项搭建。")
        return _result(findings, rows, {})

    # merit 可算
    merit = _num(measured.get("merit"))
    if merit is not None and merit >= MERIT_SENTINEL:
        add("merit_uncomputable", "critical",
            f"merit={merit:g}（9e9 是错误哨兵），评价函数里有非法项",
            "逐项加操作数、每加一个算一次 merit，第一个让它变 9e9 的就是问题项。",
            merit=merit)

    # 追迹死亡（G10 的一半；另一半在 optimize）
    first_order = measured.get("first_order") or {}
    f_number = _num(first_order.get("f_number"))
    if f_number is not None and f_number >= TRACING_F_NUMBER:
        add("tracing_dead", "critical",
            f"F/# = {f_number:g}：光线追迹完全没跑起来（通常是玻璃目录缺失）",
            'add_material_catalogs(catalogs=["SCHOTT"]) 后重跑 first_order。',
            f_number=f_number)

    # 逐项：权重 / 失效条件
    weights = {}
    for row in rows:
        index = row.get("index")
        weight = _num(row.get("weight"))
        if weight is None:
            continue
        if weight < 0:
            add("negative_weight", "critical", f"操作数 {index} 权重为负",
                "权重改为 >= 0。", operand=index)
        if weight > 0:
            weights[index] = weight
        findings.extend(_failure_findings(row))

        # 幽灵操作数：value 恰为 0 的像质项。两种真实成因，都必须拦下——
        # (1) MTFT/MTFS 采样不足（Param1 太小）会返回假 0；
        # (2) 该视场/波长没有光线追到像面。
        # 任一情况下 merit 会算成 9e9，优化器直接 FailedToStart、变量一个都不动
        # （ZMX01 实测：f6 的 RSCE 恒 0，卡了整整 3 轮才发现）。
        if weight > 0:
            value = _num(row.get("value"))
            name = str(row.get("type") or "").upper()
            if value is not None and abs(value) <= 1e-9 and name in _GHOST_PRONE:
                add("ghost_operand", "critical",
                    f"操作数 {index}（{name}）value=0：该视场/波长没光线，或采样不足返回假 0",
                    "先确认该视场 spot rms>0（有光线）；MTFT/MTFS 的 Param1 采样提到 >=3。"
                    "不修的话 merit 会变 9e9、优化器拒启动。",
                    operand=index, type=name, cells=row.get("cells"))

    # 权重占比：目标类操作数（MTFT/MTFS/EFFL/EFLY）总权重是否被淹没
    summary: dict = {"operands": len(rows)}
    target_types = {"MTFT", "MTFS", "EFFL", "EFLY"}
    target_weight = sum(w for i, w in weights.items()
                        if str(_type_at(rows, i)).upper() in target_types)
    total_weight = sum(weights.values())
    if total_weight > 0:
        share = target_weight / total_weight
        summary["target_weight_share"] = round(share, 4)
        summary["total_weight"] = round(total_weight, 3)
        if target_types & {str(r.get("type") or "").upper() for r in rows} and share < 0.01:
            add("target_weight_drowned", "critical",
                f"目标类操作数权重占比仅 {share:.2%}，会被像质项淹没",
                "提高 EFFL/MTFT 等目标项权重，或减少低权重像质项的数量。",
                share=round(share, 5))

    # 操作数数量告警（不是错误，但通常是失控信号）
    if len(rows) > 60:
        add("operand_count_high", "warning",
            f"操作数 {len(rows)} 个，超过 60；probe 档建议 <= 60",
            "精简到最差视场/关键频率，避免评价函数失控。", count=len(rows))

    return _result(findings, rows, summary)


def _type_at(rows: list[dict], index) -> str:
    for row in rows:
        if row.get("index") == index:
            return str(row.get("type") or "")
    return ""


def _result(findings: list[dict], rows: list[dict], summary: dict) -> dict:
    critical = [f for f in findings if f["severity"] == "critical"]
    warnings = [f for f in findings if f["severity"] == "warning"]
    summary = {**summary, "operands": len(rows),
               "critical_count": len(critical), "warning_count": len(warnings)}
    return {"ready": not critical, "findings": findings, "summary": summary}
