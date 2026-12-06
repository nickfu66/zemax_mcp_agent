"""事实型成像诊断。只读、只报事实，不给建议、不做决策。

设计原则
--------
诊断的输出必须只包含**测量到的状态**。任何"下一步该做什么"的判断都由调用方
（agent + brief + 门）决定——把建议混进诊断会让调用方照着建议走，而建议本身
无法被验收口径检验。

口径（频率、频段）由调用方显式给出，不在这里藏默认值：验收口径只有一个真相，
在 brief 里。
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field

from .gates import run_gates


@dataclass
class Diagnosis:
    """一次成像体检结果。所有字段都是测量事实。"""

    tracing_ok: bool = True
    f_number: float | None = None
    dead_fields: list[int] = field(default_factory=list)
    spot_max_um: float | None = None
    spot_per_field: list[float] = field(default_factory=list)
    mtf_target: float | None = None
    mtf_stretch: float | None = None
    mtf_per_field_target: list[list[float]] = field(default_factory=list)
    curve_monotonic: bool = True
    curve_violations: list[str] = field(default_factory=list)
    curve_meta: dict = field(default_factory=dict)
    merit_invalid: bool = False
    sign_ok: bool = True
    sanity_problems: list[str] = field(default_factory=list)
    critical_findings: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return asdict(self)


def _finite(value):
    try:
        number = float(value)
    except Exception:
        return None
    return number if math.isfinite(number) else None


def _sample_curve(backend, *, sampling: int | None, max_frequency: float | None) -> dict:
    """取一次 MTF 曲线；后端不支持 mtf_curve 时返回空字典。"""
    if hasattr(backend, "mtf_curve"):
        return backend.mtf_curve(sampling=sampling, max_frequency=max_frequency)
    return {}


def _violations_from_curves(curves: list[dict], *, low: float, high: float,
                            tolerance: float) -> list[str]:
    violations: list[str] = []
    for curve in curves:
        freqs = curve.get("frequencies") or []
        for key in ("tangential", "sagittal"):
            values = curve.get(key) or []
            points = [(f, v) for f, v in zip(freqs, values)
                      if f is not None and v is not None and low <= f <= high]
            for (f1, v1), (f2, v2) in zip(points, points[1:]):
                if v2 > v1 + tolerance:
                    violations.append(
                        f"视场{curve.get('field_index', 0) + 1} {key}: "
                        f"{v1:.4f}@{f1:g} -> {v2:.4f}@{f2:g} 随频率上升")
                    break
    return violations


def mtf_curve_monotonic(backend, *, low: float, high: float,
                        tolerance: float = 0.02) -> tuple[bool, list[str], dict]:
    """检查 MTF 是否随频率单调下降。

    衍射 MTF 一定随频率下降。出现上升说明系统里还有**残留像差**
    （球差/彗差/像散都会让 MTF 出现局部凸起），这是设计问题，不是测量问题。
    本函数只如实报告，不判定该怎么处理。

    返回 (是否单调, 违例列表, 元信息)。
    """
    if high <= low:
        return True, [], {"band": [low, high]}
    payload = _sample_curve(backend, sampling=None, max_frequency=high * 1.2)
    curves = payload.get("per_field") or []
    if not curves:
        return True, [], {"band": [low, high], "note": "后端没有返回曲线"}
    violations = _violations_from_curves(curves, low=low, high=high, tolerance=tolerance)
    magnitudes = []
    for curve in curves:
        freqs = curve.get("frequencies") or []
        for key in ("tangential", "sagittal"):
            values = curve.get(key) or []
            points = [(f, v) for f, v in zip(freqs, values)
                      if f is not None and v is not None and low <= f <= high]
            for (_, v1), (_, v2) in zip(points, points[1:]):
                if v2 > v1:
                    magnitudes.append(v2 - v1)
    return (not violations), violations, {
        "band": [low, high],
        "max_rise": round(max(magnitudes), 4) if magnitudes else 0.0,
    }


def sanity_check(backend, surfaces: list[int], *,
                 k_lim: float = 10.0, radius_min: float = 1.0,
                 t_max: float = 2000.0, parm_max: float = 1e3) -> list[str]:
    """数值体检：优化器是否把参数推到了物理上无意义的量级。

    实测优化器会把平面的圆锥推到 1e72，之后整个系统追迹静默失败。
    这类解必须立即丢弃，否则会以"MTF 看起来提升了"的形式混进结果。
    非球面系数（PARM1-8）同理：超过 ``parm_max`` 视为失控。
    """
    problems: list[str] = []
    try:
        described = {int(item.get("index", 0)): item
                     for item in backend.describe().get("surfaces") or []}
    except Exception:
        return problems
    reader = getattr(backend, "read_parms", None)
    for index in surfaces:
        surface = described.get(index)
        if not surface:
            continue
        radius = _finite(surface.get("radius"))
        thickness = _finite(surface.get("thickness"))
        conic = _finite(surface.get("conic"))
        if conic is not None and abs(conic) > max(k_lim * 3, 100.0):
            problems.append(f"面{index} 圆锥 {conic:.3g} 超出量级")
        if radius is not None and abs(radius) < radius_min:
            problems.append(f"面{index} 曲率半径 {radius:.3g} 过小")
        if thickness is not None and abs(thickness) > t_max:
            problems.append(f"面{index} 厚度 {thickness:.3g} 过大")
        if reader is not None:
            try:
                parms = reader(index).get("parms") or {}
            except Exception:
                parms = {}
            for name, value in parms.items():
                number = _finite(value)
                if number is not None and abs(number) > parm_max:
                    problems.append(f"面{index} {name} = {number:.3g} 超出量级")
    return problems


def diagnose(backend, *, freq_target: float, freq_stretch: float | None = None,
             band: tuple[float, float] | None = None, check_curve: bool = True,
             measured: dict | None = None) -> Diagnosis:
    """读一次系统，产出诊断。不修改任何东西。

    ``freq_target`` / ``freq_stretch`` / ``band`` 是验收口径，必须由调用方给出
    （P2 之后来自 brief）。``freq_stretch`` 省略时只读目标频率。
    """
    diag = Diagnosis()
    try:
        first_order = backend.first_order()
    except Exception:
        first_order = {}
    diag.f_number = _finite((first_order or {}).get("f_number"))
    if diag.f_number is not None and diag.f_number >= 1e4:
        diag.tracing_ok = False

    try:
        spot = backend.spot()
        per_field = spot.get("per_field") or []
        diag.spot_per_field = [round(_finite(r.get("rms_um")) or 0.0, 2) for r in per_field]
        diag.dead_fields = [i + 1 for i, v in enumerate(diag.spot_per_field) if v <= 0]
        alive = [v for v in diag.spot_per_field if v > 0]
        diag.spot_max_um = max(alive) if alive else None
        if not alive:
            diag.tracing_ok = False
    except Exception:
        diag.tracing_ok = False

    # 一次读完整条曲线再本地取值：避免为每个频率各开一次分析（3 倍开销）。
    top = max(freq_stretch or freq_target, freq_target)
    try:
        curve = _sample_curve(backend, sampling=None, max_frequency=top * 1.2)
    except Exception:
        curve = {}

    def _at(freq: float) -> float | None:
        best = None
        for item in curve.get("per_field") or []:
            freqs = item.get("frequencies") or []
            for key in ("tangential", "sagittal"):
                values = item.get(key) or []
                for f, v in zip(freqs, values):
                    if f is None or v is None or f < freq:
                        continue
                    best = v if best is None else min(best, v)
                    break
        return best

    readings = [(freq_target, "mtf_target")]
    if freq_stretch is not None:
        readings.append((freq_stretch, "mtf_stretch"))
    for freq, attr in readings:
        value = _at(freq)
        if value is None:
            # 曲线读取偶尔返回空（分析未就绪/数据序列缺失）。退回单频点读取，
            # 宁可慢一点也不能让读数凭空变成 None。
            try:
                payload = backend.mtf(freq)
                flat = [v for row in (payload.get("per_field") or [])
                        for v in (_finite(row.get("tangential")),
                                  _finite(row.get("sagittal")))
                        if v is not None]
                if flat:
                    value = min(flat)
            except Exception:
                value = None
        if value is not None:
            setattr(diag, attr, round(value, 4))

    if curve.get("per_field"):
        pairs = []
        for item in curve.get("per_field"):
            freqs = item.get("frequencies") or []
            pair = [None, None]
            for slot, key in ((0, "tangential"), (1, "sagittal")):
                for f, v in zip(freqs, item.get(key) or []):
                    if f is not None and v is not None and f >= freq_target:
                        pair[slot] = round(v, 4)
                        break
            pairs.append(pair)
        diag.mtf_per_field_target = pairs

    if check_curve:
        low, high = band if band else (max(1.0, freq_target * 0.5), max(top, 1.0))
        if curve.get("per_field"):
            violations = _violations_from_curves(curve.get("per_field"), low=low,
                                                 high=high, tolerance=0.02)
            rises = []
            for item in curve.get("per_field") or []:
                freqs = item.get("frequencies") or []
                for key in ("tangential", "sagittal"):
                    points = [(f, v) for f, v in zip(freqs, item.get(key) or [])
                              if f is not None and v is not None and low <= f <= high]
                    rises.extend(v2 - v1 for (_, v1), (_, v2) in zip(points, points[1:])
                                 if v2 > v1)
            diag.curve_monotonic = not violations
            diag.curve_violations = violations
            diag.curve_meta = {"band": [low, high],
                               "max_rise": round(max(rises), 4) if rises else 0.0}
        else:
            ok, violations, meta = mtf_curve_monotonic(backend, low=low, high=high)
            meta.setdefault("note", "曲线读取失败，退回逐频点采样")
            diag.curve_monotonic = ok
            diag.curve_violations = violations
            diag.curve_meta = meta

    try:
        merit = _finite(backend.merit_value())
        if merit is not None and merit >= 1e8:
            diag.merit_invalid = True
    except Exception:
        pass

    description = measured or {}
    if not description:
        try:
            description = backend.describe()
        except Exception:
            description = {}
    if description.get("surfaces"):
        evidence: dict = {}
        if first_order:
            evidence["first_order"] = first_order
        try:
            evidence["spot"] = backend.spot()
        except Exception:
            pass
        gates = run_gates(description, evidence or None)
        diag.critical_findings = [f"{f['code']}: {f['message']}"
                                  for f in gates.get("findings", [])
                                  if f.get("severity") == "critical"]
        diag.sign_ok = not any("方向与系统约定相反" in f for f in diag.critical_findings)
        # 系数失控体检（圆锥/非球面系数/半径/厚度被推到天文数字）——只报事实。
        indices = [int(s.get("index", 0)) for s in description.get("surfaces") or []
                   if not s.get("is_object") and not s.get("is_image")]
        diag.sanity_problems = sanity_check(backend, indices)
    return diag
