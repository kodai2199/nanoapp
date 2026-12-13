"""A run's title in the finder says each thing once (the name already says an analysis's
experiment and sample), and the finder searches the words the Runs filter does: the declared
name in each language, not only the app's."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from nanoapp_core.record import RUN_FILE
from nanoapp_core.store import Store
from tests.bridges_support import Set, act, until
from tests.bridges_support import make_user

pytest_plugins = ("tests.bridges_support",)

I18N = Path(__file__).resolve().parent.parent.parent / "src" / "nanoapp" / "i18n"
DECLARED = {"en": "Threshold voltage", "it": "Tensione di soglia"}


@pytest.fixture
def bridges(make_set: Any) -> Set:
    return make_set(i18n=I18N)


def write(bridges: Set, folder: str, **fields: Any) -> None:
    folders = bridges.context.data_folder
    project = folders.project_folder(folders.user(bridges.shell.user), "g")
    path = project / folder
    path.mkdir(parents=True, exist_ok=True)
    record = {
        "format": 4,
        "source": {"bench": {}},
        "run": folder,
        "started": "2026-05-01T10:00:00+02:00",
        "state": "done",
        **fields,
    }
    Store(path / RUN_FILE, None).write(record)


def titles(bridges: Set, text: str) -> list[str]:
    bridges.finder.refresh()
    return [r["title"] for r in bridges.finder.find(text) if r["kind"] == "run"]


def speak(bridges: Set, code: str) -> None:
    act(bridges.language, "setLanguage", code=code)
    until(lambda: bridges.language.snapshot["language"] == code, what="the language")


def test_an_analysis_title_does_not_repeat_what_its_name_says(bridges: Set) -> None:
    assert bridges.shell.chooseUser(make_user(bridges, "u"))
    made = {"kind": "analysis", "name": DECLARED}
    write(
        bridges,
        "many",
        name="Threshold voltage · 2 runs",
        sample="",
        made_by=made,
        name_parts={"analysis": "fet:vth", "name": DECLARED, "runs": 2},
    )
    write(
        bridges,
        "one",
        name="Threshold voltage · S1",
        sample="S1",
        made_by=made,
        name_parts={"analysis": "fet:vth", "name": DECLARED, "runs": 1, "label": "S1"},
    )
    speak(bridges, "it")
    assert sorted(titles(bridges, "soglia")) == [
        "Tensione di soglia · 2\u00a0misure",
        "Tensione di soglia · S1",
    ]


def test_a_run_title_says_the_sample_once_when_it_is_the_name(bridges: Set) -> None:
    assert bridges.shell.chooseUser(make_user(bridges, "u"))
    made = {"kind": "experiment", "name": "Transfer curve"}
    write(bridges, "r", name="S12", sample="S12", made_by=made)
    write(bridges, "q", name="Run 2", sample="S12", made_by=made)
    assert sorted(titles(bridges, "S12")) == [
        "Run 2 · Transfer curve · S12",
        "S12 · Transfer curve",
    ]


def test_the_finder_finds_an_analysis_by_its_name_in_either_language(
    bridges: Set,
) -> None:
    assert bridges.shell.chooseUser(make_user(bridges, "u"))
    write(
        bridges,
        "many",
        name="Threshold voltage · 2 runs",
        sample="",
        made_by={"kind": "analysis", "name": DECLARED},
        name_parts={"analysis": "fet:vth", "name": DECLARED, "runs": 2},
    )
    for code in ("en", "it"):
        speak(bridges, code)
        for word in ("soglia", "threshold"):
            assert len(titles(bridges, word)) == 1, (code, word)
