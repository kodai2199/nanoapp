"""The Run bridge checks the form again when the instruments really changes, not when it only says the same again."""

import pytest

from tests.bridges_support import until
from tests.run_support import RunSet, open_project

pytest_plugins = ("tests.bridges_support", "tests.run_support")

REF = "plug:mod:exp"


def row(channel: str = "smu1:a") -> dict[str, str]:
    return {
        "name": "gate",
        "role": "gate",
        "channel": channel,
        "kindLabel": "Source meter",
    }


def show(rs: RunSet, monkeypatch: pytest.MonkeyPatch, *rows: dict[str, str]) -> None:
    """The channels the connections bridge offers change, and it says so."""
    monkeypatch.setattr(rs.connections, "rows", lambda: list(rows))
    rs.connections.rolesChanged.emit()


def quiet(rs: RunSet) -> None:
    until(
        lambda: (
            not rs.run.launching("check")
            and not rs.run._check.check_timer.isActive()
            and not rs.run._check.slow_timer.isActive()
        ),
        what="the checks done",
    )


def test_a_set_of_instruments_that_says_the_same_does_not_check_the_form_again_but_a_rebound_role_does(
    run_set: RunSet, monkeypatch: pytest.MonkeyPatch
) -> None:
    control = open_project(run_set)
    run_set.experiments.open(REF)
    until(lambda: run_set.run.folderName, what="the first check")
    show(run_set, monkeypatch, row())
    quiet(run_set)
    checks, folder = len(control.called("check")), run_set.run.folderName
    for _ in range(5):
        show(run_set, monkeypatch, row())  # the same channels again
        run_set.base.instruments.instrumentsChanged.emit()
        quiet(run_set)
    assert len(control.called("check")) == checks
    assert run_set.run.folderName == folder
    show(run_set, monkeypatch, row("smu1:b"))
    until(lambda: len(control.called("check")) > checks, what="the re-check")
