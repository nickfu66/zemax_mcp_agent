"""工具契约测试：每个工具对实现同一协议的后端执行一次，不允许 internal 错误。

为什么需要它
------------
``--selftest`` 只校验 schema 形状，四个冒烟工具都不碰后端，所以"工具传的参数类型
和后端签名不一致"这类 bug 能一直通过自检（实测 ``set_fields`` / ``set_wavelengths``
传 dict 给 ``float()``；``list_backends`` 对 dataclass 调 ``.get()``）。

本测试用假后端把全部工具真实执行一遍，要求每个工具都返回 ``ok``；另外对几个
"信封成功但结果是错的"的工具单独断言结果内容——``list_backends`` 曾经对
``Capabilities`` 调 ``.get()``，异常被吞掉后返回 ``available=false``，
信封层面完全看不出问题。
"""
from __future__ import annotations

import pytest

from zemax_mcp import dispatch
from zemax_mcp.backends import REGISTRY
from zemax_mcp.backends.base import Capabilities


def _surfaces() -> list[dict]:
    def surf(index, **kw):
        base = {"index": index, "type": "Standard", "radius": None, "thickness": None,
                "material": "", "conic": 0.0, "semi_diameter": 10.0, "comment": "",
                "coating": "", "is_stop": False, "is_object": False, "is_image": False,
                "radius_solve": "Fixed", "thickness_solve": "Fixed", "conic_solve": "Fixed"}
        base.update(kw)
        return base

    return [
        surf(0, is_object=True),
        surf(1, radius=40.0, thickness=5.0, is_stop=True),
        surf(2, radius=-40.0, thickness=5.0, material="N-BK7"),
        surf(3, radius=200.0, thickness=40.0),
        surf(4, is_image=True, semi_diameter=8.0),
    ]


