"""Why a run failed or was refused, shown from its record in the app's language: the record holds the code
and facts beside the sentence, the Runs screen words them (en and it, again on a language switch); a record
without a code shows its sentence."""

from __future__ import annotations

import json
from typing import Any

import pytest

from tests.bridges.test_coded_start import WORDED, language

pytest_plugins = ("tests.bridges_support", "tests.runs_support")


def reason(load_qml: Any, code: str, facts: dict, sentence: str) -> Any:
    return load_qml(
        "import QtQuick\nimport NanoApp.Screens\n"
        f"QtObject {{ property string text: RunWords.reasonText({code!r}, "
        f"{json.dumps(facts)}, {sentence!r}) }}"
    )


@pytest.mark.parametrize("code, detail, en, it", WORDED)
def test_a_recorded_reason_reads_in_english_and_italian(
    load_qml: Any, qml_engine: Any, code: str, detail: tuple, en: str, it: str
) -> None:
    words = reason(load_qml, code, {"detail": list(detail)}, f"core sentence {code}")
    assert en in words.property("text")
    assert "core sentence" not in words.property("text")
    with language("it", qml_engine):  # the open run, worded again
        assert it in words.property("text")
        assert "core sentence" not in words.property("text")
    assert en in words.property("text")


def test_a_record_before_the_code_shows_its_sentence(load_qml: Any) -> None:
    words = reason(load_qml, "", {}, "Instrument smu1 is not on this bench.")
    assert words.property("text") == "Instrument smu1 is not on this bench."


def test_a_code_the_screen_does_not_word_shows_the_sentence(load_qml: Any) -> None:
    words = reason(load_qml, "from-the-future", {"detail": ["a"]}, "its sentence")
    assert words.property("text") == "its sentence"


def test_a_workers_own_code_is_worded_from_its_named_facts(load_qml: Any) -> None:
    # a worker's code (coded-worker) carries named facts, not a refusal's `detail`
    words = reason(load_qml, "no-hello", {"name": "w", "seconds": 3}, "w: no hello")
    assert words.property("text") == (
        "The plugin’s process did not answer within 3 s of starting and was stopped."
    )


def test_the_log_line_of_a_reason_is_worded_like_the_reason(
    load_qml: Any, qml_engine: Any
) -> None:
    args = {"code": "instrument-missing", "facts": {"detail": ["smu1"]}}
    words = load_qml(
        "import QtQuick\nimport NanoApp.Screens\n"
        f"QtObject {{ property string text: RunWords.logText('run-error', {json.dumps(args)}, 'English') }}"
    )
    assert words.property("text") == "smu1 is not on this bench"
    with language("it", qml_engine):
        assert words.property("text") == "smu1 non è su questo banco di misura"


def test_an_opened_record_hands_over_its_code_and_facts(rig: Any) -> None:
    project = rig()
    folder = project.real(
        "r",
        state="failed",
        error="Instrument smu1 is not on this bench.",
        error_code="instrument-missing",
        error_facts={"detail": ["smu1"]},
        log=(
            ("error", "core", "Instrument smu1 is not on this bench."),
            ("info", "core", "State: failed"),
        ),
    )
    project.reload()
    assert project.open(folder) == []
    opened = project.runs.opened
    assert opened["reasonCode"] == "instrument-missing"
    assert opened["reasonFacts"] == {"detail": ["smu1"]}
    assert opened["error"] == "Instrument smu1 is not on this bench."
    assert "State: failed" in opened["errorDetail"]


def test_a_record_before_the_code_opens_as_it_did(rig: Any) -> None:
    project = rig()
    folder = project.real("r", state="failed", error="It broke.")
    project.reload()
    assert project.open(folder) == []
    opened = project.runs.opened
    assert "reasonCode" not in opened
    assert opened["errorDetail"].startswith("It broke.")


def test_the_details_of_a_worded_reason_do_not_say_it_twice() -> None:
    from nanoapp.bridges.runs.reading import _error_details

    lines = [
        {"level": "error", "source": "core", "message": "English", "key": "run-error"},
        {"level": "info", "source": "core", "message": "State: failed"},
    ]
    assert "English" not in _error_details("English", lines, True)
    assert "State: failed" in _error_details("English", lines, True)
    assert _error_details("English", lines).startswith("English\n")
