"""The Run bridge's Before-this-run (M6.4 F9, R11): the summary an experiment declares with
`confirm` is asked for on Start, shown, and the run starts only on `confirmStart()` with the
very lines the person confirmed. Fake control; no real instrument."""

from __future__ import annotations

import threading
from typing import Any

from nanoapp_core.formcheck import ConfirmResult
from nanoapp_core.runcontrol import Request
from tests.bridges_support import until
from tests.run_support import (
    wired,
    collect_pairs,
    collect_refusals,
    RunSet,
    LOCKIN_INSTRUMENTS,
    open_lockin,
    open_project,
    set_instruments_roles,
)
from tools.fakes.run import make_offer

pytest_plugins = ("tests.bridges_support", "tests.run_support")


def ready(rs: RunSet) -> Any:
    """The lock-in sweep (it declares `confirm`) open and checked; its control."""
    control = open_lockin(rs)
    wired(rs)
    until(lambda: rs.run.canStart, what="the form to be startable")
    return control


def asked(rs: RunSet, control: Any) -> None:
    """Press Start and wait for the dialog's lines."""
    rs.run.start()
    until(
        lambda: control.called("confirm") and not rs.run.launching("confirm"),
        what="the lines",
    )


def refusals(rs: RunSet) -> list[tuple[Any, ...]]:
    return collect_refusals(rs.run.refusedProblem)


def test_an_experiment_that_does_not_declare_confirm_starts_at_once(
    run_set: RunSet,
) -> None:
    run_set.controls.setup = lambda control: setattr(
        control, "offer_list", [make_offer()]
    )
    control = open_project(run_set)
    run_set.experiments.open("plug:mod:exp")
    until(lambda: run_set.run.folderName, what="the form")
    wired(run_set)
    until(lambda: run_set.run.canStart, what="the form")
    assert run_set.run.experiment["confirms"] is False
    run_set.run.start()
    until(lambda: control.called("start"), what="the start")
    assert control.called("confirm") == []
    assert run_set.run.confirming is False
    assert control.called("start")[0][0].confirmation == ()


def test_start_asks_and_shows_the_lines_and_starts_nothing(run_set: RunSet) -> None:
    control = ready(run_set)
    seen = refusals(run_set)
    run_set.run.start()
    assert run_set.run.confirming is True  # asking, at once
    assert run_set.run.canStart is False
    until(lambda: run_set.run.confirmation, what="the lines")
    assert run_set.run.confirmation == ["Will apply 3 points"]
    assert run_set.run.confirming is True
    assert control.called("start") == []
    assert seen == []
    assert control.threads["confirm"] != threading.main_thread().name


def test_the_lines_come_in_the_apps_language_and_start_sends_them_as_given(
    run_set: RunSet,
) -> None:
    control = ready(run_set)
    line = {"en": "Three points", "it": "Tre punti"}
    control.confirm_lines = (line, "Plain")
    run_set.base.context.language = "it"
    asked(run_set, control)
    until(lambda: run_set.run.confirmation, what="the lines")
    assert run_set.run.confirmation == ["Tre punti", "Plain"]
    run_set.run.confirmStart()
    until(lambda: control.called("start"), what="the start")
    assert control.called("start")[0][0].confirmation == (line, "Plain")
    run_set.base.context.language = "en"


def test_an_answer_after_a_change_or_a_cancel_is_dropped(run_set: RunSet) -> None:
    control = ready(run_set)
    control.confirm_gate = threading.Event()
    run_set.run.start()
    until(lambda: control.called("confirm"), what="the ask")
    run_set.run.setValue("harmonic", "2")  # the form changes while it is asked
    control.confirm_gate.set()
    until(lambda: not run_set.run.launching("confirm"), what="the answer")
    assert run_set.run.confirmation == [] and run_set.run.confirming is False
    assert control.called("start") == []
    # cancelled while asked
    control.confirm_gate = threading.Event()
    until(lambda: run_set.run.canStart, what="the form")
    run_set.run.start()
    until(lambda: len(control.called("confirm")) == 2, what="the second ask")
    run_set.run.cancelConfirm()
    control.confirm_gate.set()
    until(lambda: not run_set.run.launching("confirm"), what="the answer")
    assert run_set.run.confirmation == [] and run_set.run.confirming is False
    assert control.called("start") == []


