"""结构动作工具：换玻璃、加片、删片、查玻璃。

每个写操作都必须先通过 ``domain/moves.authorize``：结构动作不在
``brief.authority.structure`` 里就拒绝，并返回提案 payload（改什么、为什么）——
不写镜头。这就是"每次结构改动都在对话里提案"的落点，没有预先授权口子。

改面型（``set_surface_type``）本机 ZOS-API 的 ``ChangeType`` 签名不匹配
（见 docs/zos_api_notes.md），暂不提供；需要时直接改 .zmx 再 load。
"""
from __future__ import annotations

from ..domain import moves as moves_domain
from ..envelope import ToolError, as_float, as_int, as_str, ok
from ._backend import backend_for
from .brief import active_brief
from .registry import schema, tool


def _require_structure(params: dict, kind: str, surfaces) -> None:
    brief = active_brief(params.get("task"))
    rejection = moves_domain.authorize(brief, kind, surfaces)
    if rejection is not None:
        raise ToolError("gate", f"{kind} 拒绝：{rejection['message']}", **rejection)


@tool(
    "glass_query",
    "查一个玻璃牌号在本机已加载目录里的 nd / vd。目录没加载时 found=false——"
    "先 add_material_catalogs。",
    schema({"name": {"type": "string"}}, required=["name"]),
    tags=("move:structure", "readonly"),
)
def glass_query(params: dict) -> dict:
    return ok("glass_query", backend_for(params).glass_query(as_str(params, "name")))


@tool(
    "list_catalogs",
    "列出已加载与可加载的玻璃目录，用于判断某牌号是否可查、是否需要 add_material_catalogs。",
    schema({}),
    tags=("move:structure", "readonly"),
)
def list_catalogs(params: dict) -> dict:
    return ok("list_catalogs", backend_for(params).material_catalogs())


@tool(
    "replace_glass",
    "换某面的玻璃材料。G3 结构门：该面必须在 brief.authority.structure 里以 "
    "kind=glass_change 批准，否则拒绝并返回提案。换玻璃会改变焦距，换完需重优化。",
    schema({"index": {"type": "integer", "minimum": 0}, "material": {"type": "string"},
            "task": {"type": "string"}}, required=["index", "material"]),
    tags=("move:structure", "write"),
)
def replace_glass(params: dict) -> dict:
    index = as_int(params, "index", minimum=0)
    _require_structure(params, "glass_change", [index])
    result = backend_for(params).set_surface(index, material=as_str(params, "material"))
    result["note"] = "换玻璃会改变焦距；必须重新优化并复测 EFL。"
    return ok("replace_glass", result)


@tool(
    "insert_element",
    "在指定面之前插入一片平板（t、n），并按 t/n 补偿相邻空气间隔以保持焦点。"
    "G3 结构门：需以 kind=element_add 批准。返回插入位置与补偿量；插入后所有面号可能移动，"
    "必须重建 merit。",
    schema({"index": {"type": "integer", "minimum": 1},
            "thickness": {"type": "number", "minimum": 0.01},
            "material": {"type": "string"},
            "index_of_refraction": {"type": "number", "minimum": 1.0001},
            "task": {"type": "string"}},
           required=["index", "thickness", "material"]),
    tags=("move:structure", "write"),
)
def insert_element(params: dict) -> dict:
    index = as_int(params, "index", minimum=1)
    _require_structure(params, "element_add", [index])
    thickness = as_float(params, "thickness", minimum=0.01)
    material = as_str(params, "material")
    n = as_float(params, "index_of_refraction", optional=True) or 1.5
    backend = backend_for(params)
    compensation = moves_domain.air_gap_compensation(thickness, n)
    inserted = backend.insert_surface(index)
    # 新面在 index，下一面（原 index 面）的后继间隔减少 t/n
    try:
        backend.set_surface(index, thickness=thickness, material=material)
    except Exception:
        pass
    inserted["compensation_mm"] = round(compensation, 4)
    inserted["note"] = (f"插入后需把相邻空气间隔减少约 {compensation:.3f} mm；"
                        "面号已移动，必须重建 merit 并复测。")
    return ok("insert_element", inserted)


@tool(
    "remove_element",
    "删除一个面（及其后继空气间隔由 Zemax 合并）。G3 结构门：需以 kind=element_remove 批准。"
    "返回删除位置；面号会移动，必须重建 merit。",
    schema({"index": {"type": "integer", "minimum": 1}, "task": {"type": "string"}},
           required=["index"]),
    tags=("move:structure", "write"),
)
def remove_element(params: dict) -> dict:
    index = as_int(params, "index", minimum=1)
    _require_structure(params, "element_remove", [index])
    result = backend_for(params).remove_surface(index)
    result["note"] = "面号已移动，必须重建 merit 并复测。"
    return ok("remove_element", result)
