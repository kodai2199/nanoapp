"""The bridges say how a build goes while it runs (R12): by plugin, in the order uv said it."""

from __future__ import annotations

import stat
import sys
import threading
from pathlib import Path
from typing import Any

import pytest
from nanoapp_core import environments
from nanoapp_core.uvprogress import Progress

from tests.bridges_support import until
from tests.plugins_support import PluginsSet, make_plugin
from tests.run_support import RunSet, open_project

pytest_plugins = ("tests.bridges_support", "tests.run_support", "tests.plugins_support")

posix_only = pytest.mark.skipif(sys.platform == "win32", reason="needs a shell script")


def test_the_experiments_bridge_follows_a_build_and_forgets_it_at_the_end(
    run_set: RunSet, monkeypatch: pytest.MonkeyPatch
) -> None:
    first, second = threading.Event(), threading.Event()

    def ensure(plugin: str, folder: Path, *, progress: Any = None, **more: Any) -> None:
        progress(Progress("resolving"))
        assert first.wait(20)
        progress(Progress("downloading", "numpy", "12.3MiB", 1, 4))
        assert second.wait(20)

    monkeypatch.setattr(environments, "ensure", ensure)
    open_project(run_set)
    bridge = run_set.experiments
    seen: list[dict[str, Any]] = []
    bridge.prepareProgressChanged.connect(
        lambda: seen.append(dict(bridge.prepareProgress.get("plug", {})))
    )
    bridge.prepare("plug:mod:exp")
    until(
        lambda: bridge.prepareProgress.get("plug", {}).get("step") == "resolving",
        what="resolving",
    )
    assert bridge.prepareProgress["plug"]["fraction"] == -1
    first.set()
    until(
        lambda: bridge.prepareProgress.get("plug", {}).get("step") == "downloading",
        what="downloading",
    )
    assert bridge.prepareProgress["plug"] == {
        "step": "downloading",
        "name": "numpy",
        "size": "12.3MiB",
        "done": 1,
        "total": 4,
        "fraction": 0.25,
    }
    second.set()
    until(lambda: not bridge.offers[0]["preparing"], what="the end")
    until(lambda: bridge.prepareProgress == {}, what="the progress to go")
    assert [one.get("step") for one in seen[:2]] == ["resolving", "downloading"]


@posix_only
def test_the_plugins_bridge_sees_a_slow_uv_step_by_step(
    plugins_set: PluginsSet, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ps = plugins_set
    make_plugin(ps.shipped / "alpha", "alpha")
    ps.plugins.refresh()
    path = ps.item("alpha")["path"]
    gate = tmp_path / "gate"
    uv = tmp_path / "fake-uv"
    uv.write_text(
        f"""#!/bin/sh
mkdir -p .venv
w() {{ n=0; while [ ! -e "{gate}$1" ] && [ $n -lt 1000 ]; do sleep 0.02; n=$((n+1)); done; }}
echo "Resolved 5 packages in 3ms" >&2; w 1
echo "Downloading numpy (12.3MiB)" >&2; w 2
echo " Downloaded numpy" >&2
echo "Prepared 4 packages in 1s" >&2; w 3
echo "Installed 4 packages in 20ms" >&2
""",
        encoding="utf-8",
    )
    uv.chmod(uv.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setattr(environments, "find_uv", lambda: str(uv))
    monkeypatch.setattr(environments, "_interpreter", lambda target: target / "python")
    monkeypatch.setattr(environments, "is_current", lambda folder: False)

    def line() -> dict[str, Any]:
        return ps.plugins.prepareProgress.get(path, {})

    ps.plugins.prepare(path)
    assert ps.item("alpha")["env"] == "preparing"
    until(lambda: line().get("step") == "fetching", what="fetching")
    Path(f"{gate}1").write_text("")
    until(lambda: line().get("step") == "downloading", what="downloading")
    assert (line()["name"], line()["size"], line()["fraction"]) == (
        "numpy",
        "12.3MiB",
        0.0,
    )
    Path(f"{gate}2").write_text("")
    until(lambda: line().get("step") == "installing", what="installing")
    assert line()["done"] == 4
    Path(f"{gate}3").write_text("")
    ps.settle()
    assert ps.plugins.prepareProgress == {}
