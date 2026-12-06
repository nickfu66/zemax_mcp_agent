"""一键验证。

    python verify.py --quick   # 不连接 Zemax：工具合同 + 离线单测
    python verify.py --live    # 连接本机 Zemax：加载 Cooke + 一阶 + 点列图 + merit
    python verify.py --all
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from zemax_mcp import __version__, dispatch  # noqa: E402
from zemax_mcp.config import environment_report, find_install_dir, pythonnet_status  # noqa: E402
from zemax_mcp.server import run_selftest  # noqa: E402


def quick(with_tests: bool = False) -> int:
    """离线自检：工具契约 + 离线冒烟。

    默认不 spawn pytest：本进程跑过 selftest 后已加载 .NET 运行时，
    再起 pytest 子进程会以 0xE0434352 崩溃（实测）。单测请单独跑
    `python -m pytest tests -q`，或加 --tests 在本进程里跑。
    """
    print(f"\n=== quick (offline) v{__version__} ===")
    code = run_selftest()
    if with_tests:
        print("\n--- pytest (in-process) ---")
        try:
            import pytest
            code = pytest.main(["tests", "-q", "-m", "not live"]) or code
        except ImportError:
            print("未安装 pytest；跳过单测")
    else:
        print("\n提示：单测请单独运行  python -m pytest tests -q")
    return code


def live() -> int:
    print("\n=== live (OpticStudio) ===")
    env = environment_report()
    print(json.dumps({"install_dir": env.get("install_dir"), "version": env.get("version"),
                      "pythonnet": env.get("pythonnet")}, ensure_ascii=False, indent=2))
    if not find_install_dir():
        print("FAIL: 找不到 OpticStudio（ZOSAPI_Interfaces.dll）")
        return 1
    if not pythonnet_status().get("available"):
        print("FAIL: 当前 Python 没有 pythonnet")
        return 1

    failures: list[str] = []

    def check(name: str, params: dict, test) -> dict | None:
        result = dispatch(name, params)
        ok = result.get("ok") and test(result.get("result") or {})
        print(f"  {name:<18} ok={result.get('ok')} check={bool(ok)}")
        if not ok:
            failures.append(f"{name}: {result.get('error') or 'assertion failed'}")
            print(json.dumps(result, ensure_ascii=False, indent=2)[:1200])
        return result.get("result") if result.get("ok") else None

    check("load_design", {"path": "examples/forms/cooke-triplet.zmx"},
          lambda r: r.get("number_of_surfaces") == 8)
    check("first_order", {},
          lambda r: abs(float(r.get("effective_focal_length_mm") or 0) - 50.0) < 0.5)
    check("spot", {}, lambda r: (r.get("max_rms_um") or 0) > 0)
    check("mtf", {"frequency": 50}, lambda r: 0 <= (r.get("min_mtf") or 0) <= 1)
    check("diagnose", {"freq_target": 50},
          lambda r: (r.get("diagnosis") or {}).get("tracing_ok") is True)
    check("diffraction_limit", {"f_number": 5.0, "frequency": 50},
          lambda r: 0 <= (r.get("mtf_ceiling") or -1) <= 1)

    if failures:
        print(f"\nLIVE FAILED ({len(failures)}):")
        for item in failures:
            print("  -", item)
        return 1
    print("\nLIVE OK")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--quick", action="store_true", help="离线：selftest（+ 单测需 --tests）")
    parser.add_argument("--tests", action="store_true", help="在 quick 模式里同时跑 pytest（同进程）")
    parser.add_argument("--live", action="store_true", help="真实 Zemax 冒烟")
    parser.add_argument("--all", action="store_true", help="quick + live")
    args = parser.parse_args(argv)
    if not (args.quick or args.live or args.all):
        args.quick = True
    code = 0
    if args.quick or args.all:
        code = max(code, quick(with_tests=args.tests))
    if args.live or args.all:
        code = max(code, live())
    print(f"\nEXIT {code}")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