class FakeBackend:
    """实现工具层用到的全部后端方法，签名与 ZosBackend 一致。"""

    name = "fake"

    def open(self) -> "FakeBackend":
        return self

    def close(self) -> None:
        return None

    def capabilities(self) -> Capabilities:
        return Capabilities(name="fake", engine="fake", requires_license=False)

    # 会话
    def load(self, path: str) -> dict:
        return {"path": path, "number_of_surfaces": 5}

    def save(self, path: str) -> dict:
        return {"path": path, "bytes": 2048}

    def checkpoint(self, label: str, directory: str | None = None) -> str:
        return f"{label}.zmx"

    def describe(self) -> dict:
        return {
            "path": "fake.zmx", "system_name": "fake", "number_of_surfaces": 5,
            "stop_surface": 1, "surface_count_glass": 1, "surfaces": _surfaces(),
            "fields": [{"index": i, "x": 0.0, "y": float(10 * i), "weight": 1.0}
                       for i in range(3)],
            "field_type": "Angle",
            "wavelengths": [{"index": i, "wavelength_um": w, "weight": 1.0,
                             "primary": i == 0}
                            for i, w in enumerate((0.486, 0.546, 0.656))],
            "aperture": {"type": "EntrancePupilDiameter", "value": 10.0},
            "value_basis": "MODEL",
        }

    def first_order(self) -> dict:
        return {"effective_focal_length_mm": 50.0, "f_number": 4.0,
                "back_focal_length_mm": 40.0, "value_basis": "MODEL"}

    def group_first_order(self, start: int, stop: int) -> float:
        return 50.0

    def enum_members(self, enum_name: str) -> list[str]:
        return ["Standard", "EvenAsphere"]

    # 编辑
    def set_surface(self, index: int, **fields) -> dict:
        return {"index": index, "written": dict(fields)}

    def set_solve(self, index: int, field: str, kind: str = "variable") -> dict:
        return {"index": index, "field": field, "solve": kind}

    def set_surface_type(self, index: int, surface_type: str) -> dict:
        return {"index": index, "before": "Standard", "after": surface_type}

    def isolate_group(self, start: int, stop: int) -> dict:
        return {"start": start, "stop": stop, "surfaces_in_group": stop - start + 1,
                "first_order": {"effective_focal_length_mm": 50.0}}

    def splice_back(self) -> dict:
        return {"restored": True, "start": 2, "stop": 3,
                "first_order": {"effective_focal_length_mm": 50.0}}

    def read_parms(self, index: int) -> dict:
        return {"index": index, "parms": {"parm1": 0.0, "parm2": -1.5e-4}}

    def set_aperture(self, aperture_type: str, value: float) -> dict:
        return {"type": aperture_type, "value": float(value)}

    def set_fields(self, values, field_type: str = "angle", weights=None) -> dict:
        return {"fields": [float(v) for v in values], "field_type": field_type}

    def set_wavelengths(self, values, weights=None) -> dict:
        return {"wavelengths": [float(v) for v in values]}

    def set_stop(self, index: int) -> dict:
        return {"stop_surface": index}

    def insert_surface(self, index: int) -> dict:
        return {"inserted_at": index, "number_of_surfaces": 6}

    def remove_surface(self, index: int) -> dict:
        return {"removed": index, "number_of_surfaces": 4}

    def material_catalogs(self) -> dict:
        return {"in_use": ["SCHOTT"], "available": ["SCHOTT", "CDGM"]}

    def glass_query(self, name: str) -> dict:
        return {"name": name, "found": True, "Nd": 1.5168, "Vd": 64.17}

    def variable_count(self) -> int:
        return 6

    # 评价函数
    def clear_merit(self) -> dict:
        return {"operands": 0}

    def merit_value(self) -> float:
        return 0.12

    def add_operand(self, operand: str, *, target: float = 0.0, weight: float = 1.0,
                    cells: dict | None = None) -> dict:
        return {"operand": operand, "target": target, "weight": weight, "value": 0.0,
                "cells": dict(cells or {}), "headers": {}, "index": 0}

    def remove_operand(self, index: int) -> dict:
        return {"removed": index}

    def list_operands(self, *, with_cells: bool = False) -> dict:
        row = {"index": 1, "type": "EFFL", "target": 50.0, "weight": 20.0,
               "value": 50.0, "contribution": 0.0}
        if with_cells:
            row["cells"] = {f"Param{n}": "0" for n in range(1, 9)}
        return {"count": 1, "operands": [row]}

    def operand_schema(self, operand: str) -> dict:
        return {"operand": operand, "cells": {"Param1": "Wave"}}

    def add_material_catalogs(self, names) -> dict:
        return {"added": list(names)}

    # 优化
    def preflight(self) -> dict:
        return {"ready": True, "issues": [], "variables": 6, "operands": 3, "merit": 0.12}

    def optimize(self, *, algorithm: str = "DampedLeastSquares",
                 cycles: str = "Fixed_10_Cycles", timeout_s: int = 120) -> dict:
        return {"verdict": "improved", "merit_before": 0.2, "merit_after": 0.12,
                "status": "ok", "succeeded": True, "algorithm": algorithm,
                "cycles": cycles, "value_basis": "MODEL"}

    def hammer(self, *, timeout_s: int = 300) -> dict:
        return {"verdict": "improved", "merit_before": 0.2, "merit_after": 0.12,
                "status": "ok", "succeeded": True}

    def quick_focus(self) -> dict:
        return {"ok": True, "before": {"back_focal_length_mm": 40.0},
                "after": {"back_focal_length_mm": 40.5}}

    # 测量
    def spot(self) -> dict:
        return {"per_field": [{"field_index": i, "rms_um": 5.0 + i,
                               "per_wave": [{"wave_index": None, "rms_um": 5.0 + i}]}
                              for i in range(3)],
                "max_rms_um": 7.0, "unit": "um", "composite_wavelengths": True,
                "value_basis": "MODEL"}

    def mtf(self, frequency: float = 50.0) -> dict:
        return {"frequency_lp_per_mm": frequency,
                "per_field": [{"field_index": i, "tangential": 0.5, "sagittal": 0.5}
                              for i in range(3)],
                "min_mtf": 0.5, "value_basis": "MODEL"}

    def mtf_curve(self, *, sampling: int | None = None,
                  max_frequency: float | None = None) -> dict:
        freqs = [0.0, 10.0, 20.0, 30.0, 40.0, 50.0]
        values = [1.0, 0.9, 0.8, 0.7, 0.6, 0.5]
        return {"per_field": [{"field_index": i, "frequencies": freqs,
                               "tangential": values, "sagittal": values}
                              for i in range(3)],
                "applied": {"sampling": sampling, "max_frequency": max_frequency},
                "value_basis": "MODEL"}

    def wavefront(self) -> dict:
        return {"rms": 0.1, "pv": 0.5, "unit": "waves", "value_basis": "ESTIMATE"}


_PATHS: dict[str, str] = {}


