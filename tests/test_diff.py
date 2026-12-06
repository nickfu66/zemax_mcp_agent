"""处方 diff：只改了授权面必须能被证明；非球面系数与圆锥改动不能被漏掉。

这是把 skills/recipes/diff_prescription.py 的真 bug（CONI 不可见、重复键只留最后一条）
锁死的回归测试。
"""
from __future__ import annotations

from zemax_mcp.domain import diff as diff_domain


def _write(tmp_path, name, surfaces, header="VERS 1\n"):
    lines = [header.rstrip("\n")]
    for index, fields in surfaces.items():
        lines.append(f"SURF {index}")
        for key, value in fields.items():
            lines.append(f"  {key} {value}")
    path = tmp_path / name
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def _base():
    return {0: {"TYPE": "STANDARD"}, 1: {"TYPE": "STANDARD", "CURV": "0.05",
            "DISZ": "5", "GLAS": "N-BK7"}, 2: {"TYPE": "STANDARD", "CURV": "-0.05",
            "DISZ": "40"}}


def test_identical_files_pass(tmp_path):
    a = _write(tmp_path, "a.zmx", _base())
    b = _write(tmp_path, "b.zmx", _base())
    report = diff_domain.diff(a, b, allowed=set())
    assert report["passed"] and report["authorized_only"]


def test_change_on_unauthorized_surface_is_violation(tmp_path):
    after = _base()
    after[2]["CURV"] = "-0.06"
    a = _write(tmp_path, "a.zmx", _base())
    b = _write(tmp_path, "b.zmx", after)
    report = diff_domain.diff(a, b, allowed={1})
    assert not report["passed"]
    assert any("surface 2" in v for v in report["violations"])


def test_change_on_authorized_surface_is_ok(tmp_path):
    after = _base()
    after[1]["CURV"] = "0.06"
    a = _write(tmp_path, "a.zmx", _base())
    b = _write(tmp_path, "b.zmx", after)
    report = diff_domain.diff(a, b, allowed={1})
    assert report["passed"]
    assert report["changed"] == [1]


def test_conic_change_is_detected(tmp_path):
    before = _base()
    before[1]["CONI"] = "-1.4"
    after = _base()
    after[1]["CONI"] = "-1.5"
    a = _write(tmp_path, "a.zmx", before)
    b = _write(tmp_path, "b.zmx", after)
    report = diff_domain.diff(a, b, allowed={2})
    assert not report["passed"], "CONI 改动必须被看到"


def test_asphere_parm_change_is_detected(tmp_path):
    a = tmp_path / "a.zmx"
    b = tmp_path / "b.zmx"
    a.write_text("VERS 1\nSURF 1\n  PARM 1 0.0\n  PARM 2 -1.5e-4\n", encoding="utf-8")
    b.write_text("VERS 1\nSURF 1\n  PARM 1 0.0\n  PARM 2 -9.9e-4\n", encoding="utf-8")
    report = diff_domain.diff(a, b, allowed=set())
    assert not report["passed"], "非球面系数改动必须被看到"


def test_missing_parm_line_is_detected(tmp_path):
    a = tmp_path / "a.zmx"
    b = tmp_path / "b.zmx"
    a.write_text("VERS 1\nSURF 1\n  PARM 1 0.0\n  PARM 2 -1.5e-4\n", encoding="utf-8")
    b.write_text("VERS 1\nSURF 1\n  PARM 1 0.0\n", encoding="utf-8")
    report = diff_domain.diff(a, b, allowed=set())
    assert not report["passed"], "少一条 PARM 就是少一个系数，必须报出来"


def test_utf16_file_is_read(tmp_path):
    path = tmp_path / "u16.zmx"
    path.write_bytes("\ufeffVERS 1\nSURF 1\n  CURV 0.05\n".encode("utf-16-le"))
    header, surfaces = diff_domain.parse(path)
    assert surfaces[1]["CURV"] == ["CURV 0.05"]
