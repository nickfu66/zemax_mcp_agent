#!/usr/bin/env python
"""分级优化引擎（支持非球面系数变量）。

干什么
------
对一个 .zmx 做阶段化优化：几何(RSCE) -> 波前(RWCE) -> MTF 收尾，
每轮按当前最差视场自适应加权（maximin），只接受验收口径变好的解，变差回滚。

和工具层的关系：本脚本绕过 MCP 工具层直接调后端，因为工具层当时没有
"非球面 PARM1-8 作变量"的能力（ZOS-API 通过 LDE 列号 12..19 访问）。
P1 的 set_variables 补齐后本脚本应被淘汰。

前置条件
--------
- Windows + OpticStudio + pythonnet，**完整权限**终端；
- 路径全 ASCII（中文目录会让 DLS 卡死）。

怎么跑
------
    python skills/recipes/staged_optimize.py 镜头.zmx 输出前缀 \
        --config p1 --plan progressive --rounds 5 --budget 2400

    --config  预置的变量/约束方案（见 CONFIGS，按需自己加）
    --plan    progressive | waveonly | close
    --efl     可选，锁定 EFFL 目标（默认用起点 EFL）

输出什么
--------
- <前缀>.log：每阶段意图、每轮 merit/点列/MTF/接受或回滚；
- <前缀>_best.zmx：验收口径最好的解；
- <前缀>_result.json：起点与最终指标。

三条必须知道的坑
----------------
1. MTFT/MTFS 的 target 是**期望值**，设 0 会把 MTF 压向 0；
2. OPDX 用 Px=Py=0 只采主光线，等于没约束——全光瞳用 RWCE；
3. 不锁 EFFL 时优化器会用改焦距换 MTF（实测 28→37）。
"""
import os, sys, json, time, argparse
sys.stdout.reconfigure(encoding="utf-8")
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
os.environ.setdefault("PYTHONNET_RUNTIME", "netfx")
from zemax_mcp.backends.zos import ZosBackend

PARM_COLS = list(range(12, 20))
MTF_GOAL = 0.35   # MTFT/MTFS 的 target 是"期望值"：设 0 会把 MTF 压向 0
FIELD_W = [1.0, 1.0, 1.2, 1.6, 2.4, 4.0]

CONFIGS = {
    # 思路1：只动 34(厚度) 35 36
    "p1": {"radii": [35, 36], "conics": [35, 36], "aspheres": [35, 36],
           "thickness": {34: (0.3, 20.0), 35: (-30.0, -0.5), 36: (-80.0, -3.0)},
           "k_lim": 10.0, "parm_count": 5},
    # 思路1b：思路1 + 加一片球面场镜（37/38 为场镜前后表面）
    "p1b": {"radii": [35, 36, 37, 38], "conics": [35, 36], "aspheres": [35, 36],
            "thickness": {34: (0.3, 20.0), 35: (-30.0, -0.5), 36: (-30.0, -0.5),
                          37: (-8.0, -0.5), 38: (-40.0, -1.0)},
            "k_lim": 10.0, "parm_count": 5},
    # 思路3：只动最后两个镜片（33/34 非球面），其余冻结
    "p3": {"radii": [33, 34], "conics": [33, 34], "aspheres": [33, 34],
           "thickness": {32: (-200.0, -5.0), 33: (-60.0, -2.0), 34: (-30.0, -0.8)},
           "k_lim": 10.0, "parm_count": 6},
    # 思路2b：思路2 + 加一片弱球面场镜（35/36 为场镜前后表面）
    "p2b": {"radii": [26,27,28,29,30,31,32,33,34,35,36], "conics": [], "aspheres": [],
            "thickness": {26: (-20.0,-0.5), 27: (-20.0,-0.5), 28: (-60.0,-0.5),
                          29: (-20.0,-0.5), 30: (-200.0,-0.5), 31: (-20.0,-0.5),
                          32: (-30.0,-1.0), 33: (-15.0,-0.5), 34: (-15.0,-0.8),
                          35: (-6.0,-0.5), 36: (-15.0,-0.8)},
            "k_lim": 10.0, "parm_count": 0},
    # 思路2：33/34 为真实球面透镜；26..32 也可动
    "p2": {"radii": [26, 27, 28, 29, 30, 31, 32, 33, 34], "conics": [], "aspheres": [],
           "thickness": {26: (-20.0, -0.5), 27: (-20.0, -0.5), 28: (-60.0, -0.5),
                         29: (-20.0, -0.5), 30: (-200.0, -0.5), 31: (-20.0, -0.5),
                         32: (-30.0, -1.0), 33: (-15.0, -0.5), 34: (-40.0, -1.0)},
           "k_lim": 10.0, "parm_count": 0},
}


