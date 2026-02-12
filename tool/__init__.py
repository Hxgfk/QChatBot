#encoding=utf-8
"""
High-level package initializer for the tool runtime.

This file wires together the three provided modules and exposes
a stable, easy-to-import surface:

- Tools / construct_* helpers (from base.py)
- ToolConstructor / Executors / ChatContext (from executors.py)
- decode_processors & BuiltinProcessors (from resoponse_processors.py)

It also sets up **compatibility aliases** so that absolute imports like
`from executors import ToolConstructor` continue to work even when this
code is installed as a package (not run as loose scripts).
"""

from __future__ import annotations

import sys as _sys

# --- Ensure absolute-import compatibility for in-package modules ---
# (executors.py imports `resoponse_processors` by absolute name)
from . import resoponse_processors as _rp  # type: ignore
_sys.modules.setdefault("resoponse_processors", _rp)

# (base.py imports `executors` by absolute name)
from . import executors as _exec  # type: ignore
_sys.modules.setdefault("executors", _exec)

# (optional: if user code imports base by absolute name)
from . import base as _base_mod  # type: ignore
_sys.modules.setdefault("base", _base_mod)

# --- Re-export primary APIs ---
from .executors import (  # noqa: E402
    ToolConstructor,
    ChatContext,
    WebAPIToolExecutor,
    PyImplToolExecutor,
)

# Keep original (typo) spelling but also offer a nice alias.
from .resoponse_processors import (  # noqa: E402
    decode_procesors as decode_processors,
    BuiltinProcessors,
)

from .base import (  # noqa: E402
    Tools,
    construct_api_tool,
    construct_pyimpl_tool,
)

__all__ = [
    # base
    "Tools",
    "construct_api_tool",
    "construct_pyimpl_tool",
    # executors
    "ToolConstructor",
    "ChatContext",
    "WebAPIToolExecutor",
    "PyImplToolExecutor",
    # processors
    "decode_processors",
    "BuiltinProcessors",
]

__version__ = "0.1.0"


def load_tools(tool_defs: list) -> Tools:
    """Convenience: create a `Tools` container and load tool definitions.

    Example:
        t = load_tools([
            {"name": "BiliSearch", "type": "pyimpl", ...},
        ])
        result = t.exec("BiliSearch", {"keyword": "stm32"}, ctx)
    """
    t = Tools()
    t.load(tool_defs)
    return t
