"""处方 diff：证明"只改了被授权的面"（G9 的机械证据）。

为什么不是逐行 diff
------------------
Zemax 保存时会把 .zmx 重写成 UTF-16LE，并重新格式化数字、重排 solve 码、升级 VERS。
逐行比会得到几百条假差异。所以这里比的是**语义字段**：
TYPE / CURV / DISZ / GLAS / DIAM / CONI / PARM / COMM / 光阑标志。
数值比较带相对容差（默认 1e-6）。

同一个键会重复出现（PARM 1..8、WAVM 1..N），所以每个键按出现顺序存成列表，
逐条比——只留最后一条会让非球面系数和波长改动全部消失（这是旧脚本的真 bug）。
"""
from __future__ import annotations

import re

NUM = re.compile(r"[-+]?\d+\.?\d*(?:[eE][-+]?\d+)?")
IGNORE_HEADER = {"VERS", "LANG", "PFIL", "NAME", "COFN",
                 "MNUM", "MOFF", "TOL", "NSCD", "HYPR"}
# 圆锥系数在 .zmx 里是 CONI，不是 CONIC
SURFACE_KEYS = {"TYPE", "CURV", "DISZ", "GLAS", "DIAM", "CONI", "PARM", "COMM"}


def read_text(path) -> str:
    data = open(path, "rb").read()
    if data[:2] == b"\xff\xfe":
        return data.decode("utf-16-le", "replace").lstrip("\ufeff")
    if data[:2] == b"\xfe\xff":
        return data.decode("utf-16-be", "replace").lstrip("\ufeff")
    if data[:3] == b"\xef\xbb\xbf":
        return data[3:].decode("utf-8", "replace")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("latin-1")


def _numbers(line: str) -> list[float]:
    return [float(x) for x in NUM.findall(line)]


def parse(path) -> tuple[dict, dict]:
    header, surfaces, current = {}, {}, None
    for line in read_text(path).splitlines():
        text = line.strip()
        if not text:
            continue
        match = re.match(r"^SURF\s+(\d+)\b", text)
        if match:
            current = int(match.group(1))
            surfaces[current] = {}
            continue
        key = text.split()[0].upper()
        if current is None:
            if key not in IGNORE_HEADER:
                header.setdefault(key, []).append(text)
            continue
        if key in SURFACE_KEYS:
            surfaces[current].setdefault(key, []).append(text)
        elif key == "STOP":
            surfaces[current].setdefault("STOP", []).append("STOP")
    return header, surfaces


def same_prefix(a: str, b: str, tol: float = 1e-6) -> bool:
    na, nb = _numbers(a), _numbers(b)
    if na and nb:
        return all(abs(x - y) <= tol * max(1.0, abs(x), abs(y))
                   for x, y in zip(na, nb))
    return a == b


def same_value(a: str, b: str, tol: float = 1e-6) -> bool:
    na, nb = _numbers(a), _numbers(b)
    if len(na) == len(nb) and na:
        return all(abs(x - y) <= tol * max(1.0, abs(x), abs(y))
                   for x, y in zip(na, nb))
    return a == b


def same_lines(a: list, b: list, compare, tol: float) -> bool:
    """条数不同就是变了（少一条 PARM 就是少一个非球面系数）。"""
    if len(a) != len(b):
        return False
    return all(compare(x, y, tol) for x, y in zip(a, b))


def diff(before, after, allowed: set[int], tol: float = 1e-6) -> dict:
    h1, s1 = parse(before)
    h2, s2 = parse(after)
    violations: list[str] = []
    changed: list[int] = []
    changed_fields: dict[int, list[str]] = {}

    for key in sorted(set(h1) | set(h2)):
        if not same_lines(h1.get(key, []), h2.get(key, []), same_prefix, tol):
            violations.append(f"header {key} 变化")

    for index in sorted(set(s1) | set(s2)):
        a, b = s1.get(index, {}), s2.get(index, {})
        delta = [key for key in sorted(set(a) | set(b))
                 if not same_lines(a.get(key, []), b.get(key, []), same_value, tol)]
        if not delta:
            continue
        if index in allowed:
            changed.append(index)
            changed_fields[index] = delta
        else:
            violations.append(f"surface {index}: changed {', '.join(delta)}")

    return {
        "passed": not violations,
        "authorized_only": not violations,
        "allowed": sorted(allowed),
        "changed": changed,
        "changed_fields": changed_fields,
        "violations": violations,
    }
