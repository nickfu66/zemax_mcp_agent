"""运行环境探测：OpticStudio 安装路径、版本、pythonnet 可用性。

不写死任何一台机器；优先级：
1. 环境变量 ``ZEMAX_INSTALL_DIR``
2. ``data/config.json`` 的 ``install_dir``（用户可改）
3. 常见安装路径（Program Files / ANSYS 组合安装）
"""
from __future__ import annotations

import glob
import json
import os
import platform
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
CANDIDATES_DIR = PROJECT_ROOT / "candidates"
CASES_DIR = PROJECT_ROOT / "cases"


def case_dir(task: str, *parts: str) -> Path:
    """``cases/<task>/<parts...>`` 的统一拼装点。

    brief / ledger / recipes 都往案例目录写文件；路径规则只在这里定义一次。
    """
    return CASES_DIR.joinpath(str(task), *parts)


def _load_config() -> dict:
    path = DATA_DIR / "config.json"
    if path.is_file():
        try:
            with path.open(encoding="utf-8") as fh:
                return json.load(fh)
        except Exception:
            return {}
    return {}


def find_install_dir() -> str | None:
    """返回包含 ZOSAPI_Interfaces.dll 的目录。"""
    env = os.environ.get("ZEMAX_INSTALL_DIR")
    if env and (Path(env) / "ZOSAPI_Interfaces.dll").is_file():
        return str(Path(env))

    cfg = _load_config().get("install_dir")
    if cfg and (Path(cfg) / "ZOSAPI_Interfaces.dll").is_file():
        return str(Path(cfg))

    patterns = [
        r"C:\Program Files\Zemax OpticStudio",
        r"C:\Program Files\ANSYS Inc\*\OpticsBuilder\Zemax",
        r"C:\Program Files\ANSYS Inc\*\OpticStudio",
        r"C:\Program Files\Zemax\OpticStudio*",
        r"C:\Program Files\Zemax\*",
        r"C:\Program Files (x86)\Zemax\*",
        r"/opt/Zemax/OpticStudio",
        r"/Applications/Zemax OpticStudio.app/Contents/MacOS",
    ]
    for pattern in patterns:
        for candidate in sorted(glob.glob(pattern), reverse=True):
            if (Path(candidate) / "ZOSAPI_Interfaces.dll").is_file():
                return candidate
    return None


def _exe_version(path: Path) -> str | None:
    """读 Windows PE 的 VS_FIXEDFILEINFO；失败返回 None。"""
    if os.name != "nt" or not path.is_file():
        return None
    try:
        import ctypes
        from ctypes import wintypes

        size = ctypes.windll.version.GetFileVersionInfoSizeW(str(path), None)
        if not size:
            return None
        buffer = ctypes.create_string_buffer(size)
        if not ctypes.windll.version.GetFileVersionInfoW(str(path), 0, size, buffer):
            return None
        pointer = ctypes.c_void_p()
        length = wintypes.UINT()
        if not ctypes.windll.version.VerQueryValueW(
                buffer, "\\", ctypes.byref(pointer), ctypes.byref(length)):
            return None

        class VS_FIXEDFILEINFO(ctypes.Structure):
            _fields_ = [
                ("dwSignature", wintypes.DWORD),
                ("dwStrucVersion", wintypes.DWORD),
                ("dwFileVersionMS", wintypes.DWORD),
                ("dwFileVersionLS", wintypes.DWORD),
                ("dwProductVersionMS", wintypes.DWORD),
                ("dwProductVersionLS", wintypes.DWORD),
                ("dwFileFlagsMask", wintypes.DWORD),
                ("dwFileFlags", wintypes.DWORD),
                ("dwFileOS", wintypes.DWORD),
                ("dwFileType", wintypes.DWORD),
                ("dwFileSubtype", wintypes.DWORD),
                ("dwFileDateMS", wintypes.DWORD),
                ("dwFileDateLS", wintypes.DWORD),
            ]

        info = ctypes.cast(pointer, ctypes.POINTER(VS_FIXEDFILEINFO)).contents
        ms, ls = info.dwProductVersionMS, info.dwProductVersionLS
        return f"{ms >> 16}.{ms & 0xFFFF}.{ls >> 16}.{ls & 0xFFFF}"
    except Exception:
        return None


def detect_version(install_dir: str | None = None) -> dict:
    """尽量读出可读版本信息；读不到就给 None（不猜）。"""
    install_dir = install_dir or find_install_dir()
    if not install_dir:
        return {"install_dir": None, "product_version": None, "source": "not_found"}
    exe = Path(install_dir) / "OpticStudio.exe"
    version = _exe_version(exe)
    source = "file_version" if version else None
    if version is None:
        # 目录名里常带年份，例如 "Zemax OpticStudio 2024 R1"
        name = Path(install_dir).name
        if any(ch.isdigit() for ch in name):
            version = name
            source = "directory_name"
    return {"install_dir": install_dir, "product_version": version, "source": source}


def pythonnet_status() -> dict:
    try:
        import pythonnet  # noqa: F401
        import clr  # noqa: F401
        return {"available": True}
    except Exception as exc:  # noqa: BLE001
        return {"available": False, "error": f"{type(exc).__name__}: {exc}"}


def environment_report() -> dict:
    install = find_install_dir()
    version = detect_version(install)
    return {
        "os": platform.platform(),
        "python": platform.python_version(),
        "python_executable": os.sys.executable,
        "install_dir": install,
        "version": version.get("product_version"),
        "version_source": version.get("source"),
        "pythonnet": pythonnet_status(),
        "project_root": str(PROJECT_ROOT),
    }
