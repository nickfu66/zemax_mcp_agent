"""focus_scan.py - 一维对焦扫描（强敏感系统必备）。

用法:
    python skills/recipes/focus_scan.py <lens.zmx> --surface 32 --span 1.0 --step 0.05

做什么:
    固定其它变量，只改某个"对焦面"的厚度，扫描一段区间，用**全视场平均 MTF**
    （或最大点径）找最佳焦点，打印曲线并给出最佳值。

为什么需要:
    目镜/望远系统的焦深极浅（实测物方 5 mm 变化即可让 MTF 归零）。
    直接让 DLS 优化，优化器会拿"离焦"当"像差"降 merit，得到 merit 很低但 MTF 很差的解。
    正确做法：像差优化与对焦分离，对焦放在外层循环。
"""
import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
os.environ.setdefault("PYTHONNET_RUNTIME", "netfx")

from zemax_mcp.backends.zos import ZosBackend


def mean_mtf(be, freq: float):
    data = be.mtf(freq)
    vals = [v for row in data["per_field"] for v in (row["tangential"], row["sagittal"]) if v is not None]
    return (sum(vals) / len(vals) if vals else 0.0), data["min_mtf"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("lens")
    ap.add_argument("--surface", type=int, required=True)
    ap.add_argument("--span", type=float, default=1.0, help="总扫描范围（±span/2）")
    ap.add_argument("--step", type=float, default=0.05)
    ap.add_argument("--freq", type=float, default=50.0)
    args = ap.parse_args()

    be = ZosBackend().open()
    try:
        be.load(args.lens)
        lde = be.system.LDE
        center = float(lde.GetSurfaceAt(args.surface).Thickness)
        best = (-1.0, center)
        n = int(round(args.span / args.step / 2))
        for k in range(-n, n + 1):
            value = center + k * args.step
            be.set_surface(args.surface, thickness=value)
            mean, minimum = mean_mtf(be, args.freq)
            flag = ""
            if mean > best[0]:
                best = (mean, value)
                flag = " *"
            print("  t%d=%9.4f  mean_mtf=%.4f  min=%.4f%s" % (args.surface, value, mean, minimum, flag))
        be.set_surface(args.surface, thickness=best[1])
        print("")
        print("BEST: t%d = %.4f (mean MTF %.4f)" % (args.surface, best[1], best[0]))
        print("注意：最佳点通常很尖，正式优化时把该厚度固定在这个值附近再跑 DLS。")
    finally:
        be.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
