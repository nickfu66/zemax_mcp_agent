"""引擎无关质量门（quality gates）。

每条 finding 都带 ``fix``，让 agent 能闭环修复，而不是只看到"失败了"。
severity=critical 会阻止 PASS；warning 只提示。
"""
from __future__ import annotations

import math


def _num(value):
    try:
        number = float(value)
    except Exception:
        return None
    return number if math.isfinite(number) else None


def _thickness_directions(surfaces: list[dict]) -> dict[int, int]:
    """按面序给出每一面**期望的厚度符号**（+1 / -1）。

    折转系统里光路方向会变：反射镜（material == MIRROR）之后传播方向反转，
    之后所有厚度都要换成相反符号。所以符号不是全局常量，而是逐面变化的。

    只对 MIRROR 翻转；纯偏心/倾斜的 COORDBRK 不改变传播方向。
    """
    directions: dict[int, int] = {}
    sign = 1
    for surface in surfaces:
        index = int(surface.get("index", 0))
        directions[index] = sign
        material = str(surface.get("material") or "").upper()
        if "MIRROR" in material:
            sign = -sign
    return directions

def run_gates(description: dict, measured: dict | None = None, spec=None,
              *, strict: bool = True) -> dict:
    measured = measured or {}
    findings: list[dict] = []

    def add(code: str, severity: str, message: str, fix: str, **evidence):
        findings.append({"code": code, "severity": severity, "message": message,
                         "fix": fix, "evidence": evidence})

    surfaces = description.get("surfaces") or []
    n = len(surfaces)
    directions = _thickness_directions(surfaces)   # 逐面期望符号（反射镜后翻转）
    if n < 3:
        add("surface_count", "critical", f"面数 {n} 少于 3，无法构成镜头",
            "至少保留物面、一个光学面、像面。")
        return _result(findings)

    # 孔径
    aperture = description.get("aperture") or {}
    ap_value = _num(aperture.get("value"))
    if ap_value is None or ap_value <= 0:
        add("aperture", "critical", "系统孔径未定义或 <= 0",
            "set_aperture(type='EntrancePupilDiameter', value=...)，或 F/# 对应值。",
            aperture=aperture)

    # 波长
    wavelengths = description.get("wavelengths") or []
    if not wavelengths:
        add("wavelengths", "critical", "没有定义波长",
            'set_wavelengths(wavelengths=[{"wavelength_um": 0.486, "weight": 1}, ...])。')
    else:
        for wave in wavelengths:
            value = _num(wave.get("wavelength_um"))
            weight = _num(wave.get("weight"))
            if value is None or not (0.2 <= value <= 20.0):
                add("wavelength_range", "critical",
                    f"波长 {value} μm 超出 0.2–20 μm 的序列光学合理范围",
                    "改为 0.2–20 μm；红外/深紫外请确认材料与追迹设置。",
                    wavelength=value)
            if weight is not None and weight <= 0:
                add("wavelength_weight", "warning", "存在权重 <= 0 的波长",
                    "把不用的波长权重设为 0 或删除。", wavelength=value)

    # 视场
    fields = description.get("fields") or []
    if not fields:
        add("fields", "critical", "没有定义视场",
            'set_fields(fields=[{"x": 0, "y": 0, "weight": 1}, {"x": 0, "y": 14, "weight": 1}])。')
    else:
        ys = [_num(f.get("y")) for f in fields]
        if all(v is not None for v in ys) and not any(abs(v) < 1e-9 for v in ys):
            add("on_axis_field", "warning", "视场列表没有 0°（轴上）视场",
                "加入 0° 视场，否则无法评价轴上像质。", fields=ys)
        if all(v is None or abs(v) < 1e-12 for v in ys):
            add("fields_zero", "critical", "所有视场都是 0",
                "至少加入一个轴外视场。", fields=ys)

    # 像面
    if not surfaces[-1].get("is_image"):
        add("image_surface", "critical", "最后一面不是像面",
            "确认 LDE 最后一面为 Image；不要删除像面。")
    else:
        thickness = _num(surfaces[-1].get("thickness"))
        if thickness is not None and thickness < 0:
            add("image_distance", "warning", "后焦方向与系统厚度约定相反（像点在最后一面之前）",
                "检查最后一片玻璃的后表面曲率/厚度。")

    # 光阑
    stop = description.get("stop_surface")
    if stop is None or not (1 <= int(stop) <= n - 2):
        add("stop_position", "critical", f"光阑位置 {stop} 不在 1..{n - 2}",
            "set_stop(index)，光阑应落在某个光学面上。", stop=stop)
    else:
        stop_surface = surfaces[int(stop)]
        if str(stop_surface.get("material") or "").strip():
            add("stop_on_glass", "critical", "光阑落在玻璃顶点上",
                "把光阑移到空气间隔中的面，或在光阑面之前/之后插入空气面。",
                stop=stop, material=stop_surface.get("material"))

    # 玻璃厚度
    glass_min = float(getattr(spec, "glass_min_mm", 1.0) or 1.0)
    last_glass = 0
    for surface in surfaces:
        if str(surface.get("material") or "").strip():
            last_glass = max(last_glass, int(surface.get("index", 0)))
    for surface in surfaces:
        index = int(surface.get("index", 0))
        material = str(surface.get("material") or "").strip()
        if not material or surface.get("is_object") or surface.get("is_image"):
            continue
        # "-" 是占位符，MIRROR 是反射面，都不是玻璃元件
        if material in ("-", "MIRROR"):
            continue
        thickness = _num(surface.get("thickness"))
        sign = directions.get(index, 1)
        signed = None if thickness is None else thickness * sign
        if thickness is None:
            add("glass_thickness", "critical", f"面 {index} 玻璃厚度不可读",
                "检查该面厚度单元格。", surface=index)
        elif signed <= 0:
            add("glass_thickness", "critical",
                f"面 {index}（{material}）厚度 {thickness:g} mm 方向与系统约定相反",
                f"该系统的厚度约定为 {'负' if sign < 0 else '正'}；"
                "把符号改成与约定一致，再检查 |厚度| ≥ 1 mm。", surface=index)
        elif signed < glass_min:
            add("glass_thickness", "warning",
                f"面 {index}（{material}）中心厚度 {abs(thickness):g} mm < {glass_min:g} mm",
                f"增大到 ≥ {glass_min:g} mm，或确认薄透镜/特殊工艺可行。",
                surface=index, value=abs(thickness), limit=glass_min)

    # 空气间隔（不含最后一段后焦）
    air_min = float(getattr(spec, "air_min_mm", 0.3) or 0.3)
    for surface in surfaces:
        index = int(surface.get("index", 0))
        if index <= 0 or index >= last_glass:
            continue
        if surface.get("is_object") or surface.get("is_image"):
            continue
        if str(surface.get("material") or "").strip():
            continue
        thickness = _num(surface.get("thickness"))
        if thickness is None:
            continue
        surface_type = str(surface.get("type") or "").lower()
        # 坐标断点 / 理想面天生是零厚度，不参与方向判断
        if abs(thickness) < 1e-12:
            if "coordinatebreak" in surface_type or "paraxial" in surface_type:
                continue
            add("air_gap", "warning",
                f"面 {index} 空气间隔为 0（退化面，两个面重合）",
                "确认这是有意的哑面；否则给它一个实际间隔或删掉。", surface=index)
            continue
        sign = directions.get(index, 1)
        signed = thickness * sign
        if signed <= 0:
            add("air_gap", "critical",
                f"面 {index} 空气间隔 {thickness:g} mm 方向与系统约定相反",
                f"该系统的厚度约定为 {'负' if sign < 0 else '正'}；"
                "符号写反会让光路折回。", surface=index)
        elif signed < air_min:
            add("air_gap", "warning",
                f"面 {index} 空气间隔 {abs(thickness):g} mm < {air_min:g} mm",
                f"增大到 ≥ {air_min:g} mm，避免元件相碰。",
                surface=index, value=abs(thickness), limit=air_min)

    # 半口径
    bad_sd = [s for s in surfaces
              if not s.get("is_object") and not s.get("is_image")
              and (_num(s.get("semi_diameter")) is None or _num(s.get("semi_diameter")) <= 0)]
    if bad_sd:
        add("semi_diameter", "warning",
            f"{len(bad_sd)} 个面的半口径 <= 0 或不可读",
            "用 solve 设为自动（Float by Stop Size）或手动给合理值。",
            surfaces=[s.get("index") for s in bad_sd])

    # 变量
    if measured.get("variable_count") is not None and measured["variable_count"] == 0:
        add("variables", "warning", "当前没有变量，优化器无法改变设计",
            "set_solve(index, 'radius', 'variable')，逐面逐字段显式给。")
    elif measured.get("variable_count") is None:
        add("variables", "warning", "未读取变量数",
            "调用 variable_count 确认。")

    # 追迹是否真的跑起来了（两个哨兵值：F/# 10000、merit 9e9）
    first_order = measured.get("first_order") or {}
    f_number = _num(first_order.get("f_number"))
    if f_number is not None and f_number >= 1e4:
        add("tracing_dead", "critical",
            f"F/# = {f_number:g}，说明光线追迹完全没跑起来（不是系统太慢）",
            '先查玻璃目录：材料在未加载的目录里会静默失败。'
            '调 add_material_catalogs(catalogs=["SCHOTT"]) 后再跑 first_order 看 F/# 是否正常。')
    merit = _num(measured.get("merit"))
    if merit is not None and merit >= 1e8:
        add("merit_invalid", "critical",
            f"merit = {merit:g}（9e9 是错误哨兵），评价函数里有非法项",
            "逐项加操作数、每加一个算一次 merit，第一个让它变 9e9 的就是问题项；"
             "常见原因是某视场无光线或约束区间写反。")

    # 像质证据
    if measured and "spot" in measured:
        spot = (measured.get("spot") or {}).get("max_rms_um")
        if spot is None:
            add("ray_quality", "critical", "没有可用的点列图 RMS",
                "检查视场/波长/光阑/孔径；光线可能全部失败。")
        else:
            per_field = (measured.get("spot") or {}).get("per_field") or []
            dead = [i + 1 for i, row in enumerate(per_field)
                    if not (row.get("rms_um") or 0) > 0]
            if dead and len(dead) < len(per_field):
                add("ray_quality", "critical",
                    f"视场 {dead} 没有光线到达像面（RMS = 0）",
                    "这些视场的光线被截断或追迹失败；口径/光阑/面型要检查。"
                    "在修好之前任何 merit 都不可信。", fields=dead)
            elif dead and len(dead) == len(per_field):
                add("ray_quality", "critical", "所有视场都没有光线",
                    "检查材料目录（F/# 是否 10000）、光阑、孔径。")

    # 规格相关
    if spec is not None:
        if getattr(spec, "max_elements", None) and measured.get("element_count"):
            if measured["element_count"] > spec.max_elements:
                add("element_count", "critical",
                    f"镜片数 {measured['element_count']} 超过上限 {spec.max_elements}",
                    "减少镜片或放宽 max_elements。")
        if getattr(spec, "ttl_max_mm", None) and measured.get("total_track_mm"):
            if measured["total_track_mm"] > spec.ttl_max_mm * 1.001:
                add("total_track", "critical",
                    f"总长 {measured['total_track_mm']:.2f} mm 超过上限 {spec.ttl_max_mm:.2f} mm",
                    "缩短空气间隔/后焦，或放宽总长。")

    return _result(findings, strict=strict)


def _result(findings: list[dict], *, strict: bool = True) -> dict:
    critical = [f for f in findings if f["severity"] == "critical"]
    warnings = [f for f in findings if f["severity"] == "warning"]
    blocking = critical if strict else []
    return {
        "passed": not blocking,
        "strict": strict,
        "critical_count": len(critical),
        "warning_count": len(warnings),
        "findings": findings,
    }
