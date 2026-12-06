"""set_variables.py - 只在授权面区间内设变量，越界立即报错。

用法:
    python skills/recipes/set_variables.py <lens.zmx> --allow 26-32 --fields radius,thickness

为什么单独写一个:
    "只许改 26..32" 是任务硬约束。手写循环很容易把区间外的面也 MakeSolveVariable，
    结果优化器偷偷改了不该改的面。这个脚本把"授权区间"变成参数，越界直接拒绝。
"""
import argparse
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
os.environ.setdefault("PYTHONNET_RUNTIME", "netfx")

from zemax_mcp.backends.zos import ZosBackend


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("lens")
    ap.add_argument("--allow", required=True, help="授权面区间，例如 26-32")
    ap.add_argument("--fields", default="radius,thickness", help="要设为变量的字段")
    ap.add_argument("--save", default="", help="另存路径（默认覆盖工作副本）")
    args = ap.parse_args()

    lo, hi = (int(x) for x in args.allow.split("-"))
    fields = [f.strip() for f in args.fields.split(",") if f.strip()]
    allowed = set(range(lo, hi + 1))

    work = args.lens
    if not args.save:
        work = args.lens.replace(".zmx", "_vars.zmx") if args.lens.endswith(".zmx") else args.lens + "_vars.zmx"
        shutil.copy2(args.lens, work)

    be = ZosBackend().open()
    try:
        be.load(work)
        system = be.system
        total = int(system.LDE.NumberOfSurfaces)
        # 先把区间外的变量全部固定，避免"继承"上一个脚本留下的变量
        for i in range(total):
            if i in allowed:
                continue
            for field in ("radius", "thickness", "conic"):
                try:
                    be.set_solve(i, field, "fixed")
                except Exception:
                    pass
        for i in sorted(allowed):
            for field in fields:
                be.set_solve(i, field, "variable")
        print("variables now:", be.variable_count())
        print("allowed surfaces:", sorted(allowed))
        if args.save:
            be.save(args.save)
            print("saved", args.save)
    finally:
        be.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
