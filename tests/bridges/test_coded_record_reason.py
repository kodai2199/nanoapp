"""Why a run failed or was refused, shown from its record in the app's language: the record holds the code
and facts beside the sentence, and the Runs bridge says them from the catalog, in every language; a record
without a code, or with one the catalog lacks, shows its sentence."""

from __future__ import annotations

from typing import Any

from nanoapp_core.problems import Problem
from nanoapp.bridges.base import line_problem, said

pytest_plugins = ("tests.bridges_support", "tests.runs_support")


def test_a_code_the_catalog_lacks_is_said_as_nothing() -> None:
    assert said(Problem("from-the-future", {"detail": ["a"]})) == {}


def test_the_log_line_of_a_reason_says_what_the_reason_says() -> None:
    args = {"code": "instrument-missing", "facts": {"instrument": "smu1"}}
    told = said(line_problem("run-error", args))
    assert told == said(Problem("instrument-missing", {"instrument": "smu1"}))


def test_an_opened_record_hands_over_its_code_and_facts(rig: Any) -> None:
    project = rig()
    folder = project.real(
        "r",
        state="failed",
        error="Instrument smu1 is not on these instruments.",
        error_code="instrument-missing",
        error_facts={"instrument": "smu1"},
        log=(
            ("error", "core", "Instrument smu1 is not on these instruments."),
            ("info", "core", "State: failed"),
        ),
    )
    project.reload()
    assert project.open(folder) == []
    opened = project.runs.opened
    assert opened["reason"]["code"] == "instrument-missing"
    assert opened["reason"]["facts"] == {"instrument": "smu1"}
    assert opened["reason"]["words"]["en"] == "smu1 is not on these instruments"
    assert opened["error"] == "Instrument smu1 is not on these instruments."
    assert "State: failed" in opened["errorDetail"]


def test_a_record_before_the_code_opens_as_it_did(rig: Any) -> None:
    project = rig()
    folder = project.real("r", state="failed", error="It broke.")
    project.reload()
    assert project.open(folder) == []
    opened = project.runs.opened
    assert opened["reason"] == {}
    assert opened["errorDetail"].startswith("It broke.")


def test_a_plugins_italian_words_reach_the_reason_of_an_opened_record(rig: Any) -> None:
    project = rig()
    both = {
        "en": "Sorry: sorry (p.py, line 3)",
        "it": "Sorry: mi dispiace (p.py, line 3)",
    }
    folder = project.real(
        "r",
        state="failed",
        error=both["en"],
        error_code="error",
        error_facts={"detail": both},
        log=(("error", "experiment", both["en"]),),
    )
    project.reload()
    assert project.open(folder) == []
    assert project.runs.opened["reason"]["words"] == both
    told = said(line_problem("run-error", {"code": "error", "facts": {"detail": both}}))
    assert told["words"] == both
