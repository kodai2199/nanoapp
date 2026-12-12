"""The run view's source card and "Analyses of this run" (M8 step 7b, R5): a run lists its instruments, an
analysis the runs it read (found ones open; trashed and lost ones are muted), and an open run lists the
analyses that read it. Records are written the way the runner writes them; one analysis is really run."""

from __future__ import annotations

import importlib.util
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from nanoapp_core import analyses
from nanoapp_core.bench import Bench
from nanoapp_core.record import Input
from nanoapp_core.runner import Runner, RunSettings

from tests.bridges_support import until
from tests.harness.runs import Make, RunsScreen
from tests.runs_support import Rig, make_record_run, rig, stamp  # noqa: F401  (a fixture)

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.bench",
    "tests.harness.runs",
    "tests.runs_support",
)

_CORE_TESTS = (
    Path(__file__).resolve().parents[2] / "packages" / "nanoapp-core" / "tests"
)
_spec = importlib.util.spec_from_file_location(
    "analyses_support", _CORE_TESTS / "analyses_support.py"
)
assert _spec is not None and _spec.loader is not None
support = importlib.util.module_from_spec(_spec)
sys.modules.setdefault("analyses_support", support)
_spec.loader.exec_module(support)
FET = {"vg": "V", "ids": "A", "elapsed": "s"}
MEAN = "means:means:mean"


def user_of(project: Path) -> str:
    return project.parent.name


def run_of(project: Path, folder: str, run_id: str, name: str, **more: Any) -> Path:
    return support.make_run(
        project,
        folder,
        support.sweep(4, scale=2.0),
        FET,
        run=run_id,
        name=name,
        user=user_of(project),
        **more,
    )


def analysis_of(
    project: Path, folder: str, *inputs: tuple[str, str, str], **more: Any
) -> Path:
    rows = [Input(i, n, rel, {"vg": "vg"}).to_json() for i, n, rel in inputs]
    return support.make_run(
        project,
        folder,
        [{"run": "x"}],
        {"run": ""},
        inputs=rows,
        user=user_of(project),
        name=more.pop("name", folder),
        **more,
    )


def no_trash(monkeypatch: pytest.MonkeyPatch, *folders: Path) -> None:
    monkeypatch.setattr(analyses, "system_trash", lambda: list(folders))


LISTS = {
    "inputOpen": "view.inputsCard.list",
    "inputName": "view.inputsCard.list",
    "inputWhen": "view.inputsCard.list",
    "inputState": "view.inputsCard.list",
    "analysisOpen": "view.analysesCard.list",
}


def parts(screen: RunsScreen, name: str) -> list:
    """The shown `name` parts of the rows of the card's list, top to bottom."""
    if name == "analysesMore":
        return screen.present("view.analysesCard.analysesMore")
    rows = screen.handle(LISTS[name]).all()
    return [p for p in (row.part(name) for row in rows) if p.shown()]


def texts(screen: RunsScreen, name: str) -> list[str]:
    return [str(item.property("text")) for item in parts(screen, name)]


def opened(screen: RunsScreen, folder: str) -> RunsScreen:
    screen.open_run(folder)
    screen.wait(lambda: screen.present("view"), "the run view")
    screen.wait(
        lambda: screen.runs.opened.get("folder", "").endswith(folder), "the run"
    )
    screen.shown.settle()
    return screen


# --- a run keeps its instruments card ------------------------------------------------------------


def test_a_run_shows_its_instruments_and_no_input_runs(
    runs_screen: Make, monkeypatch: pytest.MonkeyPatch
) -> None:
    no_trash(monkeypatch)
    screen = runs_screen(
        lambda p: make_record_run(p / "r", name="S1", started=stamp(0))
    )
    opened(screen, "r")
    assert len(screen.present("view.instrumentsCard")) == 1
    assert screen.present("view.inputsCard") == []
    assert screen.present("view.analysesCard") == []
    assert (
        screen.runs.opened["kind"] == "experiment"
        and screen.runs.opened["inputs"] == []
    )