@pytest.fixture(autouse=True)
def fake_backend_only(monkeypatch, tmp_path):
    """只留假后端，避免测试去连真实 OpticStudio。"""
    monkeypatch.setattr(REGISTRY, "_factories", {"fake": FakeBackend})
    monkeypatch.setattr(REGISTRY, "_instances", {})
    monkeypatch.setattr(REGISTRY, "_default", "fake")

    # brief 工具会写 cases/<task>/brief.json；重定向到临时目录，避免污染仓库。
    from zemax_mcp.tools import brief as brief_tool
    monkeypatch.setattr(brief_tool, "_brief_path", lambda task: tmp_path / task / "brief.json")
    # 账本工具写 cases/<task>/ledger.jsonl 与 snapshots/；一并重定向。
    from zemax_mcp.tools import ledger as ledger_tool
    ledger_file = tmp_path / "fake" / "ledger.jsonl"
    snapshots = tmp_path / "fake" / "snapshots"
    monkeypatch.setattr(ledger_tool, "_paths", lambda task: (ledger_file, snapshots))
    # 配方工具写 cases/<task>/recipes/；重定向。
    from zemax_mcp.tools import recipes as recipes_tool
    monkeypatch.setattr(recipes_tool, "_recipe_path", lambda task: tmp_path / task / "recipes")
    # 预置一个已接受的节点 + 它的 .zmx 快照，供 rollback / resume 使用。
    import json as _json
    snapshots.mkdir(parents=True, exist_ok=True)
    snapshot = snapshots / "node-0001.zmx"
    snapshot.write_text("VERS 1\n", encoding="utf-8")
    ledger_file.parent.mkdir(parents=True, exist_ok=True)
    ledger_file.write_text(_json.dumps({
        "node": 1, "parent": 0, "tier": "accept",
        "move": {"class": "continuous", "tool": "set_variables", "args": {}},
        "brief_version": 1, "measured": {}, "verdict": "accepted",
        "accepted": True, "best": True, "zmx": str(snapshot),
    }) + "\n", encoding="utf-8")

    # diff_prescription 需要两个真实 .zmx 文件；生成最小的 UTF-8 文本对。
    before = tmp_path / "before.zmx"
    after = tmp_path / "after.zmx"
    body = "VERS 1\nSURF 0\n  TYPE STANDARD\nSURF 1\n  TYPE STANDARD\n  CURV {c}\n"
    before.write_text(body.format(c="0.05"), encoding="utf-8")
    after.write_text(body.format(c="0.05"), encoding="utf-8")
    _PATHS.update(before=str(before), after=str(after), optout=str(tmp_path / "opt_out.zmx"))
    # optimize/hammer 受 G1 门约束：预置一份已过可行性的 brief。
    feasible = {
        "version": 1, "task": "fake",
        "targets": [{"id": "mtf", "kind": "image_quality", "metric": "MTF",
                     "frequency_lp_mm": 35, "field": "worst", "direction": "both",
                     "op": ">=", "value": 0.3}],
        "authority": {"continuous": [1, 2, 3],
                      "structure": [
                          {"kind": "glass_change", "surfaces": [2],
                           "approved_at": "2026-12-06T00:00:00", "rationale": "test"},
                          {"kind": "element_add", "surfaces": [2],
                           "approved_at": "2026-12-06T00:00:00", "rationale": "test"},
                          {"kind": "element_remove", "surfaces": [2],
                           "approved_at": "2026-12-06T00:00:00", "rationale": "test"},
                          {"kind": "surface_type_change", "surfaces": [2],
                           "approved_at": "2026-12-06T00:00:00", "rationale": "test"},
                          {"kind": "isolate_group", "surfaces": [2, 3],
                           "approved_at": "2026-12-06T00:00:00", "rationale": "test"},
                      ]},
        "feasibility": {"checked": True, "feasible": True, "notes": ""},
        "history": [{"version": 1, "at": "2026-12-06T00:00:00", "reason": "test"}],
    }
    monkeypatch.setattr(brief_tool, "_ACTIVE", {"fake": feasible})


