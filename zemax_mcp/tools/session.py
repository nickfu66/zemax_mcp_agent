"""会话工具：加载、保存、结构摘要、一阶量、枚举发现。

只保留真会用的。`capability_probe` / `select_engine` / `new_design` /
`list_starting_points` / `playbook` 已删除——它们从没在真实设计里被调用过，
而且每个都只包装一次后端调用，直接用 describe_lens / first_order 更省事。
"""
from __future__ import annotations

from ..backends import REGISTRY
from ..envelope import ToolError, as_str, ok
from ._backend import backend_for, resolve_path
from .registry import schema, tool


@tool(
    "list_backends",
    "列出后端、默认项与能力矩阵，并实际尝试连接引擎来确认可达性（available）。"
    "available=false 时 error 给出原因（未安装 OpticStudio / 无授权 / 未装 pythonnet）。",
    schema({}, backend=False),
    tags=("session", "readonly"),
)
def list_backends(params: dict) -> dict:
    items = []
    for name in REGISTRY.names():
        entry: dict = {"name": name, "default": name == REGISTRY.default_name}
        try:
            backend = REGISTRY.instance(name)
            entry["capabilities"] = backend.capabilities().to_dict()
            backend.open()
            entry["available"] = True
        except Exception as exc:  # noqa: BLE001
            entry["available"] = False
            entry["error"] = str(exc)[:200]
        items.append(entry)
    return ok("list_backends", {"backends": items})


@tool(
    "load_design",
    "加载 .zmx（只读入内存，不改原文件），并自动 UpdateStatus。返回面数/视场/波长摘要。"
    "如果 first_order 的 F# >= 10000，先调 add_material_catalogs：那是玻璃目录缺失，不是系统太慢。",
    schema({"path": {"type": "string", "description": "相对仓库根或绝对路径"}}, required=["path"]),
    tags=("session", "write"),
)
def load_design(params: dict) -> dict:
    path = resolve_path(as_str(params, "path"))
    return ok("load_design", backend_for(params).load(path))


@tool(
    "save_design",
    "另存到指定路径。保存后应重新加载复核：Zemax 的自动求解（半口径/边缘厚度）在 LoadFile 时会重算，文件数值可能与内存态不一致。",
    schema({"path": {"type": "string"}}, required=["path"]),
    tags=("session", "write"),
)
def save_design(params: dict) -> dict:
    path = resolve_path(as_str(params, "path"))
    return ok("save_design", backend_for(params).save(path))


@tool(
    "describe_lens",
    "结构摘要：每面类型/半径/厚度/材料/圆锥/半口径/求解，加视场、波长、孔径、光阑。改任何东西之前先读它。",
    schema({}),
    tags=("session", "readonly"),
)
def describe_lens(params: dict) -> dict:
    return ok("describe_lens", backend_for(params).describe())


@tool(
    "first_order",
    "一阶量：EFL / F# / 后焦 / 入瞳。F# >= 10000 表示追迹完全没跑起来（通常是玻璃目录缺失），不是系统太慢。"
    "有 brief 时附带 against_brief：一阶量目标的实测 vs 目标 vs 是否达标。",
    schema({"task": {"type": "string"}}),
    tags=("session", "readonly"),
)
def first_order(params: dict) -> dict:
    from ..domain import acceptance
    from .brief import active_brief
    result = backend_for(params).first_order()
    brief = active_brief(params.get("task"))
    if brief is not None:
        result["against_brief"] = acceptance.compare_first_order(brief, result)
    return ok("first_order", result)


@tool(
    "checkpoint",
    "把当前设计另存为快照（candidates/ 下）。返回路径；恢复用 load_design 读它。",
    schema({"label": {"type": "string"}}, required=["label"]),
    tags=("session", "write"),
)
def checkpoint(params: dict) -> dict:
    label = as_str(params, "label")
    return ok("checkpoint", {"path": backend_for(params).checkpoint(label)})


@tool(
    "add_material_catalogs",
    "加载玻璃目录（如 [\"SCHOTT\"]）。材料所在目录没加载时追迹会静默全失败："
    "表现为 first_order 的 F# >= 10000、spot/MTF 全空，而不会报任何错。"
    "load_design 之后、任何测量之前先调它，然后看 F# 是否恢复正常。",
    schema({"catalogs": {"type": "array", "items": {"type": "string"}}}, required=["catalogs"]),
    tags=("session", "write"),
)
def add_material_catalogs(params: dict) -> dict:
    catalogs = params.get("catalogs")
    if not isinstance(catalogs, list) or not catalogs:
        raise ToolError("tool_param", 'catalogs 必须是非空字符串数组，例如 ["SCHOTT"]')
    names = []
    for item in catalogs:
        if not isinstance(item, str) or not item.strip():
            raise ToolError("tool_param", "catalogs 的每一项必须是非空字符串", got=item)
        names.append(item.strip())
    return ok("add_material_catalogs", backend_for(params).add_material_catalogs(names))


@tool(
    "list_enum_members",
    "列出本机 ZOS-API 枚举成员（SurfaceType / MeritOperandType / OptimizationCycles 等）。不要从文档抄枚举名，不同版本会改名。",
    schema({"enum_name": {"type": "string"}}, required=["enum_name"]),
    tags=("session", "readonly"),
)
def list_enum_members(params: dict) -> dict:
    name = as_str(params, "enum_name")
    return ok("list_enum_members", {"enum": name,
                                    "members": backend_for(params).enum_members(name)})


@tool(
    "describe_tool",
    "查看某个工具的参数、标签与拒绝条件。不确定参数格式时先调它，比读文档可靠——它读的是注册表里的真实 schema。",
    schema({"tool": {"type": "string"}}, required=["tool"]),
    tags=("session", "readonly"),
)
def describe_tool(params: dict) -> dict:
    from .registry import TOOLS
    name = as_str(params, "tool")
    item = TOOLS.get(name)
    if item is None:
        raise ToolError("tool_param", f"未知工具 {name!r}", candidates=sorted(TOOLS))
    return ok("describe_tool", {"name": item.name, "description": item.description,
                                "inputSchema": item.parameters, "tags": list(item.tags)})
