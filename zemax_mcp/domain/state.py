"""设计状态的内存快照与回滚。

为什么不用 checkpoint 文件做回滚
--------------------------------
实测 ``SaveAs`` 写出的 .zmx 再 ``LoadFile`` 回来，求解标志（CURV/GLAS 的第 2 列）
会被固化，导致 F/#=10000、追迹全失败；而且往返一次要十几秒。
probe 档每轮都要回滚，必须走内存赋值。

已知限制
--------
当前只覆盖 radius / thickness / conic。非球面 PARM1-8 的快照在 P1 补齐
（`staged_optimize.py` 的 capture/restore 已验证过列号 12..19 的做法）。
"""
from __future__ import annotations


def _finite(value):
    try:
        number = float(value)
    except Exception:
        return None
    return number if number == number and abs(number) != float("inf") else None


def capture_state(backend, surfaces: list[int]) -> dict[int, dict]:
    """把指定面的几何参数抓进内存。"""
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
    return state


def restore_state(backend, state: dict[int, dict]) -> list[str]:
    """把内存快照写回去。返回写失败的项（正常应为空）。"""
    failures: list[str] = []
    for index, values in state.items():
        fields = {key: float(value) for key, value in values.items() if value is not None}
        if not fields:
            continue
        try:
            backend.set_surface(index, **fields)
        except Exception as exc:  # noqa: BLE001
            failures.append(f"面{index}: {exc}")
    return failures


def freeze_solves(backend, surfaces: list[int]) -> None:
    """把指定面的求解标志改回 fixed。

    优化过程中半径/厚度/圆锥都是 variable。``SaveAs`` 会把求解标志一起写进文件，
    重新 ``LoadFile`` 时 Zemax 会**重新执行求解**，于是文件里的数值和内存状态
    不一致（实测保存后再打开，点列从 38 um 变成 53 um）。保存前必须先冻结。
    """
    for index in surfaces:
        for name in ("radius", "thickness", "conic"):
            try:
                backend.set_solve(index, name, "fixed")
            except Exception:
                pass
