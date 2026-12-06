"""测量工具：点列、MTF、波前、衍射上限。

删掉了 `distortion` / `encircled_energy` / `relative_illumination` / `analyze_raw`：
今天一次没用过；前三个在真实验收里都排在 MTF 之后，第四个是兜底转储，
用 describe_lens + 具体分析就够了。

mtf / first_order 会顺带对照当前 brief（若有），把"这次读数离目标还差多少"直接给出。
"""
from __future__ import annotations

from ..domain import acceptance
from ..domain.limits import diffraction_cutoff, diffraction_mtf, headroom
from ..envelope import as_float, ok
from ._backend import backend_for
from .brief import active_brief
from .registry import schema, tool


@tool(
    "spot",
    "点列图 RMS/几何半径，逐视场。rms_um == 0 表示没有光线到达像面，不是像质完美——出现 0 就不要相信任何 merit。",
    schema({}),
    tags=("measure", "readonly"),
)
def spot(params: dict) -> dict:
    return ok("spot", backend_for(params).spot())


@tool(
    "mtf",
    "FFT MTF 在指定频率的读数（逐视场切/弧向）。这是验收口径。优化时若用 MTFT/MTFS 操作数，Param2=0 才是多色，与这里一致。"
    "有 brief 时附带 against_brief：每个 MTF 目标的实测 vs 目标 vs 是否达标。",
    schema({"frequency": {"type": "number", "minimum": 0.1, "default": 50},
            "task": {"type": "string"}}),
    tags=("measure", "readonly"),
)
def mtf(params: dict) -> dict:
    result = backend_for(params).mtf(as_float(params, "frequency", default=50.0))
    brief = active_brief(params.get("task"))
    if brief is not None:
        result["against_brief"] = acceptance.compare_mtf(brief, result)
    return ok("mtf", result)


@tool(
    "mtf_curve",
    "一次读出整条 MTF 曲线（逐视场 × 切/弧向 × 频率）。用来判断曲线是否随频率单调下降；出现上升说明还有残留球差/彗差。",
    schema({"sampling": {"type": "integer"}, "max_frequency": {"type": "number"}}),
    tags=("measure", "readonly"),
)
def mtf_curve(params: dict) -> dict:
    sampling = params.get("sampling")
    return ok("mtf_curve", backend_for(params).mtf_curve(
        sampling=int(sampling) if sampling else None,
        max_frequency=as_float(params, "max_frequency", optional=True)))


@tool(
    "wavefront",
    "波前图 RMS / PV（波数）。点列进入目标范围后，波前项比点列更能反映 MTF 潜力。",
    schema({}),
    tags=("measure", "readonly"),
)
def wavefront(params: dict) -> dict:
    return ok("wavefront", backend_for(params).wavefront())


@tool(
    "diffraction_limit",
    "用 F# 与波长算 MTF 理论上限。开工前先算：目标高于上限时任何优化都无意义。",
    schema({"f_number": {"type": "number", "minimum": 0.1}, "wavelength_um": {"type": "number", "minimum": 0.1, "default": 0.54607}, "frequency": {"type": "number", "minimum": 0.1, "default": 50}, "measured_mtf": {"type": "number", "minimum": 0, "maximum": 1}}, required=["f_number"]),
    tags=("measure", "readonly"),
)
def diffraction_limit(params: dict) -> dict:
    f_number = as_float(params, "f_number")
    wavelength = as_float(params, "wavelength_um", default=0.54607)
    frequency = as_float(params, "frequency", default=50.0)
    measured = as_float(params, "measured_mtf", optional=True)
    report = headroom(wavelength, f_number, frequency, measured_mtf=measured)
    report["origin"] = "explicit"
    return ok("diffraction_limit", report)
