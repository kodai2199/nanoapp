"""A run recorded before columns had labels takes them from the plugin that made it, now: the
open run, the compared runs, and the helper they share. A label in the record still wins."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from nanoapp.bridges.compare import Compare
from tests.bridges_support import until
from tests.harness.compare import compare_run
from tests.runs_support import Rig, record_of, rig  # noqa: F401 (fixture)

pytest_plugins = ("tests.bridges_support",)

ROOT = Path(__file__).resolve().parents[2]
# The first-party transfer curve: its manifest labels `vg` "V_g" and `ig` "i_g", not `i`.
ENTRY = "fet-sweeps:fet_sweeps:transfer_curve"


def test_an_old_run_opened_in_the_runs_screen_is_named_from_the_manifest(
    rig: Callable[..., Rig],  # noqa: F811
) -> None:
    project = rig()
    project.bridges.context.app_root = ROOT
    folder = project.real("old", points=3, entry=ENTRY, plots=(("vg", "i"),))
    project.reload()
    assert project.open(folder) == []
    (plot,) = project.runs.plots
    assert plot["titleLabels"] == {
        "x": "V_g",
        "ys": ["i"],
    }  # `i` is not in the manifest


@pytest.fixture
def compare(rig: Callable[..., Rig]) -> Iterator[tuple[Compare, Rig]]:  # noqa: F811
    one = rig()
    one.bridges.context.app_root = ROOT
    bridge = Compare(one.bridges.context, one.bridges.shell)
    yield bridge, one
    bridge.shutdown()
    bridge.release()


def test_old_runs_compared_are_named_from_the_manifest_and_the_record_wins(
    compare: tuple[Compare, Rig],
) -> None:
    bridge, one = compare
    done: list[tuple] = []
    bridge.done.connect(lambda *a: done.append(a))
    # `compare_run` records a label for `vg` only; the manifest has `ig` as "Ig".
    bridge.open(
        [
            str(compare_run(one.project / "a", "A", entry=ENTRY)),
            str(compare_run(one.project / "b", "B", entry=ENTRY)),
        ]
    )
    until(lambda: any(d[0] == "compare" for d in done), what="the comparison")
    plot = bridge.plots[1]
    assert plot["titleLabels"] == {"x": "Gate voltage", "ys": ["i_g"]}
