"""OpticStudio ZOS-API 后端。

所有调用都在一个进程内串行执行（单座位、单引擎）。关键 API 行为均在本机
实测过，坑位记录在 ``docs/zos_api_notes.md``，不要凭记忆改。
"""
from __future__ import annotations

import math
import os
import threading
from pathlib import Path
from typing import Any, Iterable

from ..config import CANDIDATES_DIR, find_install_dir
from ..envelope import ToolError
from .base import Capabilities

# 必须在 import clr 之前设置；pythonnet 3.x 默认 coreclr，ZOS-API 需要 .NET Framework
os.environ.setdefault("PYTHONNET_RUNTIME", "netfx")

_ENUM_PATHS = {
    "AnalysisIDM": "Analysis.AnalysisIDM",
    "MeritOperandType": "Editors.MFE.MeritOperandType",
    "MeritColumn": "Editors.MFE.MeritColumn",
    "SurfaceType": "Editors.LDE.SurfaceType",
    "ApertureType": "SystemData.ZemaxApertureType",
    "FieldType": "SystemData.FieldType",
    "OptimizationAlgorithm": "Tools.Optimization.OptimizationAlgorithm",
    "OptimizationCycles": "Tools.Optimization.OptimizationCycles",
    "OptimizationType": "Tools.Optimization.OptimizationType",
}

_SURFACE_FIELDS = {
    "radius": "Radius",
    "thickness": "Thickness",
    "material": "Material",
    "conic": "Conic",
    "semi_diameter": "SemiDiameter",
    "comment": "Comment",
    "coating": "Coating",
}

# 非球面系数在 LDE 里是第 12..19 列（PARM1..8）；ZOS-API 只能用列号访问。
PARM_COLUMNS = {f"parm{n}": 11 + n for n in range(1, 9)}



def _count_surf_blocks(path: Path) -> int:
    """数 .zmx 里的 SURF 块数量，用于校验 LoadFile 是否真的加载完整。"""
    try:
        raw = path.read_bytes()
        text = raw.decode("utf-16-le", errors="ignore") if raw[:2] == b"\xff\xfe" \
            else raw.decode("latin1", errors="ignore")
        return sum(1 for line in text.splitlines() if line.strip().startswith("SURF "))
    except Exception:
        return 0

def _finite(value: Any, default=None):
    try:
        number = float(value)
    except Exception:
        return default
    return number if math.isfinite(number) else default


