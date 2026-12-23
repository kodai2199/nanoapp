"""The finder's commands for runs and the queue, and the status line's hints (M6 step 9, part
E, pieces 4 and 5). A command exists only while it can act, and reaches the bridge's own slot."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import Qt

from tools.fakes import run as run_fake
from nanoapp.bridges import run as run_module
from tests.runs_support import runs_module
from nanoapp_core.plotmodel import say
from nanoapp_sdk.problem import Problem
from tests.bridges_support import until
from tests.harness.page import go, open_page, open_run
from tests.harness.screen import ctrl_cap
from tests.harness.runs import Make as RunsMake
from tests.runs_support import make_record_run, stamp
from tests.screens.test_experiment_page_belongs import other_page
from tests.screens.test_experiment_page_queue import core_says
from tests.screens.test_instruments_screen_drivers import (
    TOKEN,
    check_packed,
    hint_boxes,
)
from tests.harness.experiments import ExperimentsScreen, Make

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.experiments",
    "tests.harness.runs",
    "tests.runs_support",
)

WORDS = ("Start", "Open", "Stop", "Pause", "Resume", "queue", "Export")


def commands(screen: ExperimentsScreen) -> list[str]:
    """Every run command the finder knows now, as the person reads it."""
    finder = screen.shown.bridges.finder
    titles: list[str] = []
    for word in WORDS:
        for entry in finder.find(word):
            if entry["kind"] == "command" and entry["title"] not in titles:
                titles.append(entry["title"])
    return titles


def names(screen: ExperimentsScreen) -> tuple[str, str, str]:
    """The fake's three offers: one that can start, one blocked, one unreadable."""
    offers = screen.seams.scene.offers
    first, second, third = (say(offer.name, "en") for offer in offers[:3])
    return first, second, third


def choose(screen: ExperimentsScreen, title: str) -> None:
    """Ctrl+F, the words, Enter: as a person picks a command."""
    screen.ctrl(Qt.Key.Key_F)
    screen.open_at("shell.finder")
    screen.shown.type(title)
    screen.key(Qt.Key.Key_Return)


def calls(screen: ExperimentsScreen, name: str) -> list[tuple[Any, ...]]:
    return [c for c in screen.seams.controls[-1].calls if c[0] == name]


def queue_calls(screen: ExperimentsScreen, name: str) -> list[tuple[Any, ...]]:
    return [c for c in screen.seams.queues[-1].calls if c[0] == name]


def test_with_no_experiment_open_it_offers_to_start_and_open_each_one(
    experiments_screen: Make,
) -> None:
    screen = experiments_screen(state="list")
    ready, blocked, unreadable = names(screen)
    assert commands(screen) == [
        f"Start {ready}",
        f"Open {ready}",
        f"Open {blocked}",
    ]
    assert unreadable not in " ".join(commands(screen))


def test_another_experiments_page_offers_no_export_of_the_last_run(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "done")
    other = other_page(page)
    other.screen.shown.settle()
    assert not page.run.runShown
    assert not {"Export as CSV", "Export as Feather", "Export as PNG"} & set(
        commands(other.screen)
    )
    page = open_page(other.screen, run_fake.REF)
    assert "Export as CSV" in commands(page.screen)


EXPORTS = {"Export as CSV", "Export as Feather", "Export as PNG"}


@pytest.mark.parametrize(
    ("state", "offered", "withheld"),
    [
        (
            "form",
            {"Start", "Add to queue"},
            {"Stop the run", "Pause", "Run the queue"} | EXPORTS,
        ),
        ("running", {"Stop the run", "Pause", "Add to queue"}, {"Start", "Resume"}),
        ("paused", {"Stop the run", "Resume"}, {"Pause", "Start"}),
        (
            "done",
            {"Start"} | EXPORTS,
            {"Stop the run", "Pause", "Resume", "Run the queue"},
        ),
        ("queue-idle", {"Run the queue"}, {"Stop the run"}),
        ("queue", {"Stop the run"}, {"Run the queue", "Start"}),
    ],
)
def test_each_state_of_the_run_offers_its_commands_and_withholds_the_others(
    experiments_screen: Make, state: str, offered: set[str], withheld: set[str]
) -> None:
    page = open_run(experiments_screen, state)
    found = commands(page.screen)
    kinds = {t.split()[0] if t.startswith("Start") else t for t in found}
    assert offered <= kinds
    assert not withheld & kinds