def add(be, op, target, weight, cells):
    be.add_operand(op, target=target, weight=weight, cells=cells)


def set_variables(be, cfg, level="full"):
    lde = be.system.LDE
    used = []
    for si in cfg["radii"]:
        try: lde.GetSurfaceAt(si).RadiusCell.MakeSolveVariable(); used.append("s%d.R" % si)
        except Exception: pass
    for si in cfg["conics"]:
        try: lde.GetSurfaceAt(si).ConicCell.MakeSolveVariable(); used.append("s%d.K" % si)
        except Exception: pass
    for si in cfg["thickness"]:
        try: lde.GetSurfaceAt(si).ThicknessCell.MakeSolveVariable(); used.append("s%d.T" % si)
        except Exception: pass
    if level == "full":
        for si in cfg["aspheres"]:
            surf = lde.GetSurfaceAt(si)
            for col in PARM_COLS[: cfg["parm_count"]]:
                try: surf.GetCellAt(col).MakeSolveVariable(); used.append("s%d.P%d" % (si, col-11))
                except Exception: pass
    return used


def freeze_all(be, cfg):
    lde = be.system.LDE
    idx = set(cfg["radii"]) | set(cfg["conics"]) | set(cfg["thickness"]) | set(cfg["aspheres"])
    for si in idx:
        surf = lde.GetSurfaceAt(si)
        for cell in (surf.RadiusCell, surf.ConicCell, surf.ThicknessCell):
            try: cell.MakeSolveFixed()
            except Exception: pass
        if si in cfg["aspheres"]:
            for col in PARM_COLS:
                try: surf.GetCellAt(col).MakeSolveFixed()
                except Exception: pass


def capture(be, cfg):
    lde = be.system.LDE
    st = {}
    idx = set(cfg["radii"]) | set(cfg["conics"]) | set(cfg["thickness"]) | set(cfg["aspheres"])
    for si in idx:
        surf = lde.GetSurfaceAt(si)
        for tag, attr in (("R","Radius"), ("T","Thickness"), ("K","Conic")):
            try: st[(si, tag)] = float(getattr(surf, attr))
            except Exception: pass
        if si in cfg["aspheres"]:
            for col in PARM_COLS:
                try: st[(si, col)] = float(surf.GetCellAt(col).DoubleValue)
                except Exception: pass
    return st


def restore(be, cfg, st):
    lde = be.system.LDE
    idx = set(cfg["radii"]) | set(cfg["conics"]) | set(cfg["thickness"]) | set(cfg["aspheres"])
    for si in idx:
        surf = lde.GetSurfaceAt(si)
        for tag, attr in (("R","Radius"), ("T","Thickness"), ("K","Conic")):
            if (si, tag) in st:
                try: setattr(surf, attr, st[(si, tag)])
                except Exception: pass
        if si in cfg["aspheres"]:
            for col in PARM_COLS:
                if (si, col) in st:
                    try: surf.GetCellAt(col).DoubleValue = st[(si, col)]
                    except Exception: pass
    be.system.UpdateStatus()


