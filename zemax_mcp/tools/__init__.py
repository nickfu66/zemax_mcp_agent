"""工具注册表。导入本包即注册全部工具。"""
from __future__ import annotations

from .registry import TOOLS, dispatch, listing, schema, tool  # noqa: F401
from . import session  # noqa: F401,E402
from . import brief  # noqa: F401,E402
from . import edit  # noqa: F401,E402
from . import merit  # noqa: F401,E402
from . import merit_check  # noqa: F401,E402
from . import recipes  # noqa: F401,E402
from . import variables  # noqa: F401,E402
from . import measure  # noqa: F401,E402
from . import optimize  # noqa: F401,E402
from . import ledger  # noqa: F401,E402
from . import structure  # noqa: F401,E402
from . import scan  # noqa: F401,E402
from . import diff  # noqa: F401,E402
from . import diagnose  # noqa: F401,E402

__all__ = ["TOOLS", "dispatch", "listing", "schema", "tool"]