class ZosBackend:
    name = "zos"

    def __init__(self, install_dir: str | None = None):
        self.install_dir = install_dir or find_install_dir()
        self._lock = threading.RLock()
        self._app = None
        self._system = None
        self._Z = None
        self._enums: dict[str, Any] = {}
        self._path: str | None = None
        self._open_error: str | None = None
        self._isolate: dict | None = None

    # ------------------------------------------------------------------
    # 生命周期
    # ------------------------------------------------------------------
    @property
    def is_open(self) -> bool:
        return self._app is not None and self._system is not None

    def open(self) -> "ZosBackend":
        with self._lock:
            if self.is_open:
                return self
            if not self.install_dir:
                raise ToolError(
                    "backend_unavailable",
                    "找不到 OpticStudio 安装目录（需包含 ZOSAPI_Interfaces.dll）。"
                    "设置环境变量 ZEMAX_INSTALL_DIR 或 data/config.json 的 install_dir。",
                )
            try:
                import pythonnet
                try:
                    pythonnet.load("netfx")
                except Exception:
                    pass  # 已加载时重复 load 会报错，忽略
                import clr
            except Exception as exc:  # noqa: BLE001
                raise ToolError(
                    "backend_unavailable",
                    f"pythonnet 不可用：{exc}。请用装有 pythonnet 的 Python 解释器运行。",
                ) from exc

            install = Path(self.install_dir)
            try:
                clr.AddReference(str(install / "ZOSAPI_Interfaces.dll"))
                clr.AddReference(str(install / "ZOSAPI.dll"))
                import ZOSAPI  # type: ignore

                self._Z = ZOSAPI
                connection = ZOSAPI.ZOSAPI_Connection()
                app = connection.CreateNewApplication()
                if app is None:
                    raise ToolError("engine_error", "CreateNewApplication() 返回 None")
                if not bool(app.IsValidLicenseForAPI):
                    try:
                        app.CloseApplication()
                    except Exception:
                        pass
                    raise ToolError(
                        "license",
                        "IsValidLicenseForAPI=False：当前授权不允许 ZOS-API 调用。",
                    )
                self._app = app
                self._system = app.PrimarySystem
                self._open_error = None
                return self
            except ToolError:
                raise
            except Exception as exc:  # noqa: BLE001
                self._open_error = f"{type(exc).__name__}: {exc}"
                raise ToolError("backend_unavailable", f"连接 OpticStudio 失败：{exc}") from exc

    def close(self) -> None:
        with self._lock:
            if self._app is not None:
                try:
                    self._app.CloseApplication()
                except Exception:
                    pass
            self._app = None
            self._system = None

    def __enter__(self):
        return self.open()

    def __exit__(self, *exc):
        self.close()

    @property
    def system(self):
        if not self.is_open:
            self.open()
        return self._system

    def _require_system(self):
        if not self.is_open:
            raise ToolError("not_loaded", "尚未打开镜头；先调用 load_design 或 new_design。")
        return self._system

    def capabilities(self) -> Capabilities:
        return Capabilities(
            name="zos",
            engine="Ansys Zemax OpticStudio / ZOS-API",
            requires_license=True,
            can_read=True,
            can_write=True,
            can_optimize=True,
            can_analyze=True,
            can_merit=True,
            can_checkpoint=True,
            value_basis="MODEL",
            notes=[
                "序列模式（sequential）为主；非序列/NSC 未封装。",
                "单进程单引擎串行；不要并发调用同一后端。",
                "分析结果的单位随 OpticStudio 设置；本后端对 spot 固定返回 μm。",
            ],
        )

    # ------------------------------------------------------------------
    # 枚举
    # ------------------------------------------------------------------
    def _enum_type(self, name: str):
        if name in self._enums:
            return self._enums[name]
        path = _ENUM_PATHS.get(name)
        if not path:
            raise ToolError("api_mismatch", f"unknown enum {name!r}")
        obj = self._Z
        try:
            for part in path.split("."):
                obj = getattr(obj, part)
        except Exception as exc:  # noqa: BLE001
            raise ToolError("api_mismatch", f"enum {name} 不可用：{exc}") from exc
        self._enums[name] = obj
        return obj

    def enum_members(self, enum_name: str) -> list[str]:
        if not self.is_open:
            self.open()
        from System import Enum

        return list(Enum.GetNames(self._enum_type(enum_name)))

    def resolve_enum(self, enum_name: str, member: str | int):
        from System import Enum

        enum_type = self._enum_type(enum_name)
        names = list(Enum.GetNames(enum_type))
        if isinstance(member, int):
            return Enum.ToObject(enum_type, member)
        if member in names:
            return getattr(enum_type, member)
        lowered = str(member).lower()
        exact_case = [n for n in names if n.lower() == lowered]
        if len(exact_case) == 1:
            return getattr(enum_type, exact_case[0])
        hits = [n for n in names if lowered in n.lower()]
        if len(hits) == 1:
            return getattr(enum_type, hits[0])
        if len(hits) > 1:
            raise ToolError("api_mismatch", f"{enum_name} 中 {member!r} 有歧义",
                            candidates=hits[:20])
        raise ToolError("api_mismatch", f"{enum_name} 中没有 {member!r}",
                        candidates=names[:30])

    # ------------------------------------------------------------------
    # 文件
    # ------------------------------------------------------------------
    def load(self, path: str) -> dict:
        with self._lock:
            system = self.system
            # 必须转绝对路径：LoadFile 是相对 OpticStudio 自己的工作目录解析的，
            # 传相对路径会"加载成功但系统还是空的"（实测：面数 44 的文件读进来只有 3 面，
            # F/# 变 10000）。这是最隐蔽的一类失败，必须 resolve + 校验。
            target = Path(path).expanduser().resolve()
            if not target.is_file():
                raise ToolError("file_not_found", f"文件不存在：{target}")
            if target.suffix.lower() != ".zmx":
                raise ToolError("tool_param", f"只支持 .zmx：{target}")
            expected = _count_surf_blocks(target)
            try:
                loaded = system.LoadFile(str(target), False)
            except Exception as exc:  # noqa: BLE001
                raise ToolError("engine_error", f"LoadFile 失败：{exc}") from exc
            if loaded is False:
                raise ToolError("engine_error", f"LoadFile 返回 False：{target}")
            got = int(system.LDE.NumberOfSurfaces)
            if expected and got < expected:
                raise ToolError(
                    "engine_error",
                    f"加载不完整：文件有 {expected} 个 SURF，系统只有 {got} 面",
                    path=str(target))
            # LoadFile 之后系统状态是脏的：不 UpdateStatus 就测量会拿到旧的一阶量/追迹结果。
            system.UpdateStatus()
            self._path = str(target)
            return self.describe()

    def save(self, path: str) -> dict:
        with self._lock:
            system = self.system
            # 同样必须转绝对路径：SaveAs 相对 OpticStudio 自己的工作目录解析，
            # 传相对路径会"保存成功但文件不在你期望的地方"（实测直接报未产生文件）。
            target = Path(path).expanduser().resolve()
            target.parent.mkdir(parents=True, exist_ok=True)
            try:
                system.SaveAs(str(target))
            except Exception as exc:  # noqa: BLE001
                raise ToolError("write_mismatch", f"SaveAs 失败：{exc}") from exc
            if not target.is_file() or target.stat().st_size < 100:
                raise ToolError("write_mismatch", f"SaveAs 未产生有效文件：{target}")
            self._path = str(target)
            return {"path": str(target), "bytes": target.stat().st_size}

    def checkpoint(self, label: str, directory: str | None = None) -> str:
        directory = str(Path(directory or CANDIDATES_DIR).expanduser().resolve())
        safe = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in label)[:60]
        safe = safe or "checkpoint"
        target = Path(directory) / f"{safe}.zmx"
        index = 1
        while target.exists():
            target = Path(directory) / f"{safe}_{index}.zmx"
            index += 1
        self.save(str(target))
        return str(target)

    # ------------------------------------------------------------------
    # 读取
    # ------------------------------------------------------------------
    def describe(self) -> dict:
        with self._lock:
            system = self._require_system()
            lde = system.LDE
            surfaces = []
            for index in range(lde.NumberOfSurfaces):
                surf = lde.GetSurfaceAt(index)
                surfaces.append({
                    "index": index,
                    "type": str(getattr(surf, "TypeName", getattr(surf, "Type", "unknown"))),
                    "radius": _finite(getattr(surf, "Radius", None)),
                    "thickness": _finite(getattr(surf, "Thickness", None)),
                    "material": str(getattr(surf, "Material", "") or ""),
                    "conic": _finite(getattr(surf, "Conic", None)),
                    "semi_diameter": _finite(getattr(surf, "SemiDiameter", None)),
                    "comment": str(getattr(surf, "Comment", "") or ""),
                    "coating": str(getattr(surf, "Coating", "") or ""),
                    "is_stop": bool(getattr(surf, "IsStop", False)),
                    "is_object": bool(getattr(surf, "IsObject", False)),
                    "is_image": bool(getattr(surf, "IsImage", False)),
                    "radius_solve": self._solve_name(surf, "RadiusCell"),
                    "thickness_solve": self._solve_name(surf, "ThicknessCell"),
                    "conic_solve": self._solve_name(surf, "ConicCell"),
                })
            sd = system.SystemData
            fields = []
            for index in range(1, sd.Fields.NumberOfFields + 1):
                field = sd.Fields.GetField(index)
                fields.append({"index": index - 1, "x": _finite(field.X),
                               "y": _finite(field.Y), "weight": _finite(field.Weight)})
            waves = []
            for index in range(1, sd.Wavelengths.NumberOfWavelengths + 1):
                wave = sd.Wavelengths.GetWavelength(index)
                waves.append({"index": index - 1, "wavelength_um": _finite(wave.Wavelength),
                              "weight": _finite(wave.Weight),
                              "primary": bool(getattr(wave, "IsPrimary", False))})
            return {
                "path": self._path,
                "system_name": str(getattr(system, "SystemName", "") or ""),
                "number_of_surfaces": lde.NumberOfSurfaces,
                "stop_surface": int(lde.StopSurface),
                "surface_count_glass": sum(1 for s in surfaces if s["index"] > 0 and s["material"]),
                "surfaces": surfaces,
                "fields": fields,
                "field_type": str(sd.Fields.GetFieldType()),
                "wavelengths": waves,
                "aperture": {
                    "type": str(sd.Aperture.ApertureType),
                    "value": _finite(sd.Aperture.ApertureValue),
                },
                "value_basis": "MODEL",
            }

    @staticmethod
    def _solve_name(surf, cell_name: str) -> str:
        try:
            return str(getattr(surf, cell_name).GetSolveData().Type)
        except Exception:
            return "unknown"

    def first_order(self) -> dict:
        with self._lock:
            system = self._require_system()
            try:
                raw = system.LDE.GetFirstOrderData()
                values = [_finite(v) for v in raw] if isinstance(raw, (tuple, list)) else []
            except Exception as exc:  # noqa: BLE001
                raise ToolError("api_mismatch", f"GetFirstOrderData 失败：{exc}") from exc
            labels = ["effective_focal_length_mm", "f_number", "back_focal_length_mm",
                      "front_focal_length_mm", "paraxial_extra"]
            out = {"raw": values, "value_basis": "MODEL"}
            for label, value in zip(labels, values):
                out[label] = value
            sd = system.SystemData
            out["aperture_type"] = str(sd.Aperture.ApertureType)
            out["aperture_value"] = _finite(sd.Aperture.ApertureValue)
            return out

    # ------------------------------------------------------------------
    # 编辑
    # ------------------------------------------------------------------
    def set_surface(self, index: int, **fields) -> dict:
        with self._lock:
            lde = self._require_system().LDE
            if not 0 <= index < lde.NumberOfSurfaces:
                raise ToolError("tool_param", f"面序号越界：{index}（共 {lde.NumberOfSurfaces} 面）")
            surf = lde.GetSurfaceAt(index)
            written = {}
            for key, value in fields.items():
                if key in PARM_COLUMNS:
                    cell = surf.GetCellAt(PARM_COLUMNS[key])
                    try:
                        cell.DoubleValue = float(value)
                        got = _finite(cell.DoubleValue)
                    except Exception as exc:  # noqa: BLE001
                        raise ToolError(
                            "tool_param",
                            f"面 {index} 没有 {key}（该面型不是非球面）或写入失败：{exc}") from exc
                    if got is None or abs(got - float(value)) > max(1e-12, abs(float(value)) * 1e-9):
                        raise ToolError("write_mismatch", f"{key} 写入 {value}，回读 {got}")
                    written[key] = got
                    continue
                if key not in _SURFACE_FIELDS:
                    raise ToolError("tool_param", f"不支持的字段 {key!r}",
                                    supported=list(_SURFACE_FIELDS))
                attr = _SURFACE_FIELDS[key]
                try:
                    setattr(surf, attr, value)
                    got = getattr(surf, attr)
                except Exception as exc:  # noqa: BLE001
                    raise ToolError("write_mismatch", f"写 {key} 失败：{exc}") from exc
                if key in ("radius", "thickness", "conic", "semi_diameter"):
                    if _finite(got) is None or _finite(value) is None:
                        raise ToolError("write_mismatch", f"{key} 写入后回读为 {got!r}")
                    if abs(float(got) - float(value)) > max(1e-9, abs(float(value)) * 1e-9):
                        raise ToolError("write_mismatch", f"{key} 写入 {value}，回读 {got}")
                else:
                    if str(got) != str(value):
                        raise ToolError("write_mismatch", f"{key} 写入 {value!r}，回读 {got!r}")
                written[key] = got if not isinstance(got, str) else str(got)
            return {"index": index, "written": written}

    def set_surface_type(self, index: int, surface_type: str) -> dict:
        """改面型。ChangeType 接受 ISurfaceTypeSettings（不是枚举）：
        先 GetSurfaceTypeSettings(enum) 再 ChangeType(settings)（实测）。
        改面型会重置该面的系数/变量，调用方须显式重建。
        """
        with self._lock:
            lde = self._require_system().LDE
            if not 0 <= index < lde.NumberOfSurfaces:
                raise ToolError("tool_param", f"面序号越界：{index}")
            surf = lde.GetSurfaceAt(index)
            before = str(getattr(surf, "TypeName", ""))
            try:
                enum = self.resolve_enum("SurfaceType", surface_type)
                settings = surf.GetSurfaceTypeSettings(enum)
                surf.ChangeType(settings)
                self.system.UpdateStatus()
            except ToolError:
                raise
            except Exception as exc:  # noqa: BLE001
                raise ToolError("engine_error", f"改面型失败：{exc}") from exc
            after = str(getattr(surf, "TypeName", ""))
            if after == before:
                raise ToolError("write_mismatch",
                                f"改面型后类型仍是 {after}（目标 {surface_type}）")
            return {"index": index, "before": before, "after": after}

    def set_solve(self, index: int, field: str, kind: str = "variable") -> dict:
        with self._lock:
            lde = self._require_system().LDE
            if not 0 <= index < lde.NumberOfSurfaces:
                raise ToolError("tool_param", f"面序号越界：{index}")
            surf = lde.GetSurfaceAt(index)
            cell_name = {"radius": "RadiusCell", "thickness": "ThicknessCell",
                         "conic": "ConicCell"}.get(field)
            if cell_name:
                cell = getattr(surf, cell_name)
            elif field in PARM_COLUMNS:
                try:
                    cell = surf.GetCellAt(PARM_COLUMNS[field])
                except Exception as exc:  # noqa: BLE001
                    raise ToolError(
                        "tool_param",
                        f"面 {index} 没有 {field}（该面型不是非球面）：{exc}") from exc
            else:
                raise ToolError("tool_param", f"字段不可设为变量：{field}",
                                supported=["radius", "thickness", "conic"]
                                          + list(PARM_COLUMNS))
            kind = str(kind).lower()
            if field == "conic" and kind in ("variable", "var", "v"):
                # 平面（R=inf）的圆锥系数对光路没有任何作用，优化器会把它推到
                # 1e72 量级并让追迹静默失败（实测）。这是硬拒绝，不是警告。
                if _finite(getattr(surf, "Radius", None)) is None:
                    raise ToolError(
                        "tool_param",
                        f"面 {index} 是平面（R=inf），不能把 conic 设为变量",
                        hint="平面上的圆锥系数不改变光路，只会被优化器推到天文数字。"
                             "先把该面改成球面（非零半径），再设 conic 变量。")
            try:
                if kind in ("variable", "var", "v"):
                    cell.MakeSolveVariable()
                elif kind in ("fixed", "fix", "f"):
                    cell.MakeSolveFixed()
                else:
                    raise ToolError("tool_param", f"kind 必须是 variable/fixed：{kind}")
                solve = str(cell.GetSolveData().Type)
            except ToolError:
                raise
            except Exception as exc:  # noqa: BLE001
                raise ToolError("engine_error", f"设置 solve 失败：{exc}") from exc
            return {"index": index, "field": field, "solve": solve}

    def set_aperture(self, aperture_type: str, value: float) -> dict:
        with self._lock:
            sd = self._require_system().SystemData
            enum = self.resolve_enum("ApertureType", aperture_type)
            try:
                sd.Aperture.ApertureType = enum
                sd.Aperture.ApertureValue = float(value)
                return {"type": str(sd.Aperture.ApertureType),
                        "value": _finite(sd.Aperture.ApertureValue)}
            except Exception as exc:  # noqa: BLE001
                raise ToolError("engine_error", f"设置孔径失败：{exc}") from exc

    def set_fields(self, values: Iterable[float], field_type: str = "angle",
                   weights: Iterable[float] | None = None) -> dict:
        with self._lock:
            sd = self._require_system().SystemData
            values = [float(v) for v in values]
            if not values:
                raise ToolError("tool_param", "fields 不能为空")
            weights = [float(w) for w in weights] if weights is not None else [1.0] * len(values)
            if len(weights) != len(values):
                raise ToolError("tool_param", "weights 与 fields 长度不一致")
            enum = self.resolve_enum("FieldType", field_type)
            try:
                sd.Fields.SetFieldType(enum)
                sd.Fields.DeleteAllFields()  # 至少保留 1 个
                first = sd.Fields.GetField(1)
                first.X = 0.0
                first.Y = values[0]
                first.Weight = weights[0]
                for value, weight in zip(values[1:], weights[1:]):
                    sd.Fields.AddField(0.0, value, weight)
                self.system.UpdateStatus()
            except Exception as exc:  # noqa: BLE001
                raise ToolError("engine_error", f"设置视场失败：{exc}") from exc
            return self._fields_snapshot()

    def set_wavelengths(self, values: Iterable[float], weights: Iterable[float] | None = None) -> dict:
        with self._lock:
            sd = self._require_system().SystemData
            values = [float(v) for v in values]
            if not values:
                raise ToolError("tool_param", "wavelengths 不能为空")
            weights = [float(w) for w in weights] if weights is not None else [1.0] * len(values)
            if len(weights) != len(values):
                raise ToolError("tool_param", "weights 与 wavelengths 长度不一致")
            try:
                while sd.Wavelengths.NumberOfWavelengths > 1:
                    sd.Wavelengths.RemoveWavelength(sd.Wavelengths.NumberOfWavelengths)
                first = sd.Wavelengths.GetWavelength(1)
                first.Wavelength = values[0]
                first.Weight = weights[0]
                for value, weight in zip(values[1:], weights[1:]):
                    sd.Wavelengths.AddWavelength(value, weight)
                self.system.UpdateStatus()
            except Exception as exc:  # noqa: BLE001
                raise ToolError("engine_error", f"设置波长失败：{exc}") from exc
            return self._wavelengths_snapshot()

    def _fields_snapshot(self) -> dict:
        sd = self._require_system().SystemData
        return {
            "field_type": str(sd.Fields.GetFieldType()),
            "fields": [{"index": i - 1,
                        "x": _finite(sd.Fields.GetField(i).X),
                        "y": _finite(sd.Fields.GetField(i).Y),
                        "weight": _finite(sd.Fields.GetField(i).Weight)}
                       for i in range(1, sd.Fields.NumberOfFields + 1)],
        }

    def _wavelengths_snapshot(self) -> dict:
        sd = self._require_system().SystemData
        return {
            "wavelengths": [{"index": i - 1,
                             "wavelength_um": _finite(sd.Wavelengths.GetWavelength(i).Wavelength),
                             "weight": _finite(sd.Wavelengths.GetWavelength(i).Weight)}
                            for i in range(1, sd.Wavelengths.NumberOfWavelengths + 1)],
        }

    def set_stop(self, index: int) -> dict:
        with self._lock:
            lde = self._require_system().LDE
            if not 0 <= index < lde.NumberOfSurfaces:
                raise ToolError("tool_param", f"面序号越界：{index}")
            try:
                # 关键：LDE.StopSurface 是只读属性；必须通过 IsStop 设置
                lde.GetSurfaceAt(index).IsStop = True
                if int(lde.StopSurface) != index:
                    raise ToolError("write_mismatch",
                                    f"设置光阑后 StopSurface={lde.StopSurface}，期望 {index}")
            except ToolError:
                raise
            except Exception as exc:  # noqa: BLE001
                raise ToolError("engine_error", f"设置光阑失败：{exc}") from exc
            return {"stop_surface": int(lde.StopSurface)}

    def insert_surface(self, index: int) -> dict:
        with self._lock:
            lde = self._require_system().LDE
            if not 1 <= index < lde.NumberOfSurfaces:
                raise ToolError("tool_param", f"插入位置必须在 1..{lde.NumberOfSurfaces - 1}")
            try:
                ok = lde.InsertNewSurfaceAt(index)
            except Exception as exc:  # noqa: BLE001
                raise ToolError("engine_error", f"插入面失败：{exc}") from exc
            if not ok:
                raise ToolError("engine_error", "InsertNewSurfaceAt 返回 False")
            self.system.UpdateStatus()
            return {"inserted_at": index, "number_of_surfaces": lde.NumberOfSurfaces}

    def remove_surface(self, index: int) -> dict:
        with self._lock:
            lde = self._require_system().LDE
            if not 1 <= index < lde.NumberOfSurfaces - 1:
                raise ToolError("tool_param", "不能删除物面/像面/唯一剩余面")
            try:
                ok = lde.RemoveSurfaceAt(index)
            except Exception as exc:  # noqa: BLE001
                raise ToolError("engine_error", f"删除面失败：{exc}") from exc
            if not ok:
                raise ToolError("engine_error", "RemoveSurfaceAt 返回 False")
            self.system.UpdateStatus()
            return {"removed": index, "number_of_surfaces": lde.NumberOfSurfaces}

    # ------------------------------------------------------------------
    # 截断法（isolate_group / splice_back）
    # ------------------------------------------------------------------
    def isolate_group(self, start: int, stop: int) -> dict:
        """把 [start, stop] 面截成独立系统，供 EFLY 类约束从 nan 变可表达。

        做法（实测）：新建顺序系统 → 拷该面区间 → 移植孔径/视场/波长/材料目录，
        否则追迹会死（F#=10000、spot 空）。原系统保留在 app 里，splice_back 会回来。
        """
        with self._lock:
            src = self._require_system()
            lde = src.LDE
            n = int(lde.NumberOfSurfaces)
            if not (1 <= start <= stop <= n - 2):
                raise ToolError("tool_param",
                                f"面区间 [{start},{stop}] 必须在 1..{n - 2}")
            if self._isolate is not None:
                raise ToolError("tool_param",
                                "已有一个截断子组；先 splice_back 再截断新的")
            count = stop - start + 1
            import ZOSAPI  # noqa: F401
            try:
                new = self._app.CreateNewSystem(self._Z.SystemType.Sequential)
                if new is None:
                    raise ToolError("engine_error", "CreateNewSystem 返回 None")
                dst = new.LDE
                while dst.NumberOfSurfaces > 2:
                    dst.RemoveSurfaceAt(1)
                dst.CopySurfacesFrom(lde, start, count, 1)
                new.UpdateStatus()
                self._copy_system_data(src, new)
                self._system = new
                self._isolate = {"parent": src, "start": start, "stop": stop,
                                 "path": self._path, "map": self._surface_map(start, stop)}
                return {"start": start, "stop": stop,
                        "surfaces_in_group": count,
                        "first_order": self._first_order_dict(new),
                        "note": "已切到子组；优化/测量都作用于子组，splice_back 回到原系统。"}
            except ToolError:
                self._system = src
                raise
            except Exception as exc:  # noqa: BLE001
                self._system = src
                raise ToolError("engine_error", f"截断失败：{exc}") from exc

    def splice_back(self) -> dict:
        """把子组的光学面写回原系统的原区间，切回原系统。"""
        with self._lock:
            info = self._isolate
            if info is None:
                raise ToolError("tool_param", "没有截断子组；先 isolate_group")
            parent = info["parent"]
            child = self._require_system()
            try:
                p_lde = parent.LDE
                c_lde = child.LDE
                start, stop = info["start"], info["stop"]
                count = stop - start + 1
                child_count = int(c_lde.NumberOfSurfaces) - 2
                if count != child_count:
                    raise ToolError("tool_param",
                                    "子组面数已变（插/删面），无法按原区间接回；"
                                    "请重做 isolate_group")
                # CopySurfacesFrom 是"插入"而非"覆盖"：先删原区间，再拷回，
                # 否则面数翻倍、后续面整体错位（实测 EFL 50→67）。
                p_lde.RemoveSurfacesAt(start, count)
                p_lde.CopySurfacesFrom(c_lde, 1, count, start)
                parent.UpdateStatus()
            except ToolError:
                raise
            except Exception as exc:  # noqa: BLE001
                raise ToolError("engine_error", f"接回失败：{exc}") from exc
            self._system = parent
            self._isolate = None
            return {"restored": True, "start": start, "stop": stop,
                    "first_order": self._first_order_dict(parent)}

    @staticmethod
    def _surface_map(start: int, stop: int) -> dict:
        return {i - start + 1: i for i in range(start, stop + 1)}

    def _copy_system_data(self, src, dst) -> None:
        """移植孔径/视场/波长/材料目录。缺任何一项子组追迹都会死。"""
        ssd, dsd = src.SystemData, dst.SystemData
        for name in ("SCHOTT", "MISC", "CDGM"):
            try:
                dsd.MaterialCatalogs.AddCatalog(name)
            except Exception:
                pass
        try:
            dsd.Aperture.ApertureType = ssd.Aperture.ApertureType
            dsd.Aperture.ApertureValue = ssd.Aperture.ApertureValue
        except Exception:
            pass
        try:
            while dsd.Wavelengths.NumberOfWavelengths > 1:
                dsd.Wavelengths.RemoveWavelength(dsd.Wavelengths.NumberOfWavelengths)
            first = ssd.Wavelengths.GetWavelength(1)
            dsd.Wavelengths.GetWavelength(1).Wavelength = first.Wavelength
            dsd.Wavelengths.GetWavelength(1).Weight = first.Weight
            for i in range(2, ssd.Wavelengths.NumberOfWavelengths + 1):
                wave = ssd.Wavelengths.GetWavelength(i)
                dsd.Wavelengths.AddWavelength(wave.Wavelength, wave.Weight)
        except Exception:
            pass
        try:
            dsd.Fields.SetFieldType(ssd.Fields.GetFieldType())
            dsd.Fields.DeleteAllFields()
            first = ssd.Fields.GetField(1)
            dsd.Fields.GetField(1).Y = first.Y
            dsd.Fields.GetField(1).Weight = first.Weight
            for i in range(2, ssd.Fields.NumberOfFields + 1):
                field = ssd.Fields.GetField(i)
                dsd.Fields.AddField(0.0, field.Y, field.Weight)
        except Exception:
            pass
        dst.UpdateStatus()

    def _first_order_dict(self, system) -> dict:
        values = list(system.LDE.GetFirstOrderData())
        labels = ["effective_focal_length_mm", "f_number", "back_focal_length_mm"]
        return {label: _finite(values[i]) for i, label in enumerate(labels)
                if i < len(values)}

    # ------------------------------------------------------------------
    # 变量
    # ------------------------------------------------------------------
    def variable_count(self) -> int:
        with self._lock:
            lde = self._require_system().LDE
            count = 0
            for index in range(lde.NumberOfSurfaces):
                surf = lde.GetSurfaceAt(index)
                for cell_name in ("RadiusCell", "ThicknessCell", "ConicCell"):
                    try:
                        if "Variable" in str(getattr(surf, cell_name).GetSolveData().Type):
                            count += 1
                    except Exception:
                        pass
                for column in PARM_COLUMNS.values():
                    try:
                        if "Variable" in str(surf.GetCellAt(column).GetSolveData().Type):
                            count += 1
                    except Exception:
                        pass
            return count

    def read_parms(self, index: int) -> dict:
        """读一个面的非球面系数 PARM1..8。非球面面型才有值，其余面返回空 dict。"""
        with self._lock:
            lde = self._require_system().LDE
            if not 0 <= index < lde.NumberOfSurfaces:
                raise ToolError("tool_param", f"面序号越界：{index}")
            surf = lde.GetSurfaceAt(index)
            parms = {}
            for name, column in PARM_COLUMNS.items():
                try:
                    value = _finite(surf.GetCellAt(column).DoubleValue)
                except Exception:
                    continue
                if value is not None:
                    parms[name] = value
            return {"index": index, "parms": parms}

    # ------------------------------------------------------------------
    # 评价函数
    # ------------------------------------------------------------------
    def clear_merit(self) -> dict:
        with self._lock:
            try:
                self._require_system().MFE.DeleteAllRows()
                return {"operands": self._require_system().MFE.NumberOfOperands}
            except Exception as exc:  # noqa: BLE001
                raise ToolError("engine_error", f"清空评价函数失败：{exc}") from exc

    def merit_value(self) -> float:
        with self._lock:
            try:
                return float(self._require_system().MFE.CalculateMeritFunction())
            except Exception as exc:  # noqa: BLE001
                raise ToolError("engine_error", f"计算 merit 失败：{exc}") from exc

    def group_first_order(self, start: int, stop: int) -> float | None:
        """读 [start, stop] 面组的 EFL（EFLX/EFLY 同值），不污染现有 merit。

        临时加一个 EFLY 操作数、算一次、读 value、再删掉。用于验收 EFLY 类子组焦距目标
        （acceptance 需要 group_first_order，否则永远 unknown）。
        """
        with self._lock:
            mfe = self._require_system().MFE
            before = int(mfe.NumberOfOperands)
            try:
                op = mfe.AddOperand()
                op.ChangeType(self.resolve_enum("MeritOperandType", "EFLY"))
                op.Target = 0.0
                op.Weight = 1.0
                columns = self._enum_type("MeritColumn")
                for param, value in ((1, start), (2, stop)):
                    cell = op.GetOperandCell(getattr(columns, f"Param{param}"))
                    # 面号单元格是整数型，DoubleValue 会报 "Expected Double, got Integer"
                    try:
                        cell.IntegerValue = int(value)
                    except Exception:
                        cell.DoubleValue = float(value)
                mfe.CalculateMeritFunction()
                return _finite(op.Value)
            except ToolError:
                raise
            except Exception as exc:  # noqa: BLE001
                raise ToolError("engine_error", f"读子组 EFL 失败：{exc}") from exc
            finally:
                # 无论成败都删掉临时行，避免污染评价函数。
                for index in (int(mfe.NumberOfOperands), int(mfe.NumberOfOperands) - 1):
                    if int(mfe.NumberOfOperands) == before:
                        break
                    try:
                        mfe.RemoveOperandAt(index)
                    except Exception:
                        continue

    def add_operand(self, operand: str, *, target: float = 0.0, weight: float = 1.0,
                    cells: dict | None = None) -> dict:
        with self._lock:
            mfe = self._require_system().MFE
            try:
                op = mfe.AddOperand()
                op.ChangeType(self.resolve_enum("MeritOperandType", operand))
                op.Target = float(target)
                op.Weight = float(weight)
            except ToolError:
                raise
            except Exception as exc:  # noqa: BLE001
                raise ToolError("api_mismatch", f"添加操作数 {operand} 失败：{exc}") from exc

            headers = self._operand_headers(op)
            written = {}
            for key, value in (cells or {}).items():
                column = self._resolve_cell_column(key, headers)
                if column is None:
                    raise ToolError("tool_param", f"{operand} 没有单元格 {key!r}",
                                    headers=headers)
                self._write_cell(op, column, value)
                written[key] = value
            return {
                "operand": str(op.TypeName),
                "target": _finite(op.Target),
                "weight": _finite(op.Weight),
                "value": _finite(op.Value),
                "cells": written,
                "headers": headers,
                "index": mfe.NumberOfOperands - 1,
            }

    def _operand_headers(self, op) -> dict:
        headers = {}
        for n in range(1, 9):
            try:
                cell = op.GetOperandCell(getattr(self._enum_type("MeritColumn"), f"Param{n}"))
                headers[f"Param{n}"] = str(cell.Header or "").strip()
            except Exception:
                headers[f"Param{n}"] = ""
        return headers

    def _resolve_cell_column(self, key: str, headers: dict):
        column_type = self._enum_type("MeritColumn")
        if isinstance(key, int):
            return getattr(column_type, f"Param{key}") if 1 <= key <= 8 else None
        text = str(key).strip()
        if text.lower().startswith("param"):
            name = text.capitalize()
            if name in headers:
                return getattr(column_type, name)
        lowered = text.lower()
        for name, header in headers.items():
            if header and (header == text or header.lower() == lowered):
                return getattr(column_type, name)
        aliases = {
            "wave": "波", "field": "视场", "surf": "面", "surface": "面",
            "hx": "Hx", "hy": "Hy", "px": "Px", "py": "Py",
            "frequency": "频率", "sampling": "采样", "ring": "环",
        }
        target = aliases.get(lowered, text)
        for name, header in headers.items():
            if header == target:
                return getattr(column_type, name)
        return None

    def _write_cell(self, op, column, value) -> None:
        cell = op.GetOperandCell(column)
        data_type = str(cell.DataType)
        try:
            if "Integer" in data_type:
                cell.IntegerValue = int(value)
            else:
                cell.DoubleValue = float(value)
        except Exception as exc:  # noqa: BLE001
            raise ToolError("write_mismatch", f"写单元格失败（{data_type}）：{exc}") from exc

    def remove_operand(self, index: int) -> dict:
        """按 list_operands 报告的 index 删除操作数（同一套序号，可直接往返）。"""
        with self._lock:
            mfe = self._require_system().MFE
            total = int(mfe.NumberOfOperands)
            if not 1 <= index <= total:
                raise ToolError("tool_param",
                                f"操作数序号越界：{index}（共 {total} 个，序号从 1 开始）")
            try:
                mfe.RemoveOperandAt(index)
            except Exception as exc:  # noqa: BLE001
                raise ToolError("engine_error", f"删除操作数 {index} 失败：{exc}") from exc
            return {"removed": index, "operands": int(mfe.NumberOfOperands)}

    def add_material_catalogs(self, names: Iterable[str]) -> dict:
        """加载玻璃目录。目录缺失时材料解析会静默失败（spot/MTF 全空、F/#=10000）。"""
        with self._lock:
            catalogs = self._require_system().SystemData.MaterialCatalogs
            added: list[str] = []
            failed: dict[str, str] = {}
            for name in names:
                key = str(name).strip()
                if not key:
                    continue
                try:
                    catalogs.AddCatalog(key)
                    added.append(key)
                except Exception as exc:  # noqa: BLE001
                    failed[key] = str(exc)[:200]
            if not added:
                raise ToolError("engine_error", "玻璃目录全部加载失败", failed=failed)
            return {"added": added, "failed": failed}

    def material_catalogs(self) -> dict:
        """读已加载/可加载的玻璃目录。"""
        with self._lock:
            catalogs = self._require_system().SystemData.MaterialCatalogs
            in_use, available = [], []
            try:
                in_use = [str(x) for x in catalogs.GetCatalogsInUse()]
            except Exception:
                pass
            try:
                available = [str(x) for x in catalogs.GetAvailableCatalogs()]
            except Exception:
                pass
            return {"in_use": in_use, "available": available}

    def glass_query(self, name: str) -> dict:
        """查一个玻璃牌号在本机目录里的 nd / vd。目录缺失时返回 found=false。"""
        with self._lock:
            system = self._require_system()
            material = None
            try:
                material = system.SystemData.Materials.GetMaterial(str(name))
            except Exception:
                material = None
            if material is None:
                return {"name": name, "found": False,
                        "note": "材料不在已加载目录里；先 add_material_catalogs。"}
            data = {"name": name, "found": True}
            for attr in ("Nd", "Vd", "AbbeNumber", "Index"):
                try:
                    data[attr] = _finite(getattr(material, attr))
                except Exception:
                    continue
            return data

    def list_operands(self, *, with_cells: bool = False) -> dict:
        with self._lock:
            mfe = self._require_system().MFE
            rows = []
            # 注意：Zemax 的 GetOperandAt 是 1-based，range(N) 会漏掉最后一个并读到无效的 0。
            for index in range(1, mfe.NumberOfOperands + 1):
                try:
                    op = mfe.GetOperandAt(index)
                    name = str(op.TypeName)
                    if name in ("类型", "BLNK") or not bool(getattr(op, "IsActive", True)):
                        continue
                    row = {"index": index, "type": name,
                           "target": _finite(op.Target), "weight": _finite(op.Weight),
                           "value": _finite(op.Value),
                           "contribution": _finite(op.Contribution)}
                    if with_cells:
                        row["cells"] = {
                            f"Param{n}": (str(op.GetOperandCell(
                                getattr(self._enum_type("MeritColumn"), f"Param{n}")).Value)
                                if n <= 8 else "")
                            for n in range(1, 9)
                        }
                    rows.append(row)
                except Exception:
                    continue
            return {"count": len(rows), "operands": rows}

    def _operand_type_at(self, mfe, index: int) -> str:
        try:
            return str(mfe.GetOperandAt(index).TypeName)
        except Exception:  # noqa: BLE001
            return ""

    def operand_schema(self, operand: str) -> dict:
        """创建临时操作数，读出单元格表头，然后删除。"""
        with self._lock:
            mfe = self._require_system().MFE
            before = int(mfe.NumberOfOperands)
            probe = self._operand_type_at(mfe, before)
            try:
                op = mfe.AddOperand()
                op.ChangeType(self.resolve_enum("MeritOperandType", operand))
                headers = self._operand_headers(op)
            except ToolError:
                raise
            except Exception as exc:  # noqa: BLE001
                raise ToolError("api_mismatch", f"读取 {operand} 单元格失败：{exc}") from exc
            # 临时行在末尾，而 RemoveOperandAt 的基准可能是 0- 或 1-based：
            # 两种都试，以总数回到 before 且末尾行类型未变为准，否则宁可报错也不能悄悄删错行。
            for index in (int(mfe.NumberOfOperands), int(mfe.NumberOfOperands) - 1):
                if int(mfe.NumberOfOperands) == before:
                    break
                try:
                    mfe.RemoveOperandAt(index)
                except Exception:  # noqa: BLE001
                    continue
            if int(mfe.NumberOfOperands) != before or self._operand_type_at(mfe, before) != probe:
                raise ToolError("engine_error",
                                "临时操作数未能干净删除，评价函数可能已被破坏；请 clear_merit 重建")
            return {"operand": operand, "cells": headers}

    # ------------------------------------------------------------------
    # 优化
    # ------------------------------------------------------------------
    def optimize(self, *, algorithm: str = "DampedLeastSquares",
                 cycles: str = "Fixed_10_Cycles", timeout_s: int = 120) -> dict:
        with self._lock:
            system = self._require_system()
            before = self.merit_value()
            # 必须在 finally 里 Close：一旦超时没关，后续 OpenLocalOptimization 会返回 None，
            # 之后所有优化调用永久失败（实测踩过）。
            tool = None
            try:
                tool = system.Tools.OpenLocalOptimization()
                if tool is None:
                    raise ToolError(
                        "optimization",
                        "优化器打不开（上一次优化没有正常关闭）。请重新 open() 一次。",
                    )
                tool.Algorithm = self.resolve_enum("OptimizationAlgorithm", algorithm)
                tool.Cycles = self.resolve_enum("OptimizationCycles", cycles)
                status = tool.RunAndWaitWithTimeout(int(timeout_s))
                succeeded = bool(tool.Succeeded)
            except ToolError:
                raise
            except Exception as exc:  # noqa: BLE001
                raise ToolError("optimization", f"局部优化失败：{exc}") from exc
            finally:
                if tool is not None:
                    # 超时后后台优化仍在跑，必须先 Cancel + 等它真正停下来再 Close，
                    # 否则 OpenLocalOptimization 之后会永久返回 None（实测踩过）。
                    try:
                        if bool(tool.IsRunning):
                            tool.Cancel()
                            tool.WaitForCompletion()
                    except Exception:
                        pass
                    try:
                        tool.Close()
                    except Exception:
                        pass
            after = self.merit_value()
            return {
                "verdict": _verdict(before, after),
                "merit_before": before,
                "merit_after": after,
                "status": str(status),
                "succeeded": succeeded,
                "algorithm": algorithm,
                "cycles": cycles,
                "value_basis": "MODEL",
            }

    def hammer(self, *, timeout_s: int = 300) -> dict:
        with self._lock:
            system = self._require_system()
            before = self.merit_value()
            tool = None
            try:
                tool = system.Tools.OpenHammerOptimization()
                if tool is None:
                    raise ToolError("optimization", "Hammer 优化器打不开（上一次没有正常关闭）")
                status = tool.RunAndWaitWithTimeout(int(timeout_s))
                succeeded = bool(tool.Succeeded)
            except ToolError:
                raise
            except Exception as exc:  # noqa: BLE001
                raise ToolError("optimization", f"Hammer 优化失败：{exc}") from exc
            finally:
                if tool is not None:
                    # 与 optimize() 同一套关闭顺序：超时后后台仍在跑，只 Close 会让
                    # OpenHammerOptimization / OpenLocalOptimization 之后永久返回 None。
                    try:
                        if bool(tool.IsRunning):
                            tool.Cancel()
                            tool.WaitForCompletion()
                    except Exception:
                        pass
                    try:
                        tool.Close()
                    except Exception:
                        pass
            after = self.merit_value()
            return {"verdict": _verdict(before, after), "merit_before": before,
                    "merit_after": after, "status": str(status), "succeeded": succeeded}

    def quick_focus(self) -> dict:
        with self._lock:
            system = self._require_system()
            before = self.first_order()
            try:
                tool = system.Tools.OpenQuickFocus()
                ok = tool.RunAndWaitForCompletion()
                succeeded = bool(tool.Succeeded)
                try:
                    tool.Close()
                except Exception:
                    pass
            except Exception as exc:  # noqa: BLE001
                raise ToolError("optimization", f"QuickFocus 失败：{exc}") from exc
            return {"ok": bool(ok) and succeeded, "before": before, "after": self.first_order()}

    # ------------------------------------------------------------------
    # 分析
    # ------------------------------------------------------------------
    def _analysis(self, kind: str):
        idm = self.resolve_enum("AnalysisIDM", kind)
        try:
            analysis = self.system.Analyses.New_Analysis(idm)
            analysis.WaitForCompletion()
            results = analysis.GetResults()
            return analysis, results
        except Exception as exc:  # noqa: BLE001
            raise ToolError("analysis", f"分析 {kind} 失败：{exc}") from exc

    def spot(self) -> dict:
        with self._lock:
            analysis, results = self._analysis("StandardSpot")
            try:
                spot = results.SpotData
                fields = int(spot.NumberOfFields)
                waves = int(spot.NumberOfWavelengths)
                rows = []
                max_rms = 0.0
                composite = waves > 1
                for field in range(1, fields + 1):
                    per_wave = []
                    if composite:
                        # 实测：多波长时 GetRMSSpotSizeFor(field, w) 对每个 w 返回同一个
                        # 复合值，无法拆分到单波长；只报一个 composite，避免伪造逐波长数据。
                        rms = _finite(spot.GetRMSSpotSizeFor(field, 1))
                        geo = _finite(spot.GetGeoSpotSizeFor(field, 1))
                        per_wave.append({"wave_index": None, "rms_um": rms,
                                         "geo_um": geo, "composite": True})
                        if rms is not None:
                            max_rms = max(max_rms, rms)
                    else:
                        for wave in range(1, waves + 1):
                            rms = _finite(spot.GetRMSSpotSizeFor(field, wave))
                            geo = _finite(spot.GetGeoSpotSizeFor(field, wave))
                            per_wave.append({"wave_index": wave - 1, "rms_um": rms,
                                             "geo_um": geo})
                            if rms is not None:
                                max_rms = max(max_rms, rms)
                    rows.append({"field_index": field - 1, "per_wave": per_wave,
                                 "rms_um": per_wave[0]["rms_um"] if per_wave else None})
                return {"per_field": rows, "max_rms_um": max_rms,
                        "max_radius_um": _finite(spot.MaxRadius), "unit": "um",
                        "composite_wavelengths": composite,
                        "note": ("多波长：RMS/几何斑为全波长复合值；该版本 API 无法按波长拆分。"
                                 if composite else "单波长。"),
                        "value_basis": "MODEL"}
            finally:
                try:
                    analysis.Close()
                except Exception:
                    pass

    def mtf(self, frequency: float = 50.0) -> dict:
        with self._lock:
            analysis, results = self._analysis("FftMtf")
            try:
                rows = []
                minimum = None
                for series_index in range(results.NumberOfDataSeries):
                    series = results.GetDataSeries(series_index)
                    x_values = list(series.XData.Data)
                    matrix = series.YData
                    count = min(len(x_values), int(matrix.Rows))
                    values = []
                    for column in range(int(matrix.Cols)):
                        values.append(_interp(x_values, matrix, count, column, float(frequency)))
                    t = values[0] if values else None
                    s = values[1] if len(values) > 1 else None
                    candidates = [v for v in (t, s) if v is not None]
                    if candidates:
                        minimum = min(candidates) if minimum is None else min(minimum, min(candidates))
                    rows.append({"field_index": series_index,
                                 "description": str(series.Description),
                                 "tangential": t, "sagittal": s})
                return {"frequency_lp_per_mm": float(frequency),
                        "per_field": rows, "min_mtf": minimum, "value_basis": "MODEL"}
            finally:
                try:
                    analysis.Close()
                except Exception:
                    pass

    def mtf_curve(self, *, sampling: int | None = None,
                  max_frequency: float | None = None) -> dict:
        """一次分析读出整条 MTF 曲线（而不是对每个频率各开一次分析）。

        为什么需要它：像差较大时默认采样（通常 32x32）会让 FFT MTF 出现数值
        振荡——曲线随频率上升。那不是设计变好，是采样不足的混叠。把采样调高
        （64x64 / 128x128）再读，曲线才会单调。

        ``sampling`` 传整数档位（32 / 64 / 128 / 256），失败会退回默认设置。
        """
        with self._lock:
            idm = self.resolve_enum("AnalysisIDM", "FftMtf")
            analysis = self.system.Analyses.New_Analysis(idm)
            applied = {"sampling": None, "max_frequency": None}
            try:
                try:
                    settings = analysis.GetSettings()
                    if sampling is not None:
                        for name in ("Sampling",):
                            try:
                                setattr(settings, name, int(sampling))
                                applied["sampling"] = int(sampling)
                                break
                            except Exception:
                                continue
                    if max_frequency is not None:
                        for name in ("MaximumFrequency", "MaxFrequency"):
                            try:
                                setattr(settings, name, float(max_frequency))
                                applied["max_frequency"] = float(max_frequency)
                                break
                            except Exception:
                                continue
                    try:
                        analysis.ApplySettings(settings, 0)
                    except Exception:
                        pass
                except Exception:
                    pass
                analysis.WaitForCompletion()
                results = analysis.GetResults()
                curves = []
                for series_index in range(results.NumberOfDataSeries):
                    series = results.GetDataSeries(series_index)
                    x_values = [_finite(v) for v in series.XData.Data]
                    matrix = series.YData
                    columns = int(matrix.Cols)
                    rows_available = min(len(x_values), int(matrix.Rows))
                    tracks = []
                    for column in range(columns):
                        values = [_finite(matrix.GetValueAt(row, column))
                                  for row in range(rows_available)]
                        tracks.append(values)
                    curves.append({"field_index": series_index,
                                   "description": str(series.Description),
                                   "frequencies": x_values,
                                   "tangential": tracks[0] if tracks else [],
                                   "sagittal": tracks[1] if len(tracks) > 1 else []})
                return {"per_field": curves, "applied": applied,
                        "value_basis": "MODEL"}
            finally:
                try:
                    analysis.Close()
                except Exception:
                    pass

    def wavefront(self) -> dict:
        with self._lock:
            analysis, results = self._analysis("WavefrontMap")
            try:
                if results.NumberOfDataGrids < 1:
                    raise ToolError("analysis", "WavefrontMap 没有 DataGrid")
                grid = results.GetDataGrid(0)
                values = []
                for i in range(int(grid.Nx)):
                    for j in range(int(grid.Ny)):
                        value = _finite(grid.Values[i, j])
                        if value is not None and abs(value) < 1e6:
                            values.append(value)
                if not values:
                    raise ToolError("analysis", "WavefrontMap 网格为空")
                mean = sum(values) / len(values)
                rms = math.sqrt(sum((v - mean) ** 2 for v in values) / len(values))
                pv = max(values) - min(values)
                unit = str(getattr(grid, "ValueLabel", "") or "waves")
                strehl = math.exp(-(2 * math.pi * rms) ** 2) if "wave" in unit.lower() else None
                return {"rms": rms, "pv": pv, "unit": unit,
                        "strehl_estimate": strehl, "value_basis": "ESTIMATE",
                        "note": "RMS/PV 由波前网格直接统计；Strehl 为 Marechal 近似。"}
            finally:
                try:
                    analysis.Close()
                except Exception:
                    pass

def _verdict(before: float, after: float) -> str:
    if after != after or after > before * (1 + 1e-9):
        return "diverged"
    if after < before * (1 - 1e-9):
        return "improved"
    return "stable"


def _interp(x_values: list, matrix, count: int, column: int, x: float):
    """在 (x, matrix[:, column]) 上线性插值。"""
    if count <= 0:
        return None
    if count == 1:
        return _finite(matrix.GetValueAt(0, column))
    for index in range(count - 1):
        x0 = _finite(x_values[index])
        x1 = _finite(x_values[index + 1])
        if x0 is None or x1 is None:
            continue
        if x0 <= x <= x1:
            y0 = _finite(matrix.GetValueAt(index, column))
            y1 = _finite(matrix.GetValueAt(index + 1, column))
            if y0 is None or y1 is None:
                return None
            t = 0.0 if x1 == x0 else (x - x0) / (x1 - x0)
            return y0 * (1 - t) + y1 * t
    return _finite(matrix.GetValueAt(count - 1, column))


# 注册（模块导入时执行）
def _factory():
    return ZosBackend()


from .base import REGISTRY  # noqa: E402

REGISTRY.register("zos", _factory, default=True)
