"""build_lib_eyepiece.py - 把 ZEBASE 目镜反转后装进目标系统。

用法: python build_lib_eyepiece.py <源zmx> <输出zmx> --replace 33-36 --eye-from 37

做法：
  1. 加载库目镜（C_028 ERFLE 30°），用 RunTool_ReverseElements 反转；
  2. 用 BFL 扫描找准直物距（BFL=10000 即平行光输出）；
  3. 缩放到 f=16.667；
  4. 替换目标系统的指定面区间，人眼模型接在眼距处。
"""
import os, sys, json, argparse
sys.stdout.reconfigure(encoding="utf-8")
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
os.environ.setdefault("PYTHONNET_RUNTIME", "netfx")
from zemax_mcp.backends.zos import ZosBackend
HERE = os.path.dirname(os.path.abspath(__file__))

def readZ(p):
    b = open(p, "rb").read()
    return b.decode("utf-16-le").lstrip("\ufeff") if b[:2] == b"\xff\xfe" else b.decode("latin1")
def writeZ(p, t):
    open(p, "wb").write(b"\xff\xfe" + t.encode("utf-16-le"))
def blocks(ls):
    out = []
    for i, l in enumerate(ls):
        s = l.strip()
        if s.startswith("SURF ") and len(s.split()) == 2:
            out.append([int(s.split()[1]), i, len(ls)])
    for k in range(len(out) - 1):
        out[k][2] = out[k + 1][1]
    return out

def extract_lib_eyepiece(lib_name, target_efl=16.667):
    be = ZosBackend().open()
    try:
        be.load(os.path.join(HERE, lib_name))
        s = be.system
        for c in ("SCHOTT", "OLD_SCHOTT"):
            try: s.SystemData.MaterialCatalogs.AddCatalog(c)
            except Exception: pass
        s.UpdateStatus()
        lde = s.LDE
        lde.RunTool_ReverseElements(1, lde.NumberOfSurfaces - 2)
        s.UpdateStatus()
        efl = be.first_order()["effective_focal_length_mm"]
        # 找准直物距：BFL 达 10000 即为平行光输出
        front = None
        d = 2.0
        while d < 40.0:
            lde.GetSurfaceAt(0).Thickness = d
            s.UpdateStatus()
            if be.first_order()["back_focal_length_mm"] >= 9999.0:
                front = d; break
            d += 0.05
        if front is None:
            raise SystemExit("没找到准直物距")
        k = target_efl / abs(efl)
        surf = []
        for i in range(1, lde.NumberOfSurfaces - 2):   # 跳过物面/像面/最后哑面
            sf = lde.GetSurfaceAt(i)
            surf.append({"R": float(sf.Radius), "T": float(sf.Thickness),
                          "G": str(sf.Material), "SD": float(sf.SemiDiameter)})
        return {"surf": surf, "scale": k, "front": front * k,
                "efl_lib": efl, "efl_target": target_efl}
    finally:
        be.close()

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src"); ap.add_argument("out")
    ap.add_argument("--lib", default="c_028_lib.zmx")
    ap.add_argument("--replace", required=True, help="替换的面区间，如 33-36")
    ap.add_argument("--eye-from", type=int, required=True, help="人眼模型起始面号")
    ap.add_argument("--eye-relief", type=float, default=15.0)
    ap.add_argument("--efl", type=float, default=16.667)
    args = ap.parse_args()
    a, b = args.replace.split("-");
    lo, hi = int(a), int(b)
    lib = extract_lib_eyepiece(args.lib, args.efl)
    k = lib["scale"]
    print("库目镜: EFL=%.3f 缩放=%.5f 准直物距=%.3f (缩放后)" % (
        lib["efl_lib"], k, lib["front"]))
    lines = readZ(args.src).split("\r\n")
    bs = blocks(lines)
    b_lo = next(x for x in bs if x[0] == lo)
    b_eye = next(x for x in bs if x[0] == args.eye_from)
    prev = next(x for x in bs if x[0] == lo - 1)
    # 前一面的厚度：加准直物距
    oldT = None
    for i in range(prev[1], prev[2]):
        if lines[i].strip().startswith("DISZ "):
            oldT = float(lines[i].split()[1]); break
    newT = oldT - lib["front"] if oldT < 0 else oldT + lib["front"]
    head = lines[:prev[1]]
    blk_prev = []
    for i in range(prev[1], prev[2]):
        if lines[i].strip().startswith("DISZ "):
            blk_prev.append("  DISZ %.15E" % newT)
        else:
            blk_prev.append(lines[i])
    idx = lo
    lens = []
    items = lib["surf"]
    for j, it in enumerate(items):
        R = it["R"] * k if abs(it["R"]) < 1e9 else 0.0
        curv = 0.0 if abs(it["R"]) > 1e9 else 1.0 / R
        T = it["T"] * k
        if j == len(items) - 1:
            T = -args.eye_relief
        lens += ["SURF %d" % idx, "  TYPE STANDARD", "  FIMP ", "",
                 "  CURV %.15E 0 0 0 0 \"\"" % curv,
                 "  HIDE 0 0 0 0 0 0 0 0 0 0", "  MIRR 2 0",
                 "  SLAB %d" % max(idx - 1, 1), "  DISZ %.15E" % (-T)]
        g = it["G"].strip()
        if g and g not in ("-", ""):
            lens.append("  GLAS %s 0 0 0 0 0 0 0 0 0 0 " % g)
        lens += ["  DIAM %.6f 0 0 0 1 \"\"" % (it["SD"] * k),
                 "  MEMA %.6f 0 0 0 1 \"\"" % (it["SD"] * k),
                 "  POPS 0 0 0 0 0 0 0 0 1 1 1 1 0 0 0 0"]
        idx += 1
    tail = lines[b_eye[1]:]
    tail2 = []
    for l in tail:
        s = l.strip()
        if s.startswith("SURF ") and len(s.split()) == 2:
            n = int(s.split()[1])
            tail2.append("SURF %d" % (n - args.eye_from + idx))
        else:
            tail2.append(l)
    out = head + blk_prev + lens + tail2
    for i in range(len(out)):
        if out[i].strip().startswith("GCAT") and "SCHOTT" not in out[i]:
            out[i] = out[i].rstrip() + " SCHOTT "; break
    writeZ(args.out, "\r\n".join(out))
    n = sum(1 for l in out if l.strip().startswith("SURF "))
    print("写出 %s: %d 面 (目镜 %d..%d, 人眼 %d..)" % (
        os.path.basename(args.out), n, lo, idx - 1, idx))

if __name__ == "__main__":
    main()