def test_the_commands_follow_the_run_when_its_state_changes(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running")
    assert "Pause" in commands(page.screen)
    go(page, "paused")
    until(lambda: "Resume" in commands(page.screen), what="Resume")
    assert "Pause" not in commands(page.screen)
    go(page, "done")
    until(lambda: "Export as CSV" in commands(page.screen), what="the exports")
    assert "Resume" not in commands(page.screen)
    until(
        lambda: f"Start {names(page.screen)[0]}" in commands(page.screen),
        what="Start",
    )


def test_a_project_not_open_has_none_of_them(experiments_screen: Make) -> None:
    screen = experiments_screen(state="list")
    assert commands(screen)
    screen.shown.bridges.instruments.leave()
    until(lambda: screen.shown.bridges.shell.project == "", what="the projects")
    until(lambda: commands(screen) == [], what="no run commands")


def test_start_opens_the_page_and_starts_with_the_forms_present_values(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "form")
    screen = page.screen
    ready = names(screen)[0]
    page.run.setValue("vds", 0.3)
    screen.shown.settle()
    choose(screen, f"Start {ready}")
    until(lambda: len(calls(screen, "start")) == 1, what="the run to start")
    request = calls(screen, "start")[0][1]
    assert float(request.values["vds"]) == 0.3
    assert request.experiment == screen.seams.scene.offers[0].ref


def test_start_from_the_list_opens_the_experiments_page_first(
    experiments_screen: Make,
) -> None:
    screen = experiments_screen(state="list", real_open=True)
    ready = names(screen)[0]
    choose(screen, f"Start {ready}")
    until(
        lambda: (
            screen.shown.bridges.run.experiment.get("ref")
            == screen.seams.scene.offers[0].ref
        ),
        what="the page",
    )
    assert screen.opened == [screen.seams.scene.offers[0].ref]
    # the connections are not confirmed yet: the command opens the page and nothing starts
    page = open_page(screen, screen.seams.scene.offers[0].ref, confirm=False)
    assert calls(screen, "start") == []
    assert page.present("form.confirmButton")
    screen.click(page.present("form.confirmButton")[0])
    until(lambda: not page.present("form.confirmButton"), what="confirmed")
    choose(screen, f"Start {ready}")
    until(lambda: len(calls(screen, "start")) == 1, what="the run to start")


def test_open_opens_the_page_without_starting(experiments_screen: Make) -> None:
    screen = experiments_screen(state="list", real_open=True)
    blocked = names(screen)[1]
    choose(screen, f"Open {blocked}")
    until(lambda: screen.opened == [screen.seams.scene.offers[1].ref], what="the page")
    assert calls(screen, "start") == []
    assert (
        screen.shown.bridges.run.experiment["ref"] == screen.seams.scene.offers[1].ref
    )


@pytest.mark.parametrize(
    ("state", "title", "call"),
    [
        ("running", "Stop the run", "stop"),
        ("running", "Pause", "pause"),
        ("paused", "Resume", "resume"),
    ],
)
def test_the_commands_of_a_run_reach_the_control(
    experiments_screen: Make, state: str, title: str, call: str
) -> None:
    page = open_run(experiments_screen, state)
    choose(page.screen, title)
    until(lambda: len(calls(page.screen, call)) == 1, what=f"{call} reached")


def test_add_to_queue_reaches_the_queue_with_the_form(experiments_screen: Make) -> None:
    page = open_run(experiments_screen, "form")
    page.run.setValue("vds", 0.4)
    choose(page.screen, "Add to queue")
    until(lambda: len(queue_calls(page.screen, "add")) == 1, what="the entry added")
    assert float(queue_calls(page.screen, "add")[0][1].values["vds"]) == 0.4


def test_run_the_queue_reaches_the_queue(experiments_screen: Make) -> None:
    page = open_run(experiments_screen, "queue-idle")
    choose(page.screen, "Run the queue")
    until(lambda: len(queue_calls(page.screen, "run")) == 1, what="the queue run")


def test_run_the_queue_on_a_held_queue_shows_what_it_says_first(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "queue-idle")
    problem = Problem("confirm-changed", {"shown": ["20 V"], "now": ["40 V"]})
    held = {"blockers": [], "problems": {"": problem.to_json()}}
    core_says(page, held=Problem("held-refused", held))
    choose(page.screen, "Run the queue")
    until(
        lambda: any(i.isVisible() for i in page.screen.items("queueHeldLine")),
        what="the changed lines",
    )
    assert queue_calls(page.screen, "run") == queue_calls(page.screen, "proceed") == []


@pytest.mark.parametrize("kind", ["CSV", "Feather", "PNG"])
def test_export_reaches_the_bridge(
    experiments_screen: Make, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, kind: str
) -> None:
    written: list[str] = []

    def write(folder: Path, what: str, *_more: Any) -> list[str]:
        written.append(what)
        return [str(tmp_path / f"out.{what}")]

    monkeypatch.setattr(run_module, "_write_export", write)
    page = open_run(experiments_screen, "done")
    choose(page.screen, f"Export as {kind}")
    until(lambda: written == [kind.lower()], what="the export")


def _one_run(project: Path) -> None:
    make_record_run(project / "r-done", started=stamp(0), name="S12", points=5)


def test_a_run_opened_in_runs_offers_its_exports_and_the_list_does_not(
    runs_screen: RunsMake, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    written: list[str] = []

    def write(folder: Path, what: str, *_more: Any) -> list[str]:
        written.append(what)
        return [str(tmp_path / f"out.{what}")]

    monkeypatch.setattr(runs_module, "_write_export", write)
    screen = runs_screen(_one_run)
    assert not [t for t in commands(screen) if t.startswith("Export")]
    screen.open_run("r-done")
    screen.wait(lambda: screen.present("view.runResult"), "the result line")
    until(
        lambda: (
            {"Export as CSV", "Export as Feather", "Export as PNG"}
            <= set(commands(screen))
        ),
        what="the exports",
    )
    choose(screen, "Export as Feather")
    until(lambda: written == ["feather"], what="the opened run exported")
    assert "Stop the run" not in commands(screen)


def hints(screen: ExperimentsScreen) -> list[str]:
    found = screen.handle("shell.statusLine").property("hints").toVariant()
    return [h["label"] for h in found]


def hint_keys(screen: ExperimentsScreen, label: str) -> list[str]:
    found = screen.handle("shell.statusLine").property("hints").toVariant()
    return [k for h in found if h["label"] == label for k in h["keys"]]


def test_the_list_says_arrows_move_and_enter_opens(experiments_screen: Make) -> None:
    screen = experiments_screen(state="list")
    until(
        lambda: hints(screen) == ["open", "filter", "sections", "move"],
        what=str(hints(screen)),
    )
    assert hint_keys(screen, "open") == ["\u21b5"]


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        ("form", ["start", "add to queue", "all experiments", "sections"]),
        ("running", ["pause", "stop", "sections"]),
        ("paused", ["resume", "stop", "sections"]),
        ("done", ["start", "export", "all experiments", "sections"]),
        ("queue", ["pause", "stop", "hold after", "sections"]),
        ("queue-holds", ["pause", "stop", "undo hold", "sections"]),
    ],
)
def test_the_hints_of_the_page_follow_the_run(
    experiments_screen: Make, state: str, expected: list[str]
) -> None:
    page = open_run(experiments_screen, state)
    until(lambda: hints(page.screen) == expected, what=f"{state}: {hints(page.screen)}")