# --- an analysis lists the runs it read ----------------------------------------------------------


def written(project: Path) -> None:
    run_of(project, "run-a", "a", "Sweep A")
    run_of(project, "run-b", "b", "Sweep B", started="2026-12-02T10:00:00.000+00:00")
    analysis_of(
        project,
        "ana",
        ("a", "Sweep A", "run-a"),
        ("b", "Sweep B", "run-b"),
        name="Mean · 2 runs",
    )


def test_an_analysis_shows_input_runs_in_place_of_instruments(
    runs_screen: Make, monkeypatch: pytest.MonkeyPatch
) -> None:
    no_trash(monkeypatch)
    screen = opened(runs_screen(written), "ana")
    assert screen.present("view.instrumentsCard") == []
    assert len(screen.present("view.inputsCard")) == 1
    assert texts(screen, "inputOpen") == ["Sweep A", "Sweep B"]
    assert len(parts(screen, "inputWhen")) == 2
    assert parts(screen, "inputState") == []  # both found
    assert parts(screen, "inputName") == []


def test_a_found_input_opens_its_run_and_that_run_lists_the_analysis(
    runs_screen: Make, monkeypatch: pytest.MonkeyPatch
) -> None:
    no_trash(monkeypatch)
    screen = opened(runs_screen(written), "ana")
    screen.shown.click(parts(screen, "inputOpen")[0])
    screen.wait(lambda: screen.runs.opened.get("name") == "Sweep A", "the input run")
    screen.wait(lambda: screen.present("view.analysesCard"), "its analyses")
    assert texts(screen, "analysisOpen") == ["Mean · 2 runs"]
    assert len(screen.present("view.instrumentsCard")) == 1
    screen.shown.click(parts(screen, "analysisOpen")[0])
    screen.wait(
        lambda: screen.runs.opened.get("name") == "Mean · 2 runs", "the analysis"
    )
    screen.wait(lambda: screen.present("view.inputsCard"), "its inputs")


