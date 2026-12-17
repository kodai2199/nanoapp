"""The form's file fields on screen (M9.2 B2, R2): only the file before one is read, "Reading ..." while it is,
the fields after, a parquet without its CSV fields; and a queued run shows its summary to accept. Drawing on."""

from __future__ import annotations

from pathlib import Path

from tests.bridges_support import until
from tests.harness.experiments import Make
from tests.harness.page import PageScreen, open_page
from tools.fakes import run as run_fake

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.instruments",
    "tests.harness.experiments",
)


def form(make: Make, state: str = "from-file") -> PageScreen:
    screen = make(state=state, real_open=True)
    return open_page(screen, run_fake.PULSES)


def choose(page: PageScreen, tmp_path: Path, name: str) -> None:
    path = tmp_path / name
    path.write_bytes(b"vg;id\n1;2\n")
    page.run.chooseFile("table", str(path))
    until(lambda: page.run.files.get("table"), what="the file")


def labels(page: PageScreen) -> list[str]:
    """The labels of the fields shown."""
    return [
        str(f.part("label").property("text"))
        for f in page.fields()
        if f.shown() and f.part("label").shown()
    ]


def test_csv_fields_appear_after_reading(
    experiments_screen: Make, tmp_path: Path
) -> None:
    page = form(experiments_screen)
    assert "Column" not in labels(page) and "Delimiter" not in labels(page)
    choose(page, tmp_path, "p.csv")
    until(lambda: not page.run.hidden, what="the fields")
    page.screen.shown.wait_until(
        lambda: {"Column", "Delimiter"} <= set(labels(page)), "both fields"
    )


def test_parquet_shows_column_only(experiments_screen: Make, tmp_path: Path) -> None:
    page = form(experiments_screen)
    choose(page, tmp_path, "p.parquet")
    until(lambda: page.run.hidden == ["delimiter"], what="the column only")
    page.screen.shown.wait_until(lambda: "Column" in labels(page), "the column")
    assert "Delimiter" not in labels(page)


def test_queue_add_shows_summary(experiments_screen: Make) -> None:
    screen = experiments_screen(state="confirm-form", real_open=True)
    page = open_page(screen, run_fake.PULSES)
    screen.seams.fill(page.run)
    until(lambda: page.run.canStart, what="Start enabled")
    screen.shown.settle()
    page.screen.click(page.visible("form.addToQueueButton"))
    screen.shown.wait_until(
        lambda: bool(page.handle("dialogs.beforeRunDialog").property("opened")),
        "the dialog",
    )
    assert page.handle("dialogs.beforeRunDialog.startButton").property("text") == "Add"
    assert not [c for c in page.calls if c[0] == "add"]
