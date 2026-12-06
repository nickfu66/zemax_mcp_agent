"""设计状态的内存快照与回滚。

为什么不用 checkpoint 文件做回滚
--------------------------------
实测 ``SaveAs`` 写出的 .zmx 再 ``LoadFile`` 回来，求解标志（CURV/GLAS 的第 2 列）
会被固化，导致 F/#=10000、追迹全失败；而且往返一次要十几秒。
probe 档每轮都要回滚，必须走内存赋值。

覆盖范围
--------
radius / thickness / conic + 非球面 PARM1-8。PARM 通过后端 ``read_parms`` 读、
``set_surface(parmN=...)`` 写（LDE 列 12..19）。后端没有 ``read_parms`` 时
（假后端/旧后端）自动跳过 PARM，只覆盖三项几何量。
"""
from __future__ import annotations

PARM_NAMES = tuple(f"parm{n}" for n in range(1, 9))


def _finite(value):
    try:
        number = float(value)
    except Exception:
        return None
    return number if number == number and abs(number) != float("inf") else None


def _read_parms(backend, index: int) -> dict:
    reader = getattr(backend, "read_parms", None)
    if reader is None:
        return {}
    try:
        raw = reader(index).get("parms") or {}
    except Exception:
        return {}
    return {name: _finite(value) for name, value in raw.items()
            if name in PARM_NAMES and _finite(value) is not None}


def capture_state(backend, surfaces: list[int]) -> dict[int, dict]:
    """把指定面的几何参数（含非球面系数）抓进内存。"""
    state: dict[int, dict] = {}
    try:
        described = {int(item.get("index", 0)): item
                     for item in backend.describe().get("surfaces") or []}
    except Exception:
        return state
    for index in surfaces:
        surface = described.get(index)
        if not surface:
            continue
        state[index] = {"radius": _finite(surface.get("radius")),
                        "thickness": _finite(surface.get("thickness")),
                        "conic": _finite(surface.get("conic"))}
        parms = _read_parms(backend, index)
        if parms:
            state[index]["parms"] = parms
    return state


def restore_state(backend, state: dict[int, dict]) -> list[str]:
    """把内存快照写回去。返回写失败的项（正常应为空）。"""
    failures: list[str] = []
    for index, values in state.items():
        fields = {key: float(value) for key, value in values.items()
                  if key != "parms" and value is not None}
        for name, value in (values.get("parms") or {}).items():
            if value is not None:
                fields[name] = float(value)
        if not fields:
            continue
        try:
            backend.set_surface(index, **fields)
        except Exception as exc:  # noqa: BLE001
            failures.append(f"面{index}: {exc}")
    return failures


def freeze_solves(backend, surfaces: list[int],
                  fields=("radius", "thickness", "conic")) -> None:
    """把指定面的求解标志改回 fixed。

    优化过程中半径/厚度/圆锥都是 variable。``SaveAs`` 会把求解标志一起写进文件，
    重新 ``LoadFile`` 时 Zemax 会**重新执行求解**，于是文件里的数值和内存状态
    不一致（实测保存后再打开，点列从 38 um 变成 53 um）。保存前必须先冻结。

    把非球面系数也设成变量时，传入 ``fields=("radius", ..., "parm1", ...)``。
    """
    for index in surfaces:
        for name in fields:
            try:
                backend.set_solve(index, name, "fixed")
            except Exception:
                pass
