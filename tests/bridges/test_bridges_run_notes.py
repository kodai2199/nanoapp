"""A note under any field (M9.2 G4): the file hook's and the check's notes show as `fieldNotes`
in the app's language, a busy or failed check leaves the last ones, and a refused file takes its
own away. Fake control; files under tmp_path only."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

from nanoapp_core.formcheck import FileFieldsResult, FormResult
from tests.bridges.test_bridges_run_from_file import (
    answer,
    opened,
    pick,
)
from tests.bridges_support import until
from tests.run_support import RunSet

pytest_plugins = ("tests.bridges_support", "tests.run_support", "tests.queue_support")
TEXT = {"en": "3 values", "it": "3 valori"}


def noted(request: Any, notes: dict[str, Any]) -> FileFieldsResult:
    found = answer(request, mode={}, skip={})
    return FileFieldsResult(found.fields, request=request, notes=notes)


def test_no_note_shows_nothing(run_set: RunSet, tmp_path: Path) -> None:
    opened(run_set, lambda r, f, new: answer(r, mode={}, skip={}))
    pick(run_set, tmp_path)
    until(lambda: run_set.run.canStart, what="the file read")
    assert run_set.run.fieldNotes == {}


def test_a_file_note_shows_under_its_field_and_follows_the_file(
    run_set: RunSet, tmp_path: Path
) -> None:
    opened(run_set, lambda r, f, new: noted(r, {"table": TEXT, "mode": "plain"}))
    pick(run_set, tmp_path)
    until(lambda: run_set.run.fieldNotes, what="the notes")
    assert run_set.run.fieldNotes == {"table": "3 values", "mode": "plain"}
    run_set.base.context.language = "it"  # the words follow the app's language
    run_set.run.relabel()
    assert run_set.run.fieldNotes["table"] == "3 valori"
    run_set.base.context.language = "en"


def test_a_new_file_clears_the_old_note_while_its_hook_is_held(
    run_set: RunSet, tmp_path: Path
) -> None:
    gate = threading.Event()
    calls: list[int] = []

    def hook(request: Any, file: str, new: bool) -> FileFieldsResult:
        calls.append(1)
        if len(calls) > 1:
            gate.wait(5)
        return noted(request, {"table": f"note {len(calls)}"})

    opened(run_set, hook)
    pick(run_set, tmp_path)
    until(lambda: run_set.run.fieldNotes == {"table": "note 1"}, what="first note")
    pick(run_set, tmp_path, "b\n", "b.csv")
    until(lambda: run_set.run.reading == "table", what="reading the second")
    assert run_set.run.fieldNotes == {}  # not the old file's, while the hook is held
    gate.set()
    until(lambda: run_set.run.fieldNotes == {"table": "note 2"}, what="second note")


def test_a_refused_file_takes_its_note_away(run_set: RunSet, tmp_path: Path) -> None:
    refuse = {"on": False}

    def hook(request: Any, file: str, new: bool) -> FileFieldsResult:
        if refuse["on"]:
            return FileFieldsResult(
                problems=({"field": "table", "message": "not a table"},),
                request=request,
            )
        return noted(request, {"table": TEXT})

    opened(run_set, hook)
    pick(run_set, tmp_path)
    until(lambda: run_set.run.fieldNotes, what="the note")
    refuse["on"] = True
    pick(run_set, tmp_path, "b\n", "u.csv")
    until(lambda: not run_set.run.fieldNotes, what="the note gone")


def test_a_check_note_stays_while_a_check_is_busy_or_fails(
    run_set: RunSet, tmp_path: Path
) -> None:
    control = opened(run_set, lambda r, f, new: answer(r, mode={}, skip={}))
    answers: list[Any] = [{"other": "from the check"}]

    def check(request: Any) -> FormResult:
        notes = answers[0]
        error = None if notes is not None else {"type": "Busy", "message": "busy"}
        return FormResult((), None, error, request, notes)

    control.form_hook = check
    run_set.run.setValue("other", "1")
    until(
        lambda: run_set.run.fieldNotes == {"other": "from the check"}, what="the note"
    )
    answers[0] = None  # busy: no new notes, the last stay
    run_set.run.setValue("other", "2")
    until(lambda: run_set.run.pluginError, what="the busy answer")
    assert run_set.run.fieldNotes == {"other": "from the check"}
    answers[0] = {"other": "again"}
    run_set.run.setValue("other", "4")
    until(lambda: run_set.run.fieldNotes == {"other": "again"}, what="the note again")
    answers[0] = {}  # a check that says none takes them away
    run_set.run.setValue("other", "3")
    until(lambda: not run_set.run.fieldNotes, what="the note gone")