def test_a_sheet_the_form_left_behind_neither_starts_nor_stays(
    run_set: RunSet,
) -> None:
    control = ready(run_set)
    seen = refusals(run_set)
    asked(run_set, control)
    until(lambda: run_set.run.confirmation, what="the lines")
    set_instruments_roles(run_set, LOCKIN_INSTRUMENTS[1:])  # a channel goes: old lines
    run_set.run.confirmStart()
    assert [item[:2] for item in seen] == [("confirmStart", "stale")]
    assert run_set.run.confirming is False
    until(lambda: run_set.run.canStart, what="the form")
    set_instruments_roles(run_set, LOCKIN_INSTRUMENTS)  # the channel is back
    wired(run_set)
    run_set.run.start()
    until(lambda: run_set.run.confirmation, what="the lines again")
    control.offer_list.append(make_offer())
    run_set.experiments.reload()
    until(lambda: len(run_set.experiments.offers) == 2, what="the offers")
    run_set.experiments.open("plug:mod:exp")  # another form: no sheet over it
    assert run_set.run.confirming is False and run_set.run.confirmation == []
    assert control.called("start") == []


def test_start_while_asking_is_refused(run_set: RunSet) -> None:
    control = ready(run_set)
    control.confirm_gate = threading.Event()
    run_set.run.start()
    seen = refusals(run_set)
    run_set.run.start()
    assert [item[:2] for item in seen] == [("start", "confirming")]
    control.confirm_gate.set()
    until(lambda: run_set.run.confirmation, what="the lines")
    assert len(control.called("confirm")) == 1


def test_a_failed_confirm_refuses_with_the_codes_the_queue_uses(
    run_set: RunSet,
) -> None:
    control = ready(run_set)
    seen = refusals(run_set)

    def boom(request: Request) -> ConfirmResult:
        raise RuntimeError("worker gone")

    control.confirm_hook = boom
    run_set.run.start()
    until(lambda: seen, what="the refusal")
    assert seen == [("start", "confirm-failed", {"detail": "worker gone"})]
    assert run_set.run.confirming is False and run_set.run.confirmation == []

    seen.clear()
    control.confirm_hook = lambda request: ConfirmResult(
        (), error={"type": "ValueError", "message": "bad step"}, request=request
    )
    until(lambda: run_set.run.canStart, what="the form")
    run_set.run.start()
    until(lambda: seen, what="the refusal")
    assert seen == [("start", "confirm-error", {"text": "bad step"})]

    seen.clear()
    control.confirm_hook = lambda request: ConfirmResult(
        (),
        problems=(
            {"field": "harmonic", "message": {"en": "too high", "it": "troppo alto"}},
            {"field": "", "message": "no"},
        ),
        request=request,
    )
    run_set.base.context.language = "it"
    told = collect_pairs(run_set.run.refusedProblem)
    until(lambda: run_set.run.canStart, what="the form")
    run_set.run.start()
    until(lambda: seen, what="the refusal")
    ((action, code, facts),) = seen
    assert (action, code) == ("start", "confirm-problem")
    assert facts == {"lines": ["harmonic", ""]}
    said = told[0][1]["words"]
    assert said["it"] == "Il riepilogo è stato rifiutato: Armonica: troppo alto; no"
    assert said["en"] == "The summary was refused: Harmonic: too high; no"
    assert run_set.run.confirming is False
    assert control.called("start") == []
    run_set.base.context.language = "en"


def test_a_missing_file_in_the_summary_names_its_field_once(run_set: RunSet) -> None:
    control = ready(run_set)
    seen = refusals(run_set)
    told = collect_pairs(run_set.run.refusedProblem)
    facts = {"label": {"en": "Pulse file", "it": "File degli impulsi"}}
    control.confirm_hook = lambda request: ConfirmResult(
        (),
        problems=(
            {
                "field": "harmonic",
                "code": "missing-file",
                "facts": facts,
                "message": "x",
            },
        ),
        request=request,
    )
    until(lambda: run_set.run.canStart, what="the form")
    run_set.run.start()
    until(lambda: seen, what="the refusal")
    said = told[0][1]["words"]
    assert (
        said["en"]
        == "The summary was refused: Choose a file for \u201cPulse file\u201d"
    )
    assert said["it"].endswith(": Scegliere un file per \u201cFile degli impulsi\u201d")


def test_a_control_that_cannot_confirm_starts_the_run(run_set: RunSet) -> None:
    control = ready(run_set)
    control.confirm = None  # type: ignore[assignment,method-assign]
    run_set.run.start()
    until(lambda: control.called("start"), what="the start")
    assert run_set.run.confirming is False