ARGS: dict[str, dict] = {
    "list_backends": {},
    "load_design": {"path": "x.zmx"},
    "save_design": {"path": "out.zmx"},
    "describe_lens": {},
    "first_order": {},
    "checkpoint": {"label": "c1"},
    "list_enum_members": {"enum_name": "SurfaceType"},
    "describe_tool": {"tool": "diagnose"},
    "set_surface": {"index": 2, "fields": {"radius": -40.0}},
    "set_solve": {"index": 2, "field": "radius", "kind": "variable"},
    "set_variables": {"surfaces": [1, "2..3"], "fields": ["radius", "thickness"],
                      "kind": "variable",
                      "authority": {"surfaces": [1, 2, 3], "fields": ["radius", "thickness"]}},
    "capture_state": {"surfaces": [1, 2], "label": "c1"},
    "restore_state": {"label": "c1"},
    "set_aperture": {"type": "EntrancePupilDiameter", "value": 10.0},
    "set_fields": {"fields": [{"x": 0, "y": 0, "weight": 1},
                              {"x": 0, "y": 10, "weight": 1},
                              {"x": 0, "y": 20, "weight": 2}]},
    "set_wavelengths": {"wavelengths": [{"wavelength_um": 0.486, "weight": 1, "primary": False},
                                        {"wavelength_um": 0.546, "weight": 1, "primary": True},
                                        {"wavelength_um": 0.656, "weight": 1, "primary": False}]},
    "set_stop": {"index": 1},
    "spot": {},
    "mtf": {"frequency": 35},
    "mtf_curve": {"sampling": 64, "max_frequency": 50},
    "wavefront": {},
    "diffraction_limit": {"f_number": 4.0, "frequency": 50},
    "optimize": {"algorithm": "DampedLeastSquares", "cycles": "Fixed_10_Cycles",
                 "timeout_s": 60, "save_after": "@optout"},
    "hammer": {"timeout_s": 60},
    "quick_focus": {},
    "diagnose": {"freq_target": 35, "freq_stretch": 40},
    "clear_merit": {},
    "check_merit": {},
    "draft_brief": {"task": "contract",
                    "targets": [{"id": "mtf", "kind": "image_quality", "metric": "MTF",
                                 "frequency_lp_mm": 35, "field": "worst",
                                 "direction": "both", "op": ">=", "value": 0.3}],
                    "authority": {"continuous": [1, 2, 3]}},
    "check_brief": {"task": "fake"},
    "brief_status": {"task": "fake"},
    "revise_brief": {"task": "fake", "reason": "收紧容差"},
    "feasibility": {"task": "fake"},
    "evaluate_round": {"task": "fake", "tier": "accept", "move_class": "continuous",
                       "tool_name": "set_variables", "move_args": {"surfaces": [1]},
                       "diff": {"authorized_only": True, "changed": [1]}},
    "ledger": {"task": "fake"},
    "rollback": {"task": "fake", "node": 1},
    "resume": {"task": "fake"},
    "glass_query": {"name": "N-BK7"},
    "list_catalogs": {},
    "replace_glass": {"index": 2, "material": "N-SF6", "task": "fake"},
    "insert_element": {"index": 2, "thickness": 2.5, "material": "N-BK7",
                       "index_of_refraction": 1.589, "task": "fake"},
    "remove_element": {"index": 2, "task": "fake"},
    "set_surface_type": {"index": 2, "surface_type": "EvenAspheric", "task": "fake"},
    "isolate_group": {"start": 2, "stop": 3, "task": "fake"},
    "splice_back": {"task": "fake"},
    "diff_prescription": {"before": "@before", "after": "@after", "allowed": [1, 2]},
    "scan_start": {"frequency": 50, "axis1": {"surface": 2, "field": "thickness",
                                              "start": 4.0, "stop": 6.0, "step": 1.0}},
    "list_merit_recipes": {},
    "apply_merit_recipe": {"recipe": "efl_locked_maximin", "fields": [1, 2],
                           "efl_target": 50.0, "freqs": [35.0],
                           "thickness_bounds": {"2": [-30.0, -0.5]}},
    "save_merit_recipe": {"task": "fake", "name": "current"},
    "add_operand": {"operand": "MTFT", "target": 0.35, "weight": 4.0,
                    "cells": {"Param1": 1, "Param2": 0, "Param3": 1, "Param4": 35.0}},
    "remove_operand": {"index": 1},
    "list_operands": {"with_cells": True},
    "operand_schema": {"operand": "MTFT"},
    "add_material_catalogs": {"catalogs": ["SCHOTT"]},
}


def test_every_tool_has_contract_args():
    from zemax_mcp import TOOLS

    missing = sorted(set(TOOLS) - set(ARGS))
    assert not missing, f"新增工具没有契约参数：{missing}"


def test_args_have_no_stale_entries():
    """ARGS 里的每个名字都必须是真实工具——删了工具就要同步删参数，否则会误报通过。"""
    from zemax_mcp import TOOLS

    stale = sorted(set(ARGS) - set(TOOLS))
    assert not stale, f"ARGS 里有已删除的工具：{stale}"


REMOVED_TOOLS = (
    "restore_checkpoint",  # 与 load_design 同一个后端调用
    "merit_value",         # optimize 的 preflight 已返回 merit
    "preflight",           # 被 check_merit 吸收（工具层与后端方法都已删除）
    "set_all_variables",   # 全开，与授权面冲突
    "plan_campaign",       # 写死的阶段教条
    "run_campaign",        # 评价函数藏在领域代码里，是 merit 失控的发生地
    "diagnose_lens",       # 重写为 diagnose
)


