"""A reason that Start is off goes on the card that holds it (M8.2 C23): a wrong value turns the
Set up the run tag red (the value's own message, or how many values to fix), a reason about the
connections turns the Connections tag red with its way out beside it. The red line under Start
stays only for a reason no card holds (a run going elsewhere, the plugin being prepared). A tag
goes back to its yellow or green state as soon as the reason is gone."""

from __future__ import annotations

from typing import Any

import pytest
from nanoapp_sdk.problem import Problem
from tools.fakes import run as run_fake

from tests.harness.experiments import Make
from tests.harness.page import FORM, PageScreen, open_page, open_run, ready_other
from tests.screens.test_experiment_page import LISTED
from tests.screens.test_experiment_page_belongs import other_page
from tests.bridges_support import until

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.instruments",
    "tests.harness.experiments",
)

WRONG: dict[str, Problem] = {}  # what the fake check finds wrong, by field
BLOCKED: list[Problem] = []  # what the fake check blocks Start with


@pytest.fixture(autouse=True)
def wrong_values(monkeypatch: pytest.MonkeyPatch) -> None:
    WRONG.clear()
    BLOCKED.clear()
    original = run_fake.StillControl.check

    def check(self: Any, request: Any) -> Any:
        values, problems, blockers = original(self, request)
        return values, {**problems, **WRONG}, [*blockers, *BLOCKED]

    monkeypatch.setattr(run_fake.StillControl, "check", check)


def opened(make: Make) -> PageScreen:
    return open_page(make(LISTED, real_open=True), FORM.ref)


def settle_check(page: PageScreen, wrong: bool) -> None:
    """The form is checked again (the fake's answer changed): wait for the new answer."""
    page.run.defaults()
    until(lambda: bool(page.run.problems) == wrong, what="the new check")
    page.screen.settle()


def tag(page: PageScreen, card: str) -> tuple[str, str]:
    handle = page.visible(f"form.{card}.readyTag")
    return str(handle.property("text")), str(handle.property("tone"))


def test_a_wrong_value_turns_the_set_up_tag_red_with_its_message(
    experiments_screen: Make,
) -> None:
    page = opened(experiments_screen)
    assert tag(page, "setup") == ("✓ Ready", "success")
    WRONG["vds"] = Problem("not-a-number", {})
    settle_check(page, True)
    assert tag(page, "setup") == ("not a number", "danger")
    assert page.present("header.startLineRow") == []
    assert page.present("header.startLine") == []
    assert not page.visible("form.startButton").property("enabled")
    assert page.parameter_texts("errorLine") == [
        "not a number"
    ]  # the field keeps its own
    assert not page.handle(
        "form.connections.readyTag"
    ).shown()  # folded, nothing wrong there
    WRONG.clear()
    settle_check(page, False)
    assert tag(page, "setup") == ("✓ Ready", "success")


def test_two_wrong_values_say_how_many_to_fix_and_fixing_them_goes_back_to_yellow(
    experiments_screen: Make,
) -> None:
    page = open_page(
        experiments_screen(LISTED, real_open=True), FORM.ref, confirm=False
    )
    WRONG["vds"] = Problem("not-a-number", {})
    WRONG["n"] = Problem("not-an-integer", {})
    settle_check(page, True)
    assert tag(page, "setup") == ("2 values to fix", "danger")
    assert page.present("header.startLine") == []
    WRONG.pop("n")
    settle_check(page, True)
    assert tag(page, "setup") == ("not a number", "danger")
    WRONG.clear()
    settle_check(page, False)
    # not confirmed: the tag is back to its C21 state, yellow
    assert tag(page, "setup") == ("Confirm the connections first", "warning")


def test_a_reason_about_the_connections_turns_that_tag_red_with_its_way_out(
    experiments_screen: Make,
) -> None:
    page = opened(experiments_screen)
    BLOCKED.append(Problem("no-limits", {"role": "gate"}))
    settle_check(page, False)
    until(lambda: page.run.blocker.get("code") == "no-limits", what="the blocker")
    page.screen.settle()
    text, tone = tag(page, "connections")
    assert tone == "danger" and text != ""
    assert page.says("form.connections.reasonButton") == "Go to the instruments"
    assert page.present("header.startLineRow") == []
    assert tag(page, "setup") == ("✓ Ready", "success")  # the form itself is fine
    BLOCKED.clear()
    settle_check(page, False)
    until(lambda: page.run.blocker == {}, what="no blocker")
    page.screen.settle()
    assert page.present("form.connections.reasonButton") == []
    assert not page.handle("form.connections.readyTag").shown()  # folded again: no tag


def test_the_way_out_beside_the_tag_goes_to_the_instruments(
    experiments_screen: Make,
) -> None:
    page = opened(experiments_screen)
    BLOCKED.append(Problem("no-limits", {"role": "gate"}))
    settle_check(page, False)
    until(lambda: page.run.blocker.get("code") == "no-limits", what="the blocker")
    page.screen.settle()
    page.screen.click(page.visible("form.connections.reasonButton"))
    page.screen.shown.wait_until(
        lambda: page.screen.section() == "instruments", "the instruments"
    )


def test_while_a_run_goes_elsewhere_the_forms_own_reason_is_a_tag_not_a_line(
    experiments_screen: Make,
) -> None:
    other = other_page(open_run(experiments_screen, "running"))
    other.screen.shown.settle()
    assert other.run.blocker["code"] == "run-active"
    assert other.run.ownBlocker["code"] == "missing-role"
    assert other.present("header.startLine") == []
    assert tag(other, "connections")[1] == "danger"


def test_a_run_going_elsewhere_is_not_a_reason_of_any_card(
    experiments_screen: Make,
) -> None:
    running = open_run(experiments_screen, "running")
    ready_other(running)
    other = other_page(running)
    other.screen.shown.settle()
    assert other.run.ownBlocker == {}
    assert other.present("header.startLineRow") == []
    assert other.present("form.connections.reasonButton") == []
    assert not other.handle("form.connections.readyTag").shown() or (
        tag(other, "connections")[1] != "danger"
    )
