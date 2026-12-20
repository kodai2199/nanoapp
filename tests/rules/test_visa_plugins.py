"""A first-party plugin that depends on PyVISA is left out of the offline builds (M9.1, P9).

`VISA_PLUGINS` is the one list; a new VISA driver missing from it would fail only on CI,
where the environments are built offline.
"""

import re
import tomllib
from pathlib import Path

from core_support.live import PYARROW_PLUGINS, VISA_PLUGINS

PLUGINS = Path(__file__).resolve().parents[2] / "plugins"


def _needs(folder, wanted):
    project = tomllib.loads((folder / "pyproject.toml").read_text(encoding="utf-8"))
    names = [
        re.match(r"[A-Za-z0-9_.-]+", dependency).group().lower()
        for dependency in project["project"].get("dependencies", [])
    ]
    return wanted in names


def test_every_plugin_that_needs_pyvisa_is_a_visa_plugin():
    found = {
        folder.name
        for folder in PLUGINS.iterdir()
        if (folder / "pyproject.toml").exists() and _needs(folder, "pyvisa")
    }
    assert found == VISA_PLUGINS


def test_every_plugin_that_needs_pyarrow_is_left_out_of_the_offline_builds():
    found = {
        folder.name
        for folder in PLUGINS.iterdir()
        if (folder / "pyproject.toml").exists() and _needs(folder, "pyarrow")
    }
    assert found == PYARROW_PLUGINS
