#!/usr/bin/env python3
"""diff_prescription.py - 结构 diff：证明"只改了被授权的面"。

用法:
    python skills/recipes/diff_prescription.py <原始.zmx> <结果.zmx> --allow 26-32

为什么需要它:
    "只改 26..32 面"这种约束，人眼检查 42 个面会漏；脚本不会。
    这是验收环节的机械证据（见 docs/verification.md）。

为什么不是逐行 diff:
    Zemax 保存时会把 .zmx 重写成 UTF-16LE，并重新格式化数字、重排 solve 码、
    升级 VERS。逐行比会得到几百条假差异。所以这里比的是**语义字段**：
    TYPE / CURV / DISZ / GLAS 名称 / DIAM / CONI / PARM / COMM / 光阑标志。
    数值比较带相对容差（默认 1e-6）。

同一个键会重复出现（PARM 1..8、WAVM 1..N），所以每个键按**出现顺序**存成列表，
逐条比——只留最后一条会让非球面系数和波长改动全部消失。
"""
import argparse
import re
import sys

NUM = re.compile(r"[-+]?\d+\.?\d*(?:[eE][-+]?\d+)?")
# 头部里这些键是"格式/默认值"级别，跟光学设计无关：
#   VERS/LANG/PFIL/NAME/COFN  版本与文件信息
#   NSCD/HYPR                 非序列默认参数（本设计是纯序列）
#   MNUM/MOFF/TOL             评价函数尾部标记（另有专门的 MF 比较方式）
IGNORE_HEADER = {"VERS", "LANG", "PFIL", "NAME", "COFN", "MNUM", "MOFF", "TOL", "NSCD", "HYPR"}
# 圆锥系数在 .zmx 里是 CONI，不是 CONIC
SURFACE_KEYS = {"TYPE", "CURV", "DISZ", "GLAS", "DIAM", "CONI", "PARM", "COMM"}


def read_text(path):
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


def numbers(line):
    return [float(x) for x in NUM.findall(line)]


def parse(path):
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


def same_prefix(a, b, tol=1e-6):
    """头部行：比较公共前缀。Zemax 重存时常把固定长度数组截断或补零
    （YFLN 12->6、FWGN 12->6、FTYP 多一位），前缀相同即视为未变。"""
    na, nb = numbers(a), numbers(b)
    if na and nb:
        for x, y in zip(na, nb):
            if abs(x - y) > tol * max(1.0, abs(x), abs(y)):
                return False
        return True
    return a == b


def same_value(a, b, tol=1e-6):
    """数值按相对容差比；非数值按字符串比。"""
    na, nb = numbers(a), numbers(b)
    if len(na) == len(nb) and na:
        for x, y in zip(na, nb):
            if abs(x - y) > tol * max(1.0, abs(x), abs(y)):
                return False
        return True
    return a == b


def same_lines(a, b, compare, tol):
    """条数不同就是变了（少一条 PARM 就是少一个非球面系数）。"""
    if len(a) != len(b):
        return False
    return all(compare(x, y, tol) for x, y in zip(a, b))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("before")
    ap.add_argument("after")
    ap.add_argument("--allow", default="", help="允许变化的面区间，例如 26-32 或 26,27,28")
    ap.add_argument("--tol", type=float, default=1e-6)
    args = ap.parse_args()

    allowed = set()
    for part in args.allow.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            lo, hi = part.split("-", 1)
            allowed.update(range(int(lo), int(hi) + 1))
        else:
            allowed.add(int(part))

    h1, s1 = parse(args.before)
    h2, s2 = parse(args.after)
    violations, changed = [], []

    for key in sorted(set(h1) | set(h2)):
        if not same_lines(h1.get(key, []), h2.get(key, []), same_prefix, args.tol):
            violations.append("header %s: %r -> %r" % (key, h1.get(key), h2.get(key)))

    for index in sorted(set(s1) | set(s2)):
        a, b = s1.get(index, {}), s2.get(index, {})
        delta = []
        for key in sorted(set(a) | set(b)):
            if not same_lines(a.get(key, []), b.get(key, []), same_value, args.tol):
                delta.append(key)
        if not delta:
            continue
        if index in allowed:
            changed.append((index, delta))
        else:
            violations.append("surface %d: changed %s" % (index, ", ".join(delta)))

    print("allowed surfaces:", sorted(allowed) or "(none)")
    for index, delta in changed:
        print("CHANGED surface %d: %s" % (index, ", ".join(delta)))
    if violations:
        print("")
        print("VIOLATIONS (%d):" % len(violations))
        for item in violations:
            print("  -", item)
        print("")
        print("RESULT: FAIL")
        return 1
    print("")
    print("RESULT: PASS (only allowed surfaces changed)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
