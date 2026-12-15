"""A channel without the limits its kind needs, on the experiment page's Connections: the
row warns and offers "Work without limits…", the 10-second dialog follows, accepting lets the
run start, cancelling keeps it refused, and nothing is written to disk. Real bench, simulated
source meter, short warning."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from tests.bridges_support import (  # noqa: F401
    enter_project,
    gone,
    real_factory,
    until,
    worker_token,
)
from tests.conftest import ShownApp
from tests.harness.keys import Keys
from tests.screens.test_experiment_page_real import make_context
from tests.bridges.test_bridges_run_real import REF

pytest_plugins = ("tests.bridges_support",)
Start = Callable[..., ShownApp]


def open_without_limits(start_app: Start, tmp_path: Path) -> tuple[Keys, Any]:
    """The experiment page open on a bench whose two channels have no limits."""
    from types import SimpleNamespace

    ctx = make_context(tmp_path)
    ctx.live_factory = real_factory(warning_seconds=0.3)
    shown = start_app(context=ctx)
    bridges = shown.bridges
    enter_project(
        SimpleNamespace(
            context=ctx,
            shell=bridges.shell,
            users=bridges.users,
            projects=bridges.projects,
        )  # type: ignore[arg-type]
    )
    bench = bridges.bench
    until(lambda: bench.active and bench.hub.control is not None, what="the bench")
    bench.addInstrument("smu1", "sim-source-meter", "SIM::1")
    until(lambda: bench.todo["code"] == "choose-channel", what="the next step")
    bench.setChannelLabel("smu1", "a", "gate")
    bench.setChannelLabel("smu1", "b", "drain")
    until(
        lambda: any(o["ref"] == REF for o in bridges.experiments.offers),
        what="the experiment",
    )
    bridges.experiments.open(REF)
    keys = Keys(shown)
    keys.wait(lambda: keys.run.experiment.get("ref") == REF, "the page opens")
    keys.wait(lambda: keys.page_shown(), "the page")
    until(lambda: bench.instruments[0]["state"] == "connected", what="connected")
    return keys, ctx


def finish(keys: Keys) -> None:
    """Leave the project and see no worker process left."""
    bench = keys.bridges.bench
    pids = set(bench._life.live.pids())
    keys.bridges.shell.leaveProject()
    until(lambda: not bench.active, what="left")
    assert gone(sorted(pids)), f"workers left: {sorted(pids)}"


def buttons(keys: Keys) -> list[Any]:
    rows = [
        r
        for b in keys.handle("wiresCard.blocks").all()
        for r in b.part("pickRows").all()
    ]
    return [r.part("noLimitsButton") for r in rows if r.part("noLimitsButton").shown()]


def test_the_row_warns_and_work_without_limits_lets_the_run_start(
    start_app: Start,
    tmp_path: Path,
    worker_token: str,  # noqa: F811
) -> None:
    keys, ctx = open_without_limits(start_app, tmp_path)
    run = keys.run
    keys.wait(lambda: run.blocker.get("code") == "no-limits", "the refusal")
    assert not run.canStart
    assert len(buttons(keys)) == 2
    while buttons(keys):
        keys.shown.click(buttons(keys)[0].item())
        keys.wait(lambda: keys.handle("form.noLimitsDialog").shown(), "the dialog")
        keys.wait(
            lambda: keys.reading("form.noLimitsDialog.confirmButton", "enabled"),
            "the warning over",
        )
        keys.shown.click(keys.handle("form.noLimitsDialog.confirmButton").item())
        keys.wait(lambda: not keys.handle("form.noLimitsDialog").shown(), "closed")
    keys.wait(lambda: run.canStart, "Start allowed")
    # the acceptance is the bench's for this session: nothing of it is on disk
    for found in (tmp_path / "data").rglob("*"):
        if found.is_file() and found.suffix in (".toml", ".json"):
            assert "accept" not in found.read_text(errors="ignore").lower()
    finish(keys)


def test_cancelling_the_warning_keeps_the_run_refused(
    start_app: Start,
    tmp_path: Path,
    worker_token: str,  # noqa: F811
) -> None:
    keys, ctx = open_without_limits(start_app, tmp_path)
    run = keys.run
    keys.wait(lambda: run.blocker.get("code") == "no-limits", "the refusal")
    keys.shown.click(buttons(keys)[0].item())
    keys.wait(lambda: keys.handle("form.noLimitsDialog").shown(), "the dialog")
    assert not keys.reading("form.noLimitsDialog.confirmButton", "enabled")
    keys.shown.click(keys.handle("form.noLimitsDialog.confirmButton").item())
    assert run.blocker.get("code") == "no-limits"
    keys.key(keys_escape())
    keys.wait(lambda: not keys.handle("form.noLimitsDialog").shown(), "closed")
    assert run.blocker.get("code") == "no-limits" and not run.canStart
    assert len(buttons(keys)) == 2
    finish(keys)


def keys_escape() -> Any:
    from PySide6.QtCore import Qt

    return Qt.Key.Key_Escape


def test_reopening_the_project_forgets_the_acceptance(
    start_app: Start,
    tmp_path: Path,
    worker_token: str,  # noqa: F811
) -> None:
    keys, ctx = open_without_limits(start_app, tmp_path)
    bench, shell = keys.bridges.bench, keys.bridges.shell
    for channel in ("smu1:a", "smu1:b"):
        bench.warn(channel)
    until(
        lambda: all(v["remaining"] == 0 for v in bench.noLimits.values()), what="over"
    )
    for channel in ("smu1:a", "smu1:b"):
        bench.acceptNoLimits(channel)
    until(lambda: all(v["accepted"] for v in bench.noLimits.values()), what="accepted")
    keys.wait(lambda: keys.run.canStart, "Start allowed")
    path = shell.project
    finish(keys)
    assert shell.chooseProject(path)
    until(lambda: bench.active and bench.hub.control is not None, what="the bench")
    keys.bridges.experiments.open(REF)
    until(
        lambda: any(o["ref"] == REF for o in keys.bridges.experiments.offers),
        what="the experiment",
    )
    keys.bridges.experiments.open(REF)
    keys.wait(lambda: keys.run.experiment.get("ref") == REF, "the page opens")
    keys.wait(lambda: keys.run.blocker.get("code") == "no-limits", "refused again")
    assert not keys.run.canStart and len(buttons(keys)) == 2
    finish(keys)


def test_a_channel_with_limits_shows_them_read_only_under_its_box(
    start_app: Start,
    tmp_path: Path,
    worker_token: str,  # noqa: F811
) -> None:
    keys, ctx = open_without_limits(start_app, tmp_path)
    bench = keys.bridges.bench
    bench.setChannelLimit("smu1", "a", "max_voltage", "1")

    def lines() -> list[str]:
        rows = [
            r
            for b in keys.handle("wiresCard.blocks").all()
            for r in b.part("pickRows").all()
        ]
        return [
            str(r.part("limitsLine").property("text"))
            for r in rows
            if r.part("limitsLine").shown()
        ]

    keys.wait(lambda: lines() == ["Maximum voltage 1 V"], "the limits line")
    finish(keys)