def test_the_hints_follow_the_run_when_its_state_changes(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running")
    assert hint_keys(page.screen, "pause") == ["Space"]
    assert hint_keys(page.screen, "stop") == [ctrl_cap(".")]
    go(page, "paused")
    until(lambda: hints(page.screen)[0] == "resume", what="resume")
    go(page, "done")
    until(lambda: hints(page.screen)[0] == "start", what="start")
    assert hint_keys(page.screen, "export") == [ctrl_cap("E")]
    assert hint_keys(page.screen, "start") == [ctrl_cap("\u21b5")]


@pytest.mark.parametrize("state", ["form", "done"])
def test_the_hints_are_packed_at_the_left_a_token_apart(
    experiments_screen: Make, state: str
) -> None:
    page = open_run(experiments_screen, state)
    check_packed(page.screen, state)


@pytest.mark.parametrize("state", ["running", "paused"])
def test_in_a_run_the_hints_are_packed_left_and_the_state_sits_at_the_right(
    experiments_screen: Make, state: str
) -> None:
    from PySide6.QtCore import QCoreApplication, QEvent

    page = open_run(experiments_screen, state)
    screen = page.screen
    screen.shown.settle()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    screen.shown.settle()
    screen.shown.window.grabWindow()
    boxes = hint_boxes(screen)
    assert len(boxes) == 3 and abs(boxes[0][0] - TOKEN) <= 1, boxes
    gaps = [b[0] - a[1] for a, b in zip(boxes, boxes[1:], strict=False)]
    assert all(abs(gap - TOKEN) <= 1 for gap in gaps), (gaps, boxes)
    run = screen.visible("shell.statusLine.runLabel")
    entries = screen.visible("shell.statusLine.entryBox")
    run_box = run.mapToScene(run.boundingRect().topLeft()).x()
    entries_right = entries.mapToScene(entries.boundingRect().topRight()).x()
    assert run_box >= entries_right, "the instruments first, then the run's state"
    assert run_box > boxes[-1][1]