def test_a_trashed_and_a_lost_input_are_shown_muted_and_do_not_open(
    runs_screen: Make, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    bin_ = tmp_path / "trash"
    no_trash(monkeypatch, bin_)

    def prepare(project: Path) -> None:
        run_of(project, "run-a", "a", "Sweep A")
        run_of(bin_, "run-c", "c", "Sweep C", project_name="x")
        analysis_of(
            project,
            "ana",
            ("a", "Sweep A", "run-a"),
            ("c", "Sweep C", "run-c"),
            ("d", "Sweep D", "run-d"),
        )

    screen = opened(runs_screen(prepare), "ana")
    assert texts(screen, "inputOpen") == ["Sweep A"]
    assert texts(screen, "inputName") == ["Sweep C", "Sweep D"]
    assert texts(screen, "inputState") == ["In the trash", "Not found"]


# --- the analyses of a run -----------------------------------------------------------------------


def test_the_analyses_of_a_run_are_listed_newest_first_a_few_and_a_count(
    runs_screen: Make, monkeypatch: pytest.MonkeyPatch
) -> None:
    no_trash(monkeypatch)

    def prepare(project: Path) -> None:
        run_of(project, "run-a", "a", "Sweep A")
        for n in range(7):
            analysis_of(
                project,
                f"ana-{n}",
                ("a", "Sweep A", "run-a"),
                name=f"Mean {n}",
                started=f"2026-12-0{n + 1}T10:00:00.000+00:00",
            )

    screen = runs_screen(prepare)
    opened(screen, "run-a")
    screen.wait(lambda: screen.present("view.analysesCard"), "the analyses")
    assert texts(screen, "analysisOpen") == [f"Mean {n}" for n in (6, 5, 4, 3, 2)]
    assert texts(screen, "analysesMore") == ["and 2 more"]


def test_a_run_nobody_read_has_no_analyses_card(
    runs_screen: Make, monkeypatch: pytest.MonkeyPatch
) -> None:
    no_trash(monkeypatch)
    screen = runs_screen(
        lambda p: (run_of(p, "run-a", "a", "A"), run_of(p, "run-b", "b", "B"))
    )
    opened(screen, "run-a")
    assert screen.present("view.analysesCard") == []


# --- an analysis that really ran -----------------------------------------------------------------


def really_run(project: Path) -> None:
    run_of(project, "run-a", "a", "Sweep A")
    run_of(project, "run-b", "b", "Sweep B")
    runner = Runner(
        [support.TEST_PLUGINS],
        Bench({}, {}),
        on_event=lambda event: None,
        settings=RunSettings(env=support.ENV, stop_grace=2.0),
    )
    try:
        analyses.run_analysis(
            runner,
            MEAN,
            [project / "run-a", project / "run-b"],
            user_folder=project.parent,
        )
        result = runner.wait(support.WAIT)
        assert result is not None and result.error is None, "the analysis did not end"
    finally:
        runner.close()


def test_an_analysis_the_runner_made_shows_its_inputs_and_is_listed_by_them(
    runs_screen: Make, monkeypatch: pytest.MonkeyPatch
) -> None:
    no_trash(monkeypatch)
    screen = runs_screen(really_run)
    names = [row["name"] for row in screen.runs.rows]
    assert len(names) == 3 and "Mean current · 2 runs" in names
    folder = Path(
        next(
            r["folder"]
            for r in screen.runs.rows
            if r["name"] == "Mean current · 2 runs"
        )
    )
    opened(screen, folder.name)
    assert texts(screen, "inputOpen") == ["Sweep A", "Sweep B"]
    screen.shown.click(parts(screen, "inputOpen")[1])
    screen.wait(lambda: screen.runs.opened.get("name") == "Sweep B", "the run read")
    screen.wait(lambda: screen.present("view.analysesCard"), "its analyses")
    assert texts(screen, "analysisOpen") == ["Mean current · 2 runs"]


# --- the bridge ----------------------------------------------------------------------------------


def test_open_linked_opens_a_run_of_another_project_and_refuses_a_stranger(
    rig: Callable[..., Rig],  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    no_trash(monkeypatch)
    one = rig()
    other = one.project.parent / "elsewhere"
    run_of(other, "r", "r1", "Far")
    stray = run_of(tmp_path / "stray", "s", "s1", "Stray")
    seen: list[tuple] = []
    one.runs.refused.connect(lambda *a: seen.append(a))
    one.runs.openLinked(str(stray))
    assert seen == [("open", "not-found", str(stray))]
    one.runs.openLinked(str(other / "r"))
    until(lambda: one.runs.opened.get("name") == "Far", what="the run")
    assert one.runs.opened["here"] is False


def test_long_analysis_names_elide_in_the_middle_so_their_ends_tell_them_apart(
    runs_screen: Make, monkeypatch: pytest.MonkeyPatch
) -> None:
    no_trash(monkeypatch)

    def prepare(project: Path) -> None:
        run_of(project, "run-a", "a", "Sweep A")
        for n in (1, 2):
            analysis_of(
                project,
                f"ana-{n}",
                ("a", "Sweep A", "run-a"),
                name=f"Tensione di soglia, misure della serie lunga · S{n}",
                started=f"2026-12-0{n}T10:00:00.000+00:00",
            )

    screen = runs_screen(prepare)
    screen.shown.window.resize(960, 600)
    opened(screen, "run-a")
    screen.wait(lambda: screen.present("view.analysesCard"), "the analyses")
    buttons = parts(screen, "analysisOpen")
    assert len(buttons) == 2
    for button in buttons:
        assert int(button.property("elide")) == 2  # Text.ElideMiddle