def build(be, cfg, kind, fields, freqs, weights=None, efl_target=None):
    be.clear_merit(); be.merit_value()
    n = 0
    if efl_target:
        # 锁焦距：否则优化器会用"改焦距"来换 MTF（实测 EFL 从 28 漂到 37）
        add(be, "EFFL", float(efl_target), 300.0, {"Param1": 1})
        n += 1
    if kind == "wave":
        # 只用 RWCE：它是全光瞳 RMS 波前（环数采样），一个操作数覆盖整个光瞳。
        # 不要用 OPDX 且 Px=Py=0 —— 那只是主光线，参考点自身，等于没约束（实测会把系统优化崩）。
        wmap0 = weights or {}
        for wave in (1, 2):
            ww = 1.0 if wave == 1 else 0.4
            for fi in fields:
                add(be, "RWCE", 0.0, ww * wmap0.get(fi, FIELD_W[fi-1]),
                    {"Param1": 4, "Param2": wave, "Param3": 0.0, "Param4": (fi-1)/5.0})
                n += 1
    elif kind == "spot":
        for wave in (1, 2):
            for fi in fields:
                add(be, "RSCE", 0.0, (1.0 if wave == 1 else 0.4) * FIELD_W[fi-1],
                    {"Param1": 3, "Param2": wave, "Param3": 0.0, "Param4": (fi-1)/5.0})
                n += 1
    elif kind == "mtf":
        wmap = weights or {}
        for freq in freqs:
            for fi in fields:
                wgt = wmap.get(fi, FIELD_W[fi-1])
                for k in ("MTFT", "MTFS"):
                    add(be, k, MTF_GOAL, wgt,
                        {"Param1": 1, "Param2": 0, "Param3": fi, "Param4": float(freq)})
                    n += 1
        # 哨兵：MTFT target=0 时，视场丢光会返回 0，贡献也是 0，
        # 优化器于是"杀掉视场"来降低 merit。必须用 RSCE 把光线钉住。
        for fi in fields:
            add(be, "RSCE", 0.0, 0.02 * wmap.get(fi, FIELD_W[fi-1]),
                {"Param1": 3, "Param2": 1, "Param3": 0.0, "Param4": (fi-1)/5.0})
            n += 1
    for si in cfg["conics"]:
        add(be, "COLT", cfg["k_lim"], 200.0, {"Param1": si})
        add(be, "COGT", -cfg["k_lim"], 200.0, {"Param1": si})
        n += 2
    for si, (lo, hi) in cfg["thickness"].items():
        add(be, "MNCT", lo, 300.0, {"Param1": si, "Param2": si})
        add(be, "MXCT", hi, 300.0, {"Param1": si, "Param2": si})
        n += 2
    return n


def measure(be):
    out = {}
    try:
        fo = be.first_order()
        out["f_number"] = round(float(fo.get("f_number") or 0), 3)
        out["efl"] = round(float(fo.get("effective_focal_length_mm") or 0), 3)
    except Exception: pass
    try:
        sp = be.spot()
        out["spot"] = [round(float(r.get("rms_um") or 0), 2) for r in sp["per_field"]]
        out["dead"] = [i+1 for i, v in enumerate(out["spot"]) if v <= 0]
        out["spot_max"] = max(out["spot"]) if out["spot"] else None
    except Exception:
        out["spot"] = None; out["dead"] = [1]; out["spot_max"] = None
    for f in (30.0, 35.0, 40.0):
        try:
            m = be.mtf(f)
            per = []
            for x in m["per_field"]:
                vals = [v for v in (x.get("tangential"), x.get("sagittal")) if v is not None]
                per.append(round(min(vals), 4) if vals else None)
            flat = [v for v in per if v is not None]
            out["mtf%d" % int(f)] = round(min(flat), 4) if flat else None
            if int(f) == 35:
                out["per_field35"] = per
        except Exception:
            out["mtf%d" % int(f)] = None
    # 曲线单调性：17.5-40 lp/mm 内每个 (视场,方向) 的最大上升量
    try:
        payload = be.mtf_curve(max_frequency=45.0)
        rise = 0.0
        for c in payload.get("per_field") or []:
            fr = c.get("frequencies") or []
            for key in ("tangential", "sagittal"):
                pts = [(f, v) for f, v in zip(fr, c.get(key) or [])
                       if f is not None and v is not None and 17.5 <= f <= 40]
                for (_, v1), (_, v2) in zip(pts, pts[1:]):
                    if v2 > v1:
                        rise = max(rise, v2 - v1)
        out["max_rise"] = round(rise, 4)
    except Exception:
        out["max_rise"] = None
    return out


