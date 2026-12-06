"""设计任务书（brief）：口径的唯一真相。

brief 一旦确认就是判定依据：测量工具对照它，验收门按它判。口径要改只能走
``revise``——产生新版本并记录理由，留痕防口径漂移。

数据模型（JSON，存 ``cases/<task>/brief.json``）::

    {
      "version": 2, "task": "ZMX01",
      "targets": [
        {"id": "efl_group", "kind": "first_order", "metric": "EFLY",
         "surfaces": [26, 32], "op": "==", "value": 200.0, "tolerance": 0.5},
        {"id": "mtf_target", "kind": "image_quality", "metric": "MTF",
         "frequency_lp_mm": 35, "field": "worst", "wavelengths": "polychromatic",
         "sampling": 64, "direction": "both", "op": ">=", "value": 0.33}
      ],
      "authority": {"continuous": [26, 32], "structure": []},
      "feasibility": {"checked": true, "feasible": true, "notes": ""},
      "history": [{"version": 1, "at": "...", "reason": "draft"}]
    }

``authority.structure`` 是**已批准清单**，不是能力开关：结构动作不在清单里就拒绝，
必须在对话里提案、用户同意后由 ``revise`` 追加记录。
"""
from __future__ import annotations

import copy
import datetime as _dt

OPS = {"==", ">=", "<=", ">", "<"}
KINDS = {"first_order", "image_quality", "structural"}
DIRECTIONS = {"both", "tangential", "sagittal"}
FIRST_ORDER_METRICS = {"EFFL", "EFL", "EFLY", "EFLX"}
STRUCTURAL_METRICS = {"max_glass_thickness", "element_count", "total_track_mm"}


class BriefError(ValueError):
    """brief 结构非法。"""


def _now() -> str:
    return _dt.datetime.now().isoformat(timespec="seconds")


def _require(condition, message):
    if not condition:
        raise BriefError(message)


def _num(value, field):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise BriefError(f"{field} 必须是数字：{value!r}")
    return float(value)


def _normalize_target(raw: dict) -> dict:
    _require(isinstance(raw, dict), f"target 必须是对象：{raw!r}")
    target = copy.deepcopy(raw)
    for key in ("id", "kind", "metric", "op"):
        _require(key in target and str(target[key]).strip(),
                 f"target 缺少 {key}：{raw!r}")
    target["id"] = str(target["id"]).strip()
    target["kind"] = str(target["kind"]).strip()
    target["metric"] = str(target["metric"]).strip()
    target["op"] = str(target["op"]).strip()
    _require(target["kind"] in KINDS, f"未知 kind {target['kind']!r}；可用 {sorted(KINDS)}")
    _require(target["op"] in OPS, f"未知 op {target['op']!r}；可用 {sorted(OPS)}")
    target["value"] = _num(target.get("value"), f"target {target['id']}.value")

    if target["kind"] == "first_order":
        _require(target["metric"] in FIRST_ORDER_METRICS,
                 f"一阶量 metric 只支持 {sorted(FIRST_ORDER_METRICS)}，得到 {target['metric']}")
        if target["metric"] in ("EFLY", "EFLX"):
            _require(isinstance(target.get("surfaces"), (list, tuple))
                     and len(target["surfaces"]) == 2,
                     f"{target['metric']} 需要 surfaces=[起始面, 终止面]")
    elif target["kind"] == "image_quality":
        _require(target["metric"].upper() == "MTF", "像质 metric 目前只支持 MTF")
        target["metric"] = "MTF"
        _require(_num(target.get("frequency_lp_mm"), "frequency_lp_mm") > 0,
                 "MTF 目标必须给正的 frequency_lp_mm")
        target.setdefault("field", "worst")
        target.setdefault("wavelengths", "polychromatic")
        target.setdefault("direction", "both")
        _require(target["direction"] in DIRECTIONS,
                 f"direction 只支持 {sorted(DIRECTIONS)}")
        _require(0.0 <= target["value"] <= 1.0, "MTF 目标值必须在 0..1")
    elif target["kind"] == "structural":
        _require(target["metric"] in STRUCTURAL_METRICS,
                 f"结构 metric 只支持 {sorted(STRUCTURAL_METRICS)}，得到 {target['metric']}")
    return target


def _normalize_authority(raw: dict | None) -> dict:
    raw = raw or {}
    continuous = raw.get("continuous") or []
    _require(isinstance(continuous, (list, tuple)), "authority.continuous 必须是数组")
    surfaces = []
    for item in continuous:
        _require(isinstance(item, int) and not isinstance(item, bool) and item >= 0,
                 f"authority.continuous 只能是非负整数面号：{item!r}")
        surfaces.append(int(item))
    structure = raw.get("structure") or []
    _require(isinstance(structure, (list, tuple)), "authority.structure 必须是数组")
    return {"continuous": sorted(set(surfaces)), "structure": copy.deepcopy(list(structure))}


