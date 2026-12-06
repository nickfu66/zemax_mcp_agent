"""可行性：目标是否物理可达。

两件事：
1. **衍射上限**——目标频率的 MTF 理论上限；目标高于上限时任何优化都无意义。
2. **结构可达**——一阶量目标（如子组 EFLY）在当前结构里能不能表达（面区间是否合法）。

只报事实与"差多少"，不给优化建议；不可达时指出"要放宽哪条 / 要加什么结构"。
"""
from __future__ import annotations

from . import brief as brief_domain
from .limits import headroom


def _f_number(first_order: dict) -> float | None:
    try:
        value = float(first_order.get("f_number"))
    except Exception:
        return None
    return value if value > 0 else None


def _wavelengths(description: dict) -> list[float]:
    waves = []
    for wave in description.get("wavelengths") or []:
        try:
            value = float(wave.get("wavelength_um"))
        except Exception:
            continue
        if value > 0:
            waves.append(value)
    return waves


def check(brief: dict, description: dict, first_order: dict) -> dict:
    """返回 {feasible, checked, notes, checks:[...]}。"""
    checks: list[dict] = []
    feasible = True
    f_number = _f_number(first_order)
    waves = _wavelengths(description)
    # 用最短波长算最保守的衍射上限
    wavelength = min(waves) if waves else None
    surfaces = description.get("surfaces") or []
    n_surfaces = len(surfaces)
    stop = description.get("stop_surface")

    for target in brief.get("targets") or []:
        kind = target.get("kind")
        tid = target.get("id")
        if kind == "image_quality":
            freq = float(target.get("frequency_lp_mm") or 0)
            target_value = float(target.get("value") or 0)
            if f_number is None or wavelength is None:
                checks.append({"target": tid, "kind": "diffraction", "status": "unknown",
                               "reason": "读不到 F# 或波长，无法算衍射上限"})
                continue
            report = headroom(wavelength, f_number, freq, measured_mtf=target_value)
            ceiling = report.get("mtf_ceiling")
            if ceiling is None:
                continue
            ok = target_value <= ceiling + 1e-9
            if not ok:
                feasible = False
            checks.append({
                "target": tid, "kind": "diffraction",
                "status": "reachable" if ok else "unreachable",
                "frequency_lp_per_mm": freq, "mtf_ceiling": ceiling,
                "target_mtf": target_value, "f_number": round(f_number, 3),
                "wavelength_um": wavelength,
                "headroom_ratio": round(target_value / ceiling, 4) if ceiling else None,
                "fix": None if ok else
                       "目标高于该孔径/波长的衍射上限：放大小孔径（增大 F#）、"
                       "降低目标频率或放宽 MTF 目标。",
            })
        elif kind == "first_order":
            metric = target.get("metric")
            if metric in ("EFLY", "EFLX"):
                pair = target.get("surfaces") or []
                bad = [s for s in pair
                       if isinstance(s, int) and not (0 <= s < n_surfaces)]
                if len(pair) != 2 or bad:
                    feasible = False
                    checks.append({"target": tid, "kind": "structure",
                                   "status": "unreachable",
                                   "reason": f"面区间 {pair} 超出 0..{n_surfaces - 1}",
                                   "fix": "改用当前系统内合法的面区间。"})
                else:
                    checks.append({"target": tid, "kind": "structure",
                                   "status": "reachable", "surfaces": pair})
        elif kind == "structural":
            metric = target.get("metric")
            limit = float(target.get("value") or 0)
            if metric == "element_count" and target.get("op") in ("<=", "=="):
                glass = sum(1 for s in surfaces if str(s.get("material") or "").strip())
                status = "reachable" if glass <= limit else "unreachable"
                if status == "unreachable":
                    feasible = False
                checks.append({"target": tid, "kind": "structure", "status": status,
                               "current": glass, "limit": limit,
                               "fix": None if status == "reachable" else
                                      "当前玻璃面数已超上限：删片或放宽上限。"})
            else:
                checks.append({"target": tid, "kind": "structure", "status": "unchecked",
                               "reason": f"{metric} 的可达性暂不自动判定"})

    if stop is None:
        checks.append({"target": None, "kind": "structure", "status": "unknown",
                       "reason": "系统没有光阑面"})

    notes = brief_domain.set_feasibility(
        brief, checked=True, feasible=feasible,
        notes="；".join(c.get("fix") for c in checks if c.get("fix")))[ "feasibility"]
    return {"feasible": feasible, "checked": True, "checks": checks,
            "f_number": f_number, "wavelength_um": wavelength,
            "notes": notes.get("notes", "")}