def key_for(kind, m, freq):
    """统一验收口径：丢光最少 > MTF@35 最高 > MTF@40 最高 > 点列最小。

    不按阶段换口径——几何阶段的"点列变小"如果让 MTF 变差，那不算改进。
    """
    dead = len(m.get("dead") or [])
    m35 = m.get("mtf35"); m40 = m.get("mtf40")
    spot = m.get("spot_max")
    rise = m.get("max_rise")
    return (dead,
            -(m35 if m35 is not None else -1),
            -(m40 if m40 is not None else -1),
            rise if rise is not None else 1e9,
            spot if spot is not None else 1e9)


def sanity(be, cfg):
    lde = be.system.LDE
    bad = []
    for si in cfg["conics"]:
        k = float(lde.GetSurfaceAt(si).Conic)
        if abs(k) > cfg["k_lim"] * 3: bad.append("s%d K=%.3g" % (si, k))
    for si in cfg["aspheres"]:
        surf = lde.GetSurfaceAt(si)
        for col in PARM_COLS[: cfg["parm_count"]]:
            try: v = float(surf.GetCellAt(col).DoubleValue)
            except Exception: continue
            if abs(v) > 1e3: bad.append("s%d P%d=%.3g" % (si, col-11, v))
    for si, (lo, hi) in cfg["thickness"].items():
        t = float(lde.GetSurfaceAt(si).Thickness)
        if not (min(lo,hi) - 0.3 <= t <= max(lo,hi) + 0.3): bad.append("s%d T=%.3g" % (si, t))
    return bad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("zmx"); ap.add_argument("prefix")
    ap.add_argument("--config", default="p1")
    ap.add_argument("--rounds", type=int, default=3)
    ap.add_argument("--budget", type=float, default=2400)
    ap.add_argument("--cycles", default="Fixed_5_Cycles")
    ap.add_argument("--patience", type=int, default=2)
    ap.add_argument("--plan", default="progressive")
    ap.add_argument("--efl", type=float, default=None, help="锁定 EFFL 目标（默认用起点 EFL）")
    args = ap.parse_args()
    cfg = CONFIGS[args.config]
    log = open(args.prefix + ".log", "w", encoding="utf-8")
    def w_(s):
        line = "[%s] %s" % (time.strftime("%H:%M:%S"), s)
        print(line, flush=True); log.write(line + "\n"); log.flush()

    be = ZosBackend().open()
    try:
        be.load(os.path.abspath(args.zmx))
        s = be.system
        for c in ("SCHOTT",):
            try: s.SystemData.MaterialCatalogs.AddCatalog(c)
            except Exception: pass
        s.UpdateStatus()
        base = measure(be)
        w_("START " + json.dumps(base, ensure_ascii=False))
        vars_used = set_variables(be, cfg)
        w_("variables(%d): %s" % (len(vars_used), ",".join(vars_used)))
        best = base; best_state = capture(be, cfg)
        t0 = time.time()

        if args.plan == "progressive":
            # MTFT 每个操作数要做一次 FFT，太贵（实测单轮 20+ 分钟）。
            # 主力用 RSCE / OPDX / RWCE（几何+波前，便宜且与 MTF 强相关），
            # MTFT 只在最后做少量收尾。
            plan = [
                ("wave", [1,2,3,4,5,6], [],     "basic", "波前(基本变量)"),
                ("wave", [1,2,3,4,5,6], [],     "full",  "波前(全变量)"),
                ("wave", [1,2,3,4,5,6], [],     "full",  "波前(全变量,续)"),
                ("mtf",  [5,6],         [35.0], "full",  "MTF 收尾"),
            ]
        elif args.plan == "waveonly":
            plan = [("wave", [1,2,3,4,5,6], [], "full", "波前续压")]
        elif args.plan == "close":
            plan = [("mtf", [1,2,3,4,5,6], [35.0, 40.0], "full", "收尾@35+40")]
        else:
            plan = [("spot", [1,2,3,4,5,6], [], "basic", "几何")] + \
                   [("mtf", [1,2,3,4,5,6], [35.0], "full", "MTF35"),
                    ("mtf", [1,2,3,4,5,6], [35.0, 40.0], "full", "MTF35+40")]

        for kind, fields, freqs, level, intent in plan:
            freeze_all(be, cfg)
            vars_used = set_variables(be, cfg, level=level)
            w_("  vars[%s]=%d" % (level, len(vars_used)))
            if time.time() - t0 > args.budget:
                w_("budget exhausted before %s" % intent); break
            n = build(be, cfg, kind, fields, freqs)
            freq_ref = freqs[0] if freqs else 35.0
            cur = measure(be)
            best_key = key_for(kind, cur, freq_ref)
            w_("STAGE %s operands=%d merit=%.5f key=%s" % (intent, n, be.merit_value(), best_key))
            stale = 0
            worst_hist = []
            for r in range(1, args.rounds + 1):
                if time.time() - t0 > args.budget: break
                # 自适应权重：找出当前最差视场，给它加权（maximin）
                cur2 = measure(be)
                per = cur2.get("per_field35") or []
                weights = {}
                if per:
                    alive = [(v, i + 1) for i, v in enumerate(per) if v is not None]
                    if alive:
                        alive.sort()
                        for rank, (v, fi) in enumerate(alive[:2]):
                            weights[fi] = 20.0 if rank == 0 else 8.0
                        worst_hist.append([fi for _, fi in alive[:2]])
                n2 = build(be, cfg, kind, fields, freqs, weights,
                           efl_target=(args.efl if args.efl else base.get("efl")))
                w_("  r%d weights=%s operands=%d merit=%.5f" % (
                    r, weights, n2, be.merit_value()))
                before = capture(be, cfg)
                r_t0 = time.time()
                try:
                    be.optimize(cycles=args.cycles, timeout_s=300)
                except Exception as exc:
                    w_("  r%d FAIL %s" % (r, str(exc)[:100])); restore(be, cfg, best_state); break
                dt = time.time() - r_t0
                m = measure(be); bad = sanity(be, cfg)
                k = key_for(kind, m, freq_ref)
                ok = (not bad) and k <= best_key
                w_("  r%d %s %.0fs merit=%.5f key=%s %s%s" % (
                    r, "ACCEPT" if ok else "ROLL", dt, be.merit_value(), k,
                    json.dumps(m, ensure_ascii=False), (" BAD=" + ",".join(bad)) if bad else ""))
                if ok:
                    improved = k < best_key
                    best_key = k; best = m; best_state = capture(be, cfg)
                    stale = 0 if improved else stale + 1
                    freeze_all(be, cfg); be.save(args.prefix + "_best.zmx"); set_variables(be, cfg)
                else:
                    restore(be, cfg, best_state); stale += 1
                if stale >= args.patience:
                    w_("  no improvement, next stage"); break
                if m.get("mtf35") is not None and m["mtf35"] >= 0.33 \
                        and m.get("mtf40") is not None and m["mtf40"] >= 0.33 \
                        and not (m.get("dead") or []):
                    w_("  TARGET REACHED"); break
        restore(be, cfg, best_state)
        final = measure(be)
        w_("FINAL " + json.dumps(final, ensure_ascii=False))
        w_("elapsed %.0fs" % (time.time() - t0))
        freeze_all(be, cfg); be.save(args.prefix + "_best.zmx")
        json.dump({"start": base, "final": final}, open(args.prefix + "_result.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    finally:
        be.close(); log.close()


if __name__ == "__main__":
    main()
