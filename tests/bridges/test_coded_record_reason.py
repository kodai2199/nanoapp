"""Why a run failed or was refused, shown from its record in the app's language: the record holds the code
and facts beside the sentence, and the Runs bridge says them from the catalog, in every language; a record
without a code, or with one the catalog lacks, shows its sentence."""

from __future__ import annotations

from typing import Any

from nanoapp_core.problems import Problem
from nanoapp.bridges.base import line_problem, said

pytest_plugins = ("tests.bridges_support", "tests.runs_support")


def test_a_workers_own_code_is_said_from_its_named_facts() -> None:
    # a worker's code (`call-timeout`) carries named facts, not a refusal's `detail`
    said_it = said(Problem("call-timeout", {"method": "read", "seconds": 3}))
    assert said_it["words"]["en"] == (
        "The plugin’s process did not answer “read” within 3 s."
    )
    assert said_it["words"]["it"] != said_it["words"]["en"]


def test_a_code_the_catalog_lacks_is_said_as_nothing() -> None:
    assert said(Problem("from-the-future", {"detail": ["a"]})) == {}


def test_the_log_line_of_a_reason_says_what_the_reason_says() -> None:
    args = {"code": "instrument-missing", "facts": {"instrument": "smu1"}}
    told = said(line_problem("run-error", args))
    assert told == said(Problem("instrument-missing", {"instrument": "smu1"}))
    assert told["words"]["en"] == "smu1 is not on this bench"
    assert told["words"]["it"] == "smu1 non è su questo banco di misura"


def test_a_lost_instrument_says_its_cause_in_each_language() -> None:
    facts = {
        "name": "smu1",
        "reason": "its process ended (exit code -9)",
        "reasonCode": "process-ended",
        "reasonFacts": {"exit_code": -9},
    }
    told = said(line_problem("stopped-answering", facts))
    assert told["words"]["en"].startswith("smu1 stopped answering: ")
    assert "-9" in told["words"]["en"] and "-9" in told["words"]["it"]
    assert told["words"]["it"].startswith("Strumento smu1 non risponde più: ")


def test_an_opened_record_hands_over_its_code_and_facts(rig: Any) -> None:
    project = rig()
    folder = project.real(
        "r",
        state="failed",
        error="Instrument smu1 is not on this bench.",
        error_code="instrument-missing",
        error_facts={"instrument": "smu1"},
        log=(
            ("error", "core", "Instrument smu1 is not on this bench."),
            ("info", "core", "State: failed"),
        ),
    )
    project.reload()
    assert project.open(folder) == []
    opened = project.runs.opened
    assert opened["reason"]["code"] == "instrument-missing"
    assert opened["reason"]["facts"] == {"instrument": "smu1"}
    assert opened["reason"]["words"]["en"] == "smu1 is not on this bench"
    assert opened["error"] == "Instrument smu1 is not on this bench."
    assert "State: failed" in opened["errorDetail"]


def test_a_record_before_the_code_opens_as_it_did(rig: Any) -> None:
    project = rig()
    folder = project.real("r", state="failed", error="It broke.")
    project.reload()
    assert project.open(folder) == []
    opened = project.runs.opened
    assert opened["reason"] == {}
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
