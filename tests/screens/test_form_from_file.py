"""The form's file fields on screen (M9.2 B2, R2): only the file before one is read, "Reading ..." while it is,
the fields after, a parquet without its CSV fields; and a queued run shows its summary to accept. Drawing on."""

from __future__ import annotations

import threading
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import QMetaObject, Qt
from tests.bridges_support import until
from tests.harness.experiments import Make
from tests.harness.page import PageScreen, open_page
from tools.fakes import run as run_fake

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.instruments",
    "tests.harness.experiments",
)


DIALOG = "dialogs.beforeRunDialog"


def form(make: Make, state: str = "from-file") -> PageScreen:
    screen = make(state=state, real_open=True)
    return open_page(screen, run_fake.PULSES)


def choose(page: PageScreen, tmp_path: Path, name: str) -> None:
    path = tmp_path / name
    path.write_bytes(b"vg;id\n1;2\n" + name.encode())  # each file its own bytes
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


def test_choosing_a_file_keeps_the_focus_on_its_field(
    experiments_screen: Make, tmp_path: Path
) -> None:
    """A file's answer changes the column's choices, not the fields: the field in use stays."""
    page = form(experiments_screen)
    choose(page, tmp_path, "p.csv")
    until(lambda: not page.run.hidden, what="the fields")
    other = next(
        f.part("input")
        for f in page.fields()
        if f.shown() and f.property("param")["name"] == "column"
    )
    page.screen.focus_on(other.item())
    page.screen.settle()
    before = page.screen.focus_id()
    assert before is not None and page.screen.has_focus(other)
    choose(page, tmp_path, "q.parquet")
    until(lambda: page.run.hidden == ["delimiter"], what="the new answer")
    page.screen.settle()
    assert page.screen.focus_id() == before
    assert page.screen.has_focus(other)


def file_fields(page: PageScreen) -> dict[str, Any]:
    """The shown file fields by label."""
    found = {
        str(f.part("label").property("text")): f.part("fileField")
        for f in page.fields()
    }
    return {k: h for k, h in found.items() if h.exists() and h.shown()}


def file_field(page: PageScreen) -> Any:
    return file_fields(page)["Pulse file"]


