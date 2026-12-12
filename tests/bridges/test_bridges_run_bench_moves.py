"""The Run bridge checks the form again when the bench really changes, not on each reading."""

import itertools
from dataclasses import replace

import pytest

from nanoapp_core.live.views import (
    Choice,
    LimitView,
    ReadingView,
    RoleView,
    SettingView,
)

from tests.bridges_support import until
from tests.run_support import RunSet, open_project

pytest_plugins = ("tests.bridges_support", "tests.run_support")

REF = "plug:mod:exp"


def role(channel: str = "smu1:a", value: float = 0.0, at: float = 1.0) -> RoleView:
    return RoleView(
        name="gate",
        kind="SourceMeter",
        needed_by=(),
        channel=channel,
        choices=(
            Choice("smu1:a", "smu1", "a", None),
            Choice("smu1:b", "smu1", "b", None),
        ),
        missing=None,
        limits=(LimitView("max_voltage", "V", 10.0),),
        limits_state="set",
        accepted=False,
        warning_remaining=None,
        readings=(ReadingView("voltage", "V", value, at),),
        setting=SettingView("voltage", "V"),
        can_set=True,
        cannot_set_why=None,
        walk=None,
        output=None,
    )


def show(rs: RunSet, *roles: RoleView) -> None:
    """The bench's view changes, the core says so, and the bridge has taken it in."""
    live = rs.live.live
    live.current = replace(live.current, roles=tuple(roles))
    live.fire("roles")
    until(lambda: _is(rs, roles), what="the roles")


def _is(rs: RunSet, roles: tuple[RoleView, ...]) -> bool:
    return [r["channel"] for r in rs.base.bench.roles] == [
        r.channel for r in roles
    ] and [r["readings"][0]["value"] for r in rs.base.bench.roles] == [
        f"{r.readings[0].value:.3f}" for r in roles
    ]


def quiet(rs: RunSet) -> None:
    until(
        lambda: (
            not rs.run.launching("check")
            and not rs.run._check.check_timer.isActive()
            and not rs.run._check.slow_timer.isActive()
        ),
        what="the checks done",
    )


def test_readings_do_not_check_the_form_again_but_a_rebound_role_does(
    run_set: RunSet,
) -> None:
    control = open_project(run_set)
    run_set.experiments.open(REF)
    until(lambda: run_set.run.folderName, what="the first check")
    show(run_set, role())
    quiet(run_set)
    checks, folder = len(control.called("check")), run_set.run.folderName
    for number in range(1, 6):
        show(run_set, role(value=number * 0.1, at=1.0 + number))
        quiet(run_set)
    assert len(control.called("check")) == checks
    assert run_set.run.folderName == folder
    show(run_set, role(channel="smu1:b", value=0.5, at=9.0))
    until(lambda: len(control.called("check")) > checks, what="the re-check")


def test_an_idle_forms_folder_name_changes_with_its_inputs_not_with_the_bench(
    run_set: RunSet, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The name has the time in it: each check of the core makes a new one, and a bench event
    alone (a re-check, the form as it was) must not show it."""
    control = open_project(run_set)
    made = itertools.count(1)
    monkeypatch.setattr(
        control, "folder_name", lambda request: f"{request.name}-{next(made)}"
    )
    run_set.experiments.open(REF)
    until(lambda: run_set.run.folderName, what="the first check")
    show(run_set, role())
    quiet(run_set)
    folder, checks = run_set.run.folderName, len(control.called("check"))
    show(run_set, role(channel="smu1:b", value=0.5, at=9.0))
    until(lambda: len(control.called("check")) > checks, what="the re-check")
    quiet(run_set)
    assert next(made) > 2, "the core made a new name at the re-check"
    assert run_set.run.folderName == folder
    run_set.run.setName("typed")
    until(lambda: run_set.run.folderName.startswith("typed-"), what="the new inputs")
