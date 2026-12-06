"""验收：按 brief 判定一次测量。

把"测什么、跟谁比、过没过"从散文变成纯函数。输入是**独立测量**的结果
（spot / mtf / first_order），不是 merit——merit 只能当趋势，不能当验收
（禁令 2：merit 降了 MTF 可能更差）。

每个目标返回 measured/spec/pass；整体 accepted = 所有目标都 pass。
"""
from __future__ import annotations

def _num(value):
    try:
        number = float(value)
    except Exception:
        return None
    return number


def _compare(op: str, measured: float, value: float, tolerance: float | None) -> bool:
    if measured is None:
        return False
    if op == "==":
        return abs(measured - value) <= (tolerance if tolerance is not None else 0.0)
    if op == ">=":
        return measured >= value
    if op == "<=":
        return measured <= value
    if op == ">":
        return measured > value
    if op == "<":
        return measured < value
    return False


def _mtf_from_rows(rows: list[dict], direction: str) -> list[float]:
    values: list[float] = []
    for row in rows:
        if direction in ("both", "tangential") and row.get("tangential") is not None:
            values.append(float(row["tangential"]))
        if direction in ("both", "sagittal") and row.get("sagittal") is not None:
            values.append(float(row["sagittal"]))
    return values


def _select_fields(rows: list[dict], field) -> list[dict]:
    if field in (None, "worst", "all"):
        return rows
    if isinstance(field, int):
        return [r for r in rows if r.get("field_index") == field]
    if isinstance(field, (list, tuple)):
        wanted = set(field)
        return [r for r in rows if r.get("field_index") in wanted]
    return rows


def evaluate(brief: dict, measured: dict) -> dict:
    """measured = {"first_order": {...}, "mtf": {...}, "spot": {...}, "description": {...}}"""
    results: list[dict] = []
    for target in brief.get("targets") or []:
        results.append(_evaluate_one(target, measured))
    failed = [r for r in results if r["pass"] is False]
    unknown = [r for r in results if r["pass"] is None]
    return {
        "accepted": not failed and not unknown,
        "results": results,
        "failed": [r["id"] for r in failed],
        "unknown": [r["id"] for r in unknown],
    }


def compare_mtf(brief: dict, mtf: dict) -> dict | None:
    """单次 MTF 读数对照 brief 里所有 MTF 目标；没有 MTF 目标返回 None。"""
    targets = [t for t in brief.get("targets") or [] if t.get("kind") == "image_quality"]
    if not targets:
        return None
    rows = []
    for target in targets:
        rows.append(_evaluate_mtf(target, {"mtf": mtf}, target.get("id"),
                                  target.get("op", ">="),
                                  float(target.get("value")),
                                  target.get("tolerance")))
    return {"brief_version": brief.get("version"), "targets": rows,
            "pass": all(row.get("pass") is not False for row in rows)}


def compare_first_order(brief: dict, first_order: dict) -> dict | None:
    targets = [t for t in brief.get("targets") or [] if t.get("kind") == "first_order"]
    if not targets:
        return None
    rows = [_evaluate_first_order(t, {"first_order": first_order}, t.get("id"),
                                  t.get("op", ">="), float(t.get("value")),
                                  t.get("tolerance")) for t in targets]
    return {"brief_version": brief.get("version"), "targets": rows,
            "pass": all(row.get("pass") is not False for row in rows)}


def _evaluate_one(target: dict, measured: dict) -> dict:
    kind = target.get("kind")
    tid = target.get("id")
    op = target.get("op", ">=")
    spec = float(target.get("value"))
    tol = target.get("tolerance")
    tol = float(tol) if tol is not None else None

    if kind == "image_quality":
        return _evaluate_mtf(target, measured, tid, op, spec, tol)
    if kind == "first_order":
        return _evaluate_first_order(target, measured, tid, op, spec, tol)
    if kind == "structural":
        return _evaluate_structural(target, measured, tid, op, spec, tol)
    return {"id": tid, "kind": kind, "pass": None, "reason": "未知目标类型"}


def _evaluate_mtf(target, measured, tid, op, spec, tol):
    freq = target.get("frequency_lp_mm")
    # 优先用按频率分开的测量（同一轮可能测了多个频率）
    by_freq = measured.get("mtf_by_freq") or {}
    payload = by_freq.get(freq) if freq is not None else None
    mtf = payload if payload is not None else (measured.get("mtf") or {})
    rows = _select_fields(mtf.get("per_field") or [], target.get("field", "worst"))
    direction = target.get("direction", "both")
    values = _mtf_from_rows(rows, direction)
    if not values:
        return {"id": tid, "kind": "image_quality", "pass": None,
                "reason": "没有 MTF 测量（可能没有光线）", "spec": spec}
    if target.get("field") == "worst":
        observed = min(values)
        observed_name = "worst"
    else:
        observed = min(values)  # 任何视场不达标都算不达标
        observed_name = "min_over_selected"
    passed = _compare(op, observed, spec, tol)
    return {"id": tid, "kind": "image_quality", "metric": "MTF", "pass": passed,
            "measured": round(observed, 4), "spec": spec, "op": op,
            "frequency_lp_per_mm": target.get("frequency_lp_mm"),
            "aggregation": observed_name,
            "fields": [r.get("field_index") for r in rows]}


def _evaluate_first_order(target, measured, tid, op, spec, tol):
    first = measured.get("first_order") or {}
    metric = target.get("metric")
    if metric in ("EFLY", "EFLX"):
        # 子组焦距需要后端额外计算；这里读 measured 里预先算好的值
        group = (measured.get("group_first_order") or {}).get(str(target.get("surfaces")))
        observed = _num(group) if group is not None else None
        if observed is None:
            return {"id": tid, "kind": "first_order", "metric": metric, "pass": None,
                    "reason": "未提供子组焦距测量（group_first_order）", "spec": spec}
    else:
        observed = _num(first.get("effective_focal_length_mm"))
        if observed is None:
            return {"id": tid, "kind": "first_order", "metric": metric, "pass": None,
                    "reason": "读不到 EFL", "spec": spec}
    passed = _compare(op, observed, spec, tol)
    return {"id": tid, "kind": "first_order", "metric": metric, "pass": passed,
            "measured": round(observed, 4), "spec": spec, "op": op}


def _evaluate_structural(target, measured, tid, op, spec, tol):
    description = measured.get("description") or {}
    metric = target.get("metric")
    surfaces = description.get("surfaces") or []
    if metric == "element_count":
        observed = float(sum(1 for s in surfaces if str(s.get("material") or "").strip()))
    elif metric == "max_glass_thickness":
        values = [abs(float(s.get("thickness") or 0)) for s in surfaces
                  if str(s.get("material") or "").strip()
                  and str(s.get("material")).upper() not in ("MIRROR", "-")]
        observed = max(values) if values else 0.0
    else:
        return {"id": tid, "kind": "structural", "metric": metric, "pass": None,
                "reason": f"{metric} 暂不自动测量", "spec": spec}
    passed = _compare(op, observed, spec, tol)
    return {"id": tid, "kind": "structural", "metric": metric, "pass": passed,
            "measured": round(observed, 4), "spec": spec, "op": op}
