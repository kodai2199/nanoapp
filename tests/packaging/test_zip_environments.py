"""The environments the release zip ships: they stay relocatable while the app's own code fills them."""

import os
import subprocess
import sys
from pathlib import Path

import pytest
from core_support.envs import make_thing, needs_uv
from nanoapp import _shipped
from nanoapp_core import environments

from scripts import build_zip


@needs_uv
def test_a_shipped_environment_is_filled_not_made_anew(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    thing = make_thing(tmp_path, "thing", "1.0.0")
    folder = tmp_path / "plugins" / "plug"
    folder.mkdir(parents=True)
    (folder / "pyproject.toml").write_text(
        '[project]\nname = "plug"\nversion = "0.1.0"\nrequires-python = ">=3.11"\n'
        'dependencies = ["thing"]\n[tool.uv]\npackage = false\n'
        f'[tool.uv.sources]\nthing = {{ path = "{thing.as_posix()}" }}\n',
        encoding="utf-8",
    )
    monkeypatch.setenv("UV_OFFLINE", "1")
    uv = environments.find_uv()
    subprocess.run([uv, "lock"], cwd=folder, check=True, capture_output=True)
    monkeypatch.setattr(environments, "_outside", [])
    monkeypatch.setattr(_shipped, "shipped_plugins", lambda: folder.parent)
    monkeypatch.setattr(_shipped, "envs_folder", lambda: tmp_path / "envs")
    monkeypatch.setattr(sys, "argv", ["envs", os.fspath(uv), sys.executable])
    exec(compile(build_zip._ENVS_SCRIPT, "envs", "exec"), {})
    config = environments.env_path(folder) / "pyvenv.cfg"
    assert "relocatable = true" in config.read_text(encoding="utf-8")