@pytest.mark.parametrize("name", REMOVED_TOOLS)
def test_removed_tools_are_gone(name):
    """删掉的工具必须真的不在注册表里，且 dispatch 报未知工具而不是别的错。"""
    from zemax_mcp import TOOLS

    assert name not in TOOLS, f"{name} 应该已删除"
    env = dispatch(name, {})
    assert not env["ok"], env
    assert env["error_family"] == "tool_param", env
    assert "未知工具" in env["error"], env


@pytest.mark.parametrize("name", sorted(ARGS))
def test_tool_succeeds_against_conforming_backend(name):
    """后端实现了协议、参数合法时，每个工具都必须成功。

    只断言信封层：优化结论（verdict）在 result 里，不在这里判。
    """
    args = {k: (_PATHS.get(v[1:], v) if isinstance(v, str) and v.startswith("@") else v)
            for k, v in ARGS[name].items()}
    env = dispatch(name, {**args, "backend": "fake"})
    assert env["ok"], (
        f"{name} 失败：family={env.get('error_family')} error={env.get('error')} "
        f"| {env.get('details', {}).get('traceback', '')}"
    )


def test_revise_brief_can_approve_structure():
    """revise_brief 的 structure 参数必须真的追加批准记录（此前文案指向不存在的工具）。"""
    from zemax_mcp.tools import brief as brief_tool

    before = brief_tool._ACTIVE["fake"]["version"]
    env = dispatch("revise_brief", {
        "task": "fake", "reason": "批准换玻璃",
        "structure": {"kind": "glass_change", "surfaces": [33], "rationale": "实测需要"}})
    assert env["ok"], env
    brief = brief_tool._ACTIVE["fake"]
    assert brief["version"] == before + 1
    assert any(r["kind"] == "glass_change" and r["surfaces"] == [33]
               for r in brief["authority"]["structure"])


def test_efl_locked_maximin_auto_weights_worst_field():
    """efl_locked_maximin 必须名副其实：没给 weights 时自动给最差视场加权。"""
    env = dispatch("apply_merit_recipe", {
        "recipe": "efl_locked_maximin", "fields": [1, 2, 3], "efl_target": 50.0,
        "freqs": [35.0], "backend": "fake"})
    assert env["ok"], env
    assert env["result"]["maximin_applied"] is True, env["result"]


def test_list_backends_reports_reachable_backend_as_available():
    """假后端能 open()，就必须报 available=true——不能靠吞异常给出"不可用"。"""
    env = dispatch("list_backends", {})
    assert env["ok"], env
    entry = env["result"]["backends"][0]
    assert entry["available"] is True, entry
    assert "error" not in entry, entry
    assert entry["capabilities"]["engine"] == "fake", entry


def test_evaluate_round_measures_efly_target():
    """回归：EFLY 子组焦距目标必须被 evaluate_round 实测，不能永远 unknown。"""
    from zemax_mcp.tools import brief as brief_tool

    brief = brief_tool._ACTIVE["fake"]
    brief["targets"] = [{"id": "efl_group", "kind": "first_order", "metric": "EFLY",
                         "surfaces": [2, 3], "op": "==", "value": 50.0,
                         "tolerance": 0.5}]
    brief_tool._ACTIVE["fake"] = brief
    env = dispatch("evaluate_round", {"task": "fake", "move_class": "continuous",
                                      "backend": "fake"})
    assert env["ok"], env
    rows = env["result"]["verdict"]["results"]
    assert rows[0]["pass"] is True, rows  # 假后端 group_first_order 返回 50.0
    assert rows[0]["measured"] == 50.0


def test_set_fields_sends_floats_to_backend():
    env = dispatch("set_fields", {**ARGS["set_fields"], "backend": "fake"})
    assert env["ok"], env
    assert env["result"]["fields"] == [0.0, 10.0, 20.0], env["result"]


def test_set_fields_rejects_x_field_instead_of_dropping_it():
    env = dispatch("set_fields", {"fields": [{"x": 5, "y": 10}], "backend": "fake"})
    assert not env["ok"]
    assert env["error_family"] == "tool_param", env


def test_set_wavelengths_sends_floats_and_warns_on_primary():
    env = dispatch("set_wavelengths", {**ARGS["set_wavelengths"], "backend": "fake"})
    assert env["ok"], env
    assert env["result"]["wavelengths"] == [0.486, 0.546, 0.656], env["result"]
    assert env["result"].get("warnings"), "primary 不生效必须明确告知，不能静默丢弃"