def draft(task: str, targets: list[dict], authority: dict | None = None) -> dict:
    """起草 v1 brief。targets 非法直接抛 BriefError。"""
    _require(isinstance(task, str) and task.strip(), "task 必须是非空字符串")
    _require(isinstance(targets, list) and targets, "targets 必须是非空数组")
    normalized = [_normalize_target(t) for t in targets]
    ids = [t["id"] for t in normalized]
    _require(len(ids) == len(set(ids)), f"target id 重复：{ids}")
    brief = {
        "version": 1,
        "task": task.strip(),
        "targets": normalized,
        "authority": _normalize_authority(authority),
        "feasibility": {"checked": False, "feasible": None, "notes": ""},
        "history": [{"version": 1, "at": _now(), "reason": "draft"}],
    }
    validate(brief)
    return brief


def validate(brief: dict) -> list[dict]:
    """返回 findings（code/severity/message/fix）。结构错误抛 BriefError，这里只报口径问题。"""
    findings: list[dict] = []

    def add(code, severity, message, fix):
        findings.append({"code": code, "severity": severity, "message": message, "fix": fix})

    targets = brief.get("targets") or []
    if not targets:
        add("no_targets", "critical", "brief 没有任何目标", "至少给一个可验收的目标。")
    has_image_quality = any(t.get("kind") == "image_quality" for t in targets)
    if not has_image_quality:
        add("no_image_quality", "warning", "没有像质目标（MTF）",
            "加一条 MTF 目标，否则优化只对一阶量负责。")
    for target in targets:
        if target.get("kind") == "image_quality":
            freq = target.get("frequency_lp_mm")
            if not isinstance(freq, (int, float)) or freq <= 0:
                add("bad_frequency", "critical",
                    f"目标 {target.get('id')} 的频率非法", "frequency_lp_mm 必须是正数。")
        if target.get("op") == "==" and "tolerance" not in target:
            add("eq_without_tolerance", "warning",
                f"目标 {target.get('id')} 用 '==' 但没有 tolerance",
                "给 tolerance，否则任何浮点误差都判失败。")
    if not (brief.get("authority") or {}).get("continuous"):
        add("no_authority", "warning", "authority.continuous 为空，set_variables 将拒绝所有面",
            "在 brief 里列出允许连续量改动的面。")
    return findings


def set_feasibility(brief: dict, *, checked: bool, feasible: bool | None,
                    notes: str = "") -> dict:
    out = copy.deepcopy(brief)
    out["feasibility"] = {"checked": bool(checked),
                          "feasible": None if feasible is None else bool(feasible),
                          "notes": str(notes)}
    return out


def revise(brief: dict, *, targets: list[dict] | None = None,
           authority: dict | None = None, reason: str) -> dict:
    """修订 brief：产生新版本并记录理由。口径只能这样改。"""
    _require(isinstance(reason, str) and reason.strip(), "修订必须给 reason")
    out = copy.deepcopy(brief)
    if targets is not None:
        _require(isinstance(targets, list) and targets, "targets 不能为空")
        normalized = [_normalize_target(t) for t in targets]
        ids = [t["id"] for t in normalized]
        _require(len(ids) == len(set(ids)), f"target id 重复：{ids}")
        out["targets"] = normalized
    if authority is not None:
        out["authority"] = _normalize_authority(authority)
    out["version"] = int(out.get("version", 1)) + 1
    # 口径变了，之前的可行性结论作废
    out["feasibility"] = {"checked": False, "feasible": None, "notes": ""}
    out.setdefault("history", []).append(
        {"version": out["version"], "at": _now(), "reason": reason.strip()})
    validate(out)
    return out


def add_structure_approval(brief: dict, *, kind: str, surfaces: list[int],
                           rationale: str) -> dict:
    """把一条已批准的结构改动追加进 authority.structure 并升版本。"""
    _require(isinstance(kind, str) and kind.strip(), "结构改动必须给 kind")
    _require(isinstance(surfaces, (list, tuple)) and surfaces, "结构改动必须给 surfaces")
    _require(isinstance(rationale, str) and rationale.strip(), "结构改动必须给 rationale")
    out = copy.deepcopy(brief)
    out.setdefault("authority", {}).setdefault("structure", []).append(
        {"kind": kind.strip(), "surfaces": [int(s) for s in surfaces],
         "approved_at": _now(), "rationale": rationale.strip()})
    out["version"] = int(out.get("version", 1)) + 1
    out.setdefault("history", []).append(
        {"version": out["version"], "at": _now(),
         "reason": f"批准结构改动 {kind} @ {list(surfaces)}"})
    return out


def is_feasible(brief: dict | None) -> bool:
    if not brief:
        return False
    feasibility = brief.get("feasibility") or {}
    return bool(feasibility.get("checked")) and feasibility.get("feasible") is True
