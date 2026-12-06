"""内存快照/回滚的离线测试。

回滚是 probe 档的命脉（每轮优化后都要把设计恢复原状），所以必须能被验证——
而它只需要后端暴露 describe / set_surface / set_solve，不必连 Zemax。
"""
from __future__ import annotations

from zemax_mcp.domain.state import capture_state, freeze_solves, restore_state


class RecordingBackend:
    def __init__(self, surfaces):
        self._surfaces = {int(s["index"]): dict(s) for s in surfaces}
        self.writes: list[tuple[int, dict]] = []
        self.solves: list[tuple[int, str, str]] = []

    def describe(self):
        return {"surfaces": [dict(s) for s in self._surfaces.values()]}

    def set_surface(self, index, **fields):
        self._surfaces[int(index)].update(fields)
        self.writes.append((int(index), dict(fields)))
        return {"index": index, "written": dict(fields)}

    def set_solve(self, index, field, kind):
        self.solves.append((int(index), field, kind))
        return {"index": index, "field": field, "solve": kind}


def _system():
    return [
        {"index": 33, "radius": -33.6, "thickness": -35.0, "conic": -1.4},
        {"index": 34, "radius": None, "thickness": -4.0, "conic": 0.0},
    ]


def test_capture_reads_three_geometry_fields():
    state = capture_state(RecordingBackend(_system()), [33, 34])
    assert state[33] == {"radius": -33.6, "thickness": -35.0, "conic": -1.4}
    assert state[34]["radius"] is None


def test_capture_skips_unknown_surfaces():
    assert capture_state(RecordingBackend(_system()), [99]) == {}


def test_restore_writes_back_exact_values():
    backend = RecordingBackend(_system())
    state = capture_state(backend, [33])
    backend.set_surface(33, radius=12.0, conic=1e72)
    assert restore_state(backend, state) == []
    assert backend._surfaces[33]["radius"] == -33.6
    assert backend._surfaces[33]["conic"] == -1.4


def test_restore_drops_none_values_instead_of_writing_nan():
    """平面（R=inf）读出来是 None，不能把 None 写回后端。"""
    backend = RecordingBackend(_system())
    restore_state(backend, capture_state(backend, [34]))
    written = dict(backend.writes)
    assert "radius" not in written[34]
    assert written[34]["thickness"] == -4.0


def test_restore_reports_failures_instead_of_raising():
    class Broken(RecordingBackend):
        def set_surface(self, index, **fields):
            raise RuntimeError("只读系统")

    failures = restore_state(Broken(_system()), {33: {"radius": -33.6}})
    assert failures and "面33" in failures[0]


def test_freeze_solves_pins_all_three_fields():
    backend = RecordingBackend(_system())
    freeze_solves(backend, [33])
    assert sorted(backend.solves) == [(33, "conic", "fixed"), (33, "radius", "fixed"),
                                      (33, "thickness", "fixed")]


def test_freeze_solves_survives_a_failing_field():
    class HalfBroken(RecordingBackend):
        def set_solve(self, index, field, kind):
            if field == "conic":
                raise RuntimeError("该面没有圆锥")
            return super().set_solve(index, field, kind)

    backend = HalfBroken(_system())
    freeze_solves(backend, [33])
    assert ("radius", "fixed") in [s[1:] for s in backend.solves]