def test_reading_label_and_hint(
    experiments_screen: Make, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    gate, real = threading.Event(), run_fake.read_file_fields

    def slow(request: Any, file: str, new: bool) -> Any:
        gate.wait(5)
        return real(request, file, new)

    monkeypatch.setattr(run_fake, "read_file_fields", slow)
    page = form(experiments_screen)
    hint = file_field(page).part("fileHint")
    page.screen.shown.wait_until(hint.shown, "the hint")
    assert str(hint.property("text")).startswith("Choose a file")
    choose(page, tmp_path, "p.csv")
    name = file_field(page).part("fileName")
    page.screen.shown.wait_until(
        lambda: name.property("text") == "Reading p.csv\u2026", "the label"
    )
    assert not hint.shown()
    gate.set()
    page.screen.shown.wait_until(lambda: name.property("text") == "p.csv", "the name")


def test_only_the_hooked_file_says_reading(
    experiments_screen: Make, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    gate, real = threading.Event(), run_fake.read_file_fields
    monkeypatch.setattr(
        run_fake,
        "read_file_fields",
        lambda request, file, new: (gate.wait(5), real(request, file, new))[1],
    )
    offer = run_fake.from_file_offer()
    extra = {
        "name": "extra",
        "type": "file",
        "suffixes": [".csv"],
        "max_kb": 64,
        "label": "Extra file",
    }
    monkeypatch.setattr(
        run_fake,
        "from_file_offer",
        lambda: replace(
            offer, parameters=(*offer.parameters, *run_fake.specs((extra,)))
        ),
    )
    page = form(experiments_screen)
    (tmp_path / "e.csv").write_bytes(b"x\n")
    page.run.chooseFile("extra", str(tmp_path / "e.csv"))
    choose(page, tmp_path, "p.csv")
    until(lambda: page.run.reading == "table", what="reading")
    fields = file_fields(page)
    assert (
        fields["Pulse file"].part("fileName").property("text") == "Reading p.csv\u2026"
    )
    assert fields["Extra file"].part("fileName").property("text") == "e.csv"
    gate.set()


def adding(experiments_screen: Make) -> PageScreen:
    """The pulses page with Add to runs queue pressed: the sheet is open, its lines in."""
    screen = experiments_screen(state="confirm-form", real_open=True)
    page = open_page(screen, run_fake.PULSES)
    screen.seams.fill(page.run)
    until(lambda: page.run.canStart, what="Start enabled")
    screen.shown.settle()
    page.screen.click(page.visible("form.addToQueueButton"))
    screen.shown.wait_until(lambda: page.run.confirmReady, "the lines")
    screen.shown.settle()
    assert page.handle(f"{DIALOG}.startButton").property("text") == "Add"
    return page


def added(page: PageScreen) -> list:
    return [c for c in page.screen.seams.queues[-1].calls if c[0] == "add"]


def test_queue_add_shows_summary_and_cancel_adds_nothing(
    experiments_screen: Make,
) -> None:
    page = adding(experiments_screen)
    assert not added(page)
    page.screen.key(Qt.Key.Key_Escape)
    page.screen.shown.wait_until(lambda: not page.run.confirming, "the sheet closed")
    assert not added(page)


def test_queue_add_accepts_once(experiments_screen: Make) -> None:
    page = adding(experiments_screen)
    button = page.handle(f"{DIALOG}.startButton").item()
    assert QMetaObject.invokeMethod(button, "clicked")
    until(lambda: added(page), what="added")
    page.screen.shown.wait_until(lambda: not page.run.confirming, "the sheet closed")
    assert len(added(page)) == 1


def note_of(page: PageScreen, field: str) -> Any:
    """The note line under the field named `field` (its handle, shown or not)."""
    found = next(f for f in page.fields() if f.property("param")["name"] == field)
    return found.part("noteLine")


def note_texts(page: PageScreen) -> dict[str, str]:
    """The notes on show, by field name."""
    return {
        str(f.property("param")["name"]): str(f.part("noteLine").property("text"))
        for f in page.fields()
        if f.shown() and f.part("noteLine").shown()
    }


def test_a_note_shows_under_the_right_field_and_follows_the_file(
    experiments_screen: Make, tmp_path: Path
) -> None:
    page = form(experiments_screen)
    assert note_texts(page) == {}  # no note: nothing shown
    choose(page, tmp_path, "p.csv")
    until(lambda: not page.run.hidden, what="the fields")
    page.screen.shown.wait_until(
        lambda: note_texts(page) == {"table": "Read p.csv"}, "the note"
    )
    choose(page, tmp_path, "q.parquet")
    page.screen.shown.wait_until(
        lambda: note_texts(page) == {"table": "Read q.parquet"}, "the new note"
    )


def test_a_note_keeps_its_place_and_the_focus_through_a_busy_check(
    experiments_screen: Make, tmp_path: Path
) -> None:
    page = form(experiments_screen)
    choose(page, tmp_path, "p.csv")
    until(lambda: not page.run.hidden, what="the fields")
    control = page.screen.seams.controls[-1]
    control.form_notes = {"column": "from the check"}
    page.run.setValue("column", "id")
    until(lambda: page.run.fieldNotes.get("column") == "from the check", what="bridge")
    page.screen.shown.wait_until(
        lambda: note_texts(page).get("column") == "from the check", "the check's note"
    )
    other = next(
        f.part("input")
        for f in page.fields()
        if f.shown() and f.property("param")["name"] == "column"
    )
    page.screen.focus_on(other.item())
    page.screen.settle()
    before = page.screen.focus_id()
    control.form_notes = None  # Busy: no answer on notes, the last stay
    control.form_error = {"type": "Busy", "message": "busy"}
    page.run.setValue("column", "vg")
    until(lambda: page.run.pluginError, what="the busy answer")
    page.screen.settle()
    assert note_texts(page)["column"] == "from the check"
    assert note_texts(page)["table"] == "Read p.csv"
    assert page.screen.focus_id() == before


def test_a_note_follows_the_language(experiments_screen: Make, tmp_path: Path) -> None:
    page = form(experiments_screen)
    choose(page, tmp_path, "p.csv")
    page.screen.shown.wait_until(
        lambda: note_texts(page).get("table") == "Read p.csv", "the note"
    )
    page.run._context.language = "it"
    page.run.relabel()
    page.screen.shown.wait_until(
        lambda: note_texts(page).get("table") == "Letto p.csv", "the Italian note"
    )
    page.run._context.language = "en"
