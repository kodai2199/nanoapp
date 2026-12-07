"""The core's analyses test helpers (plugins made of manifest blocks, stored runs), loaded by path."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from typing import Any

CORE_TESTS = (
    Path(__file__).resolve().parent.parent / "packages" / "nanoapp-core" / "tests"
)


def _load() -> Any:
    name = "analyses_support"
    if name not in sys.modules:
        spec = importlib.util.spec_from_file_location(
            name, CORE_TESTS / "analyses_support.py"
        )
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
    return sys.modules[name]


support = _load()
