"""connect_and_load.py - 连接 OpticStudio 并加载镜头副本。

用法:
    python skills/recipes/connect_and_load.py <源.zmx> [工作副本.zmx]

做什么:
    1. 把源文件复制成工作副本（绝不改原件）。
    2. 连接 OpticStudio（pythonnet + netfx）。
    3. 打印面数、光阑、孔径、视场、波长、玻璃面数。

前置:
    Windows + OpticStudio + pythonnet；完整权限终端（沙箱会拦 pythonnet）。
"""
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
os.environ.setdefault("PYTHONNET_RUNTIME", "netfx")  # 必须在 import clr 之前

from zemax_mcp.backends.zos import ZosBackend


def main(src, work=None):
    work = work or os.path.join(os.path.dirname(os.path.abspath(src)), "work_copy.zmx")
    if not os.path.isabs(work):
        work = os.path.abspath(work)
    shutil.copy2(src, work)          # 保留时间戳的复制
    print("work copy:", work)

    be = ZosBackend().open()         # 连接 + 校验许可
    try:
        be.load(work)
        info = be.describe()
        print("surfaces      :", info["number_of_surfaces"])
        print("stop surface  :", info["stop_surface"])
        print("aperture      :", info["aperture"])
        print("fields        :", [(f["y"], f["weight"]) for f in info["fields"]])
        print("wavelengths   :", [(x["wavelength_um"], x["weight"]) for x in info["wavelengths"]])
        print("glass surfaces:", info["surface_count_glass"])
        fo = be.first_order()
        print("EFL / F# / BFL:", fo.get("effective_focal_length_mm"),
              fo.get("f_number"), fo.get("back_focal_length_mm"))
    finally:
        be.close()                   # 一定要关，否则实例泄漏
    return 0


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        raise SystemExit(2)
    raise SystemExit(main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None))
