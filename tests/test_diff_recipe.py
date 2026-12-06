"""结构 diff recipe 的离线测试。

这个脚本是"只改了授权面"的机械证据，所以它**漏报**比误报危险得多：
之前按首个 token 建字典，同一个键只留最后一条，于是 CONI（圆锥）根本不在比较键里、
38 条 PARM 只比最后一条、24 条 WAVM 只比最后一条——非球面系数和波长改动全部隐形。
"""
from __future__ import annotations

import importlib.util
import pathlib
import sys

import pytest

SPEC = importlib.util.spec_from_file_location(
    "diff_prescription",
    pathlib.Path(__file__).resolve().parents[1] / "skills" / "recipes" / "diff_prescription.py",
)
diff = importlib.util.module_from_spec(SPEC)
sys.modules["diff_prescription"] = diff
SPEC.loader.exec_module(diff)


BASE = """VERS 181119 16542 101059 L101059
MODE SEQ
ENPD 1.125
WAVM 1 0.4861327 1
WAVM 2 0.546074 1
WAVM 3 0.6562725 1
SURF 0
  TYPE STANDARD
  CURV 0 0 0 0 0 ""
  DISZ 1.0E+10
SURF 26
  TYPE EVENASPH
  CURV 2.94E-03 0 0 0 0 ""
  DISZ -4.6499321727298897
  GLAS H-TF3L 3 0 1 0 0 0 0 0 0 0 CDGM
  DIAM 8.4738354000213665 0 0 0 1 ""
  CONI -1.4
  PARM 1 1.0E-03
  PARM 2 -2.0E-05
  PARM 3 3.0E-07
SURF 33
  TYPE STANDARD
  CURV -1.0E-02 0 0 0 0 ""
  DISZ -35.0
  CONI 0
  STOP
"""


def write(tmp_path, name, text):
    path = tmp_path / name
    path.write_bytes(b"\xff\xfe" + text.encode("utf-16-le"))
    return str(path)


def run(tmp_path, after_text, allow="26"):
    before = write(tmp_path, "before.zmx", BASE)
    after = write(tmp_path, "after.zmx", after_text)
    return diff.parse(before), diff.parse(after), allow


def changed_keys(parsed_before, parsed_after, index):
    _, s1 = parsed_before
    _, s2 = parsed_after
    a, b = s1.get(index, {}), s2.get(index, {})
    return {key for key in set(a) | set(b)
            if not diff.same_lines(a.get(key, []), b.get(key, []), diff.same_value, 1e-6)}


def test_conic_is_the_real_key_name():
    """CONI 是 .zmx 里圆锥系数的真名；CONIC 从来不出现。"""
    assert "CONI" in diff.SURFACE_KEYS
    assert "CONIC" not in diff.SURFACE_KEYS


def test_conic_change_on_unauthorized_surface_is_caught(tmp_path):
    after = BASE.replace("  CONI 0\n  STOP", "  CONI -0.8\n  STOP")
    before, after_parsed, _ = run(tmp_path, after)
    assert "CONI" in changed_keys(before, after_parsed, 33)


def test_first_parm_change_is_caught(tmp_path):
    """PARM 1 变了、PARM 3 没变——只留最后一条的实现会漏掉它。"""
    after = BASE.replace("PARM 1 1.0E-03", "PARM 1 9.9E-03")
    before, after_parsed, _ = run(tmp_path, after)
    assert "PARM" in changed_keys(before, after_parsed, 26)


def test_missing_parm_is_caught(tmp_path):
    after = BASE.replace("  PARM 3 3.0E-07\n", "")
    before, after_parsed, _ = run(tmp_path, after)
    assert "PARM" in changed_keys(before, after_parsed, 26)


def test_wavelength_header_change_is_caught(tmp_path):
    after = BASE.replace("WAVM 1 0.4861327 1", "WAVM 1 0.5 1")
    before, after_parsed, _ = run(tmp_path, after)
    assert "WAVM" in before[0] and "WAVM" in after_parsed[0]
    assert not diff.same_lines(before[0]["WAVM"], after_parsed[0]["WAVM"],
                               diff.same_prefix, 1e-6)


def test_untouched_file_reports_no_change(tmp_path):
    before, after_parsed, _ = run(tmp_path, BASE)
    for index in (0, 26, 33):
        assert changed_keys(before, after_parsed, index) == set()
    assert diff.same_lines(before[0]["ENPD"], after_parsed[0]["ENPD"],
                           diff.same_prefix, 1e-6)


def test_stop_flag_is_tracked(tmp_path):
    after = BASE.replace("  CONI 0\n  STOP", "  CONI 0")
    before, after_parsed, _ = run(tmp_path, after)
    assert "STOP" in changed_keys(before, after_parsed, 33)


def test_tolerance_absorbs_last_digit_rewrite(tmp_path):
    """Zemax 重存会重排小数位；1e-6 相对容差必须吸收它。"""
    after = BASE.replace("DISZ -4.6499321727298897", "DISZ -4.6499321727298900")
    before, after_parsed, _ = run(tmp_path, after)
    assert "DISZ" not in changed_keys(before, after_parsed, 26)


@pytest.mark.parametrize("key,old,new", [
    ("CURV", "2.94E-03", "2.95E-03"),
    ("DISZ", "-4.6499321727298897", "-4.7"),
    ("GLAS", "H-TF3L", "N-BK7"),
    ("TYPE", "EVENASPH", "STANDARD"),
])
def test_geometry_fields_are_compared(tmp_path, key, old, new):
    after = BASE.replace(old, new)
    before, after_parsed, _ = run(tmp_path, after)
    assert key in changed_keys(before, after_parsed, 26)


def test_cli_exit_code_reports_violation(tmp_path, capsys, monkeypatch):
    before = write(tmp_path, "b.zmx", BASE)
    after = write(tmp_path, "a.zmx", BASE.replace("CONI 0", "CONI -0.8"))
    monkeypatch.setattr(sys, "argv", ["diff_prescription.py", before, after, "--allow", "26"])
    assert diff.main() == 1
    assert "RESULT: FAIL" in capsys.readouterr().out


def test_cli_passes_when_only_allowed_surface_changed(tmp_path, capsys, monkeypatch):
    before = write(tmp_path, "b.zmx", BASE)
    after = write(tmp_path, "a.zmx", BASE.replace("CONI -1.4", "CONI -2.5"))
    monkeypatch.setattr(sys, "argv", ["diff_prescription.py", before, after, "--allow", "26"])
    assert diff.main() == 0
    assert "RESULT: PASS" in capsys.readouterr().out
