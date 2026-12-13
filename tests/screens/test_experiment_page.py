"""The page of an experiment before a run (M6 step 9, part B): mount and navigation, the form, the fields,
the instruments, Start and the line under it, focus and geometry. Italian is not asserted (part F)."""

from __future__ import annotations

from typing import Any

import pytest
from PySide6.QtCore import Qt

from tools.fakes import run as run_fake
from tests.harness.screen import accessible
from tests.bridges_support import until
from tools.fakes import bench as bench_fake
from nanoapp_core.errors import RunRefused

from tests.harness.page import FORM, form_offer, open_page, PageScreen
from tests.harness.experiments import ExperimentsScreen, Make, offer
from tests.harness.items import Handle
from nanoapp_sdk.problem import Problem

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.bench",
    "tests.harness.experiments",
)

OTHER = offer("Resistance over time", roles=(("probe", "SourceMeter"),))
LISTED = (FORM, OTHER)


# 1. mount and navigation


def test_the_page_shows_when_an_experiment_is_opened_and_not_before(
    experiments_screen: Make,
) -> None:
    screen = experiments_screen(LISTED, real_open=True)
    assert not PageScreen(screen).handle("").property("visible")
    assert screen.cards() == 2
    page = open_page(screen, FORM.ref)
    assert page.shows()
    assert screen.cards() == 0  # the list is gone


def test_the_header_has_the_crumbs_and_the_title(experiments_screen: Make) -> None:
    screen = experiments_screen(LISTED, real_open=True)
    open_page(screen, FORM.ref)
    header = PageScreen(screen).visible("header")
    assert header.property("crumbs").toVariant() == ["Experiments", "Transfer curve"]
    assert header.property("title") == "Transfer curve"
    assert PageScreen(screen).visible("header.startButton").property("text") == "Start"


def test_esc_goes_back_to_the_list_with_the_same_card_focused(
    experiments_screen: Make,
) -> None:
    screen = experiments_screen(LISTED, real_open=True)
    screen.press(Qt.Key.Key_Right)  # the second card
    assert screen.current() == 1
    screen.press(Qt.Key.Key_Return)
    assert screen.opened == [OTHER.ref]
    open_page(screen, OTHER.ref)
    screen.shown.key(Qt.Key.Key_Escape)
    screen.shown.wait_until(lambda: screen.cards() == 2, "the list again")
    assert not PageScreen(screen).handle("").property("visible")
    assert screen.current() == 1
    assert screen.inside(), screen.shown.focus_names()


def test_esc_from_a_field_goes_back_too_and_the_page_can_be_opened_again(
    experiments_screen: Make,
) -> None:
    screen = experiments_screen(LISTED, real_open=True)
    open_page(screen, FORM.ref)
    assert PageScreen(screen).input_focused()
    screen.shown.key(Qt.Key.Key_Escape)
    screen.shown.wait_until(lambda: screen.cards() == 2, "the list")
    screen.experiments.open(FORM.ref)
    screen.shown.wait_until(
        lambda: PageScreen(screen).handle("").property("visible"),
        "the page again",
    )


def test_the_section_keys_still_work_off_a_field(experiments_screen: Make) -> None:
    screen = experiments_screen(LISTED, real_open=True)
    open_page(screen, FORM.ref)
    screen.focus_on(PageScreen(screen).visible("header.backButton"))
    screen.shown.key(Qt.Key.Key_1)
    screen.shown.wait_until(lambda: screen.section() == "bench", "the bench")
    screen.shown.key(Qt.Key.Key_2)
    screen.shown.wait_until(lambda: screen.section() == "experiments", "Experiments")
    assert (
        PageScreen(screen).handle("").property("visible")
    )  # the page is where it was left


def test_a_digit_typed_in_a_field_stays_in_the_field(experiments_screen: Make) -> None:
    screen = experiments_screen(LISTED, real_open=True)
    page = open_page(screen, FORM.ref)
    assert PageScreen(screen).input_focused()
    screen.shown.key(Qt.Key.Key_2)
    assert screen.section() == "experiments" and page.shows()


@pytest.mark.parametrize("focus", ["parameterInput", "runNameInput", "runNotesInput"])
def test_ctrl_and_a_digit_change_the_section_from_a_field_of_the_page(
    experiments_screen: Make, focus: str
) -> None:
    screen = experiments_screen(LISTED, real_open=True)
    open_page(screen, FORM.ref)
    item = focus_target(screen, focus)
    screen.focus_on(item)
    screen.shown.key(Qt.Key.Key_1, Qt.KeyboardModifier.ControlModifier)
    screen.shown.wait_until(lambda: screen.section() == "bench", "the bench")
    screen.shown.key(Qt.Key.Key_2, Qt.KeyboardModifier.ControlModifier)
    screen.shown.wait_until(lambda: screen.section() == "experiments", "Experiments")


# 2. the form


FIELDS = {
    "runNameInput": "details.nameField.field",
    "runSampleInput": "details.sampleField.field",
    "runNotesInput": "details.notesField.field",
    "backButton": "header.backButton",
}


def focus_target(screen: ExperimentsScreen, name: str) -> Handle:
    """The first parameter input (`parameterInput`) or the named field of the details card."""
    page = PageScreen(screen)
    return page.inputs()[0] if name == "parameterInput" else page.visible(FIELDS[name])


def one_role(page: PageScreen, part: str) -> Handle:
    """The one shown `part` of the instruments card's roles."""
    (found,) = page.role_parts(part)
    return found


def opened_form(
    experiments_screen: Make, offer_: Any = FORM
) -> tuple[ExperimentsScreen, PageScreen]:
    screen = experiments_screen((offer_, OTHER), real_open=True)
    return screen, open_page(screen, offer_.ref)


def class_of(handle: Any) -> str:
    return str(handle.item().metaObject().className())


def settled_on(
    page: PageScreen, name: str, text: str, wrong: bool | None = None
) -> None:
    """The bridge holds `text` for `name` and, when `wrong` is given, its job has said whether it is wrong;
    the page has taken what came back."""
    until(lambda: page.run.values[name] == text, what=f"{name} set to {text!r}")
    if wrong is not None:
        until(
            lambda: (name in page.run.problems) is wrong,
            what=f"{name} checked as {text!r}",
        )
    page.screen.shown.settle()


def type_over(page: PageScreen, index: int, text: str) -> None:
    screen = page.screen
    screen.focus_on(page.inputs()[index])
    screen.shown.key(Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
    screen.shown.type(text)


def test_one_field_per_declared_parameter_by_kind_with_label_help_and_unit(
    experiments_screen: Make,
) -> None:
    screen, page = opened_form(experiments_screen)
    kinds = [class_of(handle) for handle in page.inputs()]
    assert len(kinds) == 5
    assert kinds[0].startswith("TextField") and kinds[1].startswith(
        "TextField"
    )  # number, integer
    assert kinds[2].startswith("AppSegmented")  # choice of up to four
    assert not kinds[3].startswith(("TextField", "ComboBox", "AppSegmented"))  # switch
    assert kinds[4].startswith("TextField")  # text
    # the switch carries its label itself; the others are labelled above
    assert page.parameter_texts("label") == [
        "Drain voltage",
        "Repeats",
        "Mode",
        "\u00a0",
        "Tag",
    ]
    assert sorted(page.parameter_texts("help")) == sorted(
        ["Held while the gate sweeps", "How the sweep goes", "Skips the settle time"]
    )
    assert "V" in accessible(page.inputs()[0], "Description")
    assert [str(h.property("text")) for h in page.inputs()[:2]] == ["0.1", "3"]
    assert str(page.inputs()[4].property("text")) == ""
    assert page.inputs()[2].property("currentValue") == "a"
    assert page.visible("paramsCard.defaultsButton").property("text") == "Defaults"


def test_typing_a_number_reaches_set_value_and_keeps_the_caret_through_wrong_steps(
    experiments_screen: Make,
) -> None:
    screen, page = opened_form(experiments_screen)
    screen.focus_on(page.inputs()[0])
    screen.shown.key(Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
    focus = screen.focus_id()
    typed = ""
    for char, wrong in (
        ("-", True),
        ("0", False),
        (".", False),
        ("1", False),
        ("e", True),
        ("-", True),
        ("2", False),
    ):
        typed += char
        screen.shown.type(char)
        settled_on(page, "vds", typed, wrong)
        field = page.inputs()[0]
        assert field.property("text") == typed, typed
        assert field.property("cursorPosition") == len(typed), typed
        assert screen.focus_id() == focus, typed
        assert page.run.values["vds"] == typed
        assert (page.parameter_texts("errorLine") == ["not a number"]) is wrong, (
            typed,
            page.parameter_texts("errorLine"),
        )
    assert typed == "-0.1e-2"


def test_an_integer_a_choice_a_switch_and_a_text_reach_the_bridge(
    experiments_screen: Make,
) -> None:
    screen, page = opened_form(experiments_screen)
    type_over(page, 1, "7")
    settled_on(page, "n", "7")
    assert page.run.values["n"] == "7"
    type_over(page, 4, "abc")
    settled_on(page, "tag", "abc")
    assert page.inputs()[4].property("text") == "abc"
    screen.focus_on(page.inputs()[2])
    screen.shown.key(Qt.Key.Key_Right)
    until(lambda: page.run.values["mode"] == "b", what="the choice")
    screen.shown.settle()
    assert page.inputs()[2].property("currentValue") == "b"
    screen.focus_on(page.inputs()[3])
    screen.shown.key(Qt.Key.Key_Space)
    until(lambda: page.run.values["fast"] is True, what="the switch on")
    screen.shown.settle()
    assert page.inputs()[3].property("checked") is True
    screen.shown.key(Qt.Key.Key_Space)
    until(lambda: page.run.values["fast"] is False, what="the switch off")
    screen.shown.settle()
    assert page.inputs()[3].property("checked") is False


PROBLEMS = {
    "empty": ({}, "enter a value"),
    "not-a-number": ({}, "not a number"),
    "not-an-integer": ({}, "a whole number"),
    "below-min": ({"min": 0.001, "unit": "V"}, "at least 0.001 V"),
    "above-max": ({"max": 1.0, "unit": "V"}, "at most 1 V"),
    "not-a-choice": ({"choices": ["a", "b"]}, "choose one of the list"),
    "unknown-parameter": ({}, "not a parameter of this experiment"),
    "wrong-type": ({"expected": "float"}, "not a valid value"),
}


@pytest.mark.parametrize("code", sorted(PROBLEMS))
@pytest.mark.parametrize("name", ["vds", "n", "mode", "tag"])
def test_the_reason_under_a_wrong_field_for_every_problem_code(
    experiments_screen: Make, monkeypatch: pytest.MonkeyPatch, code: str, name: str
) -> None:
    detail, sentence = PROBLEMS[code]
    original = run_fake.StillControl.check

    def check(self: Any, request: Any) -> Any:
        values, problems, blockers = original(self, request)
        return values, {name: Problem(code, detail)}, blockers

    monkeypatch.setattr(run_fake.StillControl, "check", check)
    screen, page = opened_form(experiments_screen)
    until(lambda: name in page.run.problems, what="the problem")
    screen.shown.settle()
    assert page.parameter_texts("errorLine") == [sentence]
    assert page.run.problems[name]["code"] == code
    # the reason sits under its own field
    index = ["vds", "n", "mode", "fast", "tag"].index(name)
    line = page.parameter_parts("errorLine")[0]
    field = page.inputs()[index]
    assert (
        line.item().mapToScene(line.item().position()).y()
        >= field.item().mapToScene(field.item().position()).y()
    )


def test_defaults_puts_the_declared_values_back(experiments_screen: Make) -> None:
    screen, page = opened_form(experiments_screen)
    type_over(page, 0, "0.5")
    type_over(page, 4, "zz")
    settled_on(page, "tag", "zz")
    screen.click(page.visible("paramsCard.defaultsButton"))
    until(
        lambda: page.run.values["vds"] == "0.1" and page.run.values["tag"] == "",
        what="the defaults",
    )
    screen.shown.settle()
    assert page.inputs()[0].property("text") == "0.1"
    assert page.inputs()[4].property("text") == ""


# 3. Name, Sample, Notes, the folder, the instruments, the plot


def type_in(screen: ExperimentsScreen, name: str, text: str) -> None:
    screen.focus_on(focus_target(screen, name))
    screen.shown.key(Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
    screen.shown.type(text)


def test_name_sample_and_notes_reach_the_bridge_and_the_folder_name_follows(
    experiments_screen: Make,
) -> None:
    screen, page = opened_form(experiments_screen)
    assert page.texts_at("details.fieldsCorner") == []
    card = page.visible("details")
    assert card.property("title") == "Details (optional)"
    assert page.texts_at("details.folderNoteLine") == [
        "in this project, named with your parameters when the run starts"
    ]
    assert page.texts_at("details.runFolder") == [
        "2026-05-21_140213_transfer-curve_vds=0.1V"
    ]
    focus = None
    for char_count, char in enumerate("S12", start=1):
        if focus is None:
            screen.focus_on(page.visible("details.nameField.field"))
            focus = screen.focus_id()
        screen.shown.type(char)
        until(lambda: page.run.name == "S12"[:char_count], what="the name")
        screen.shown.settle()
        assert screen.focus_id() == focus
        assert (
            page.visible("details.nameField.field").property("text")
            == "S12"[:char_count]
        )
        assert (
            page.visible("details.nameField.field").property("cursorPosition")
            == char_count
        )
    until(
        lambda: "s12" in page.texts_at("details.runFolder")[0].lower(),
        what="the folder name",
    )
    type_in(screen, "runSampleInput", "A-07")
    until(lambda: page.run.sample == "A-07", what="the sample")
    type_in(screen, "runNotesInput", "cold start")
    assert page.run.notes == ""  # kept when the field is left, not on every key
    screen.shown.key(Qt.Key.Key_Tab)
    until(lambda: page.run.notes == "cold start", what="the notes")


def test_the_plot_says_it_appears_when_the_run_starts(experiments_screen: Make) -> None:
    screen, _ = opened_form(experiments_screen)
    assert (
        PageScreen(screen).visible("plotCard").property("emptyText")
        == "The plot appears when the run starts"
    )
    assert PageScreen(screen).texts_at("plotCard.idleLine") == ["Not started"]
    assert PageScreen(screen).texts_at("plotCard.idleTitle") == ["ids against vg"]
    assert (
        PageScreen(screen).present("plotCard.runResult") == []
    )  # no result line before a run


def test_each_role_the_experiment_needs_shows_its_channel_limits_readings_and_tags(
    experiments_screen: Make,
) -> None:
    screen = experiments_screen((FORM, OTHER), real_open=True, bench="accepted")
    open_page(screen, FORM.ref)
    assert PageScreen(screen).role_texts("roleName") == ["gate", "drain"]
    assert PageScreen(screen).role_texts("roleChannel") == [
        "smu1 · channel a",
        "smu1 · channel b",
    ]
    assert PageScreen(screen).role_texts("roleLimits") == [
        "Maximum voltage 1 V · Largest jump 0.1 V · Wait between steps 0.01 s"
    ]
    assert screen.readings() == [
        "set 0.000 V · measured 1.24 pA",
        "set 0.100 V · measured 48.3 nA",
    ]
    assert (
        PageScreen(screen).role_texts("roleSimulated") == []
    )  # the corner says it once
    assert PageScreen(screen).texts_at("instrumentsCard.simulatedTag") == ["Simulated"]
    assert PageScreen(screen).role_texts("roleNoLimits") == [
        "No limits, accepted"
    ]  # the gate's, in amber
    assert (
        PageScreen(screen).role_texts("roleProblem") == []
        and PageScreen(screen).role_parts("roleBench") == []
    )


def test_the_readings_follow_the_bench_without_rebuilding_the_card(
    experiments_screen: Make,
) -> None:
    screen = experiments_screen((FORM, OTHER), real_open=True)
    open_page(screen, FORM.ref)
    assert PageScreen(screen).role_texts("roleNoLimits") == []
    screen.show(
        bench_fake.STATES["accepted"](),
        lambda: (
            PageScreen(screen).role_texts("roleNoLimits") == ["No limits, accepted"]
        ),
    )
    assert screen.readings()[0] == "set 0.000 V · measured 1.24 pA"


def test_a_role_with_nothing_behind_it_says_so_and_leads_to_the_bench(
    experiments_screen: Make,
) -> None:
    screen = experiments_screen((FORM, OTHER), real_open=True)
    open_page(screen, OTHER.ref)
    assert PageScreen(screen).role_texts("roleName") == ["probe"]
    assert PageScreen(screen).role_texts("roleProblem") == ["no channel chosen"]
    assert (
        PageScreen(screen).role_texts("roleChannel") == [] and screen.readings() == []
    )
    assert (
        one_role(PageScreen(screen), "roleBench").property("text") == "Go to the bench"
    )
    screen.click(one_role(PageScreen(screen), "roleBench"))
    screen.shown.wait_until(lambda: screen.section() == "bench", "the bench")


# 4. Start and the line under it


def starts(page: PageScreen) -> int:
    return len([c for c in page.calls if c[0] == "start"])


def under_start(screen: ExperimentsScreen) -> tuple[str, str]:
    """The one line under the button and its way out ("" when there is none)."""
    line = PageScreen(screen).present("header.startLine")
    action = PageScreen(screen).present("header.startAction")
    return (
        str(line[0].property("text")) if line else "",
        str(action[0].property("text")) if action else "",
    )


def test_a_form_that_can_start_has_an_enabled_start_and_no_line(
    experiments_screen: Make,
) -> None:
    screen, page = opened_form(experiments_screen)
    assert page.visible("header.startButton").property("enabled") is True
    assert (
        page.present("header.startLine") == []
        and page.present("header.startAction") == []
    )
    assert page.present("messageLine") == []


@pytest.mark.parametrize(
    "focus", ["parameterInput", "runNameInput", "runNotesInput", "backButton"]
)
def test_ctrl_enter_anywhere_on_the_page_starts_the_run_once(
    experiments_screen: Make, focus: str
) -> None:
    screen, page = opened_form(experiments_screen)
    screen.focus_on(focus_target(screen, focus))
    screen.shown.key(Qt.Key.Key_Return, Qt.KeyboardModifier.ControlModifier)
    until(lambda: starts(page) >= 1, what="the start")
    screen.shown.settle()
    assert starts(page) == 1


def test_ctrl_enter_in_the_notes_keeps_them_and_starts_with_them(
    experiments_screen: Make,
) -> None:
    screen, page = opened_form(experiments_screen)
    type_in(screen, "runNotesInput", "cold start")
    screen.shown.key(Qt.Key.Key_Return, Qt.KeyboardModifier.ControlModifier)
    until(lambda: starts(page) >= 1, what="the start")
    request = [c for c in page.calls if c[0] == "start"][0][1]
    assert request.notes == "cold start" and starts(page) == 1


def test_enter_on_the_start_button_starts_and_plain_enter_in_a_field_does_not(
    experiments_screen: Make,
) -> None:
    screen, page = opened_form(experiments_screen)
    screen.focus_on(PageScreen(screen).inputs()[0])
    screen.shown.key(Qt.Key.Key_Return)
    screen.shown.settle()
    assert starts(page) == 0
    screen.focus_on(page.visible("header.startButton"))
    screen.shown.key(Qt.Key.Key_Return)
    until(lambda: starts(page) == 1, what="the start")


def test_a_click_on_start_starts(experiments_screen: Make) -> None:
    screen, page = opened_form(experiments_screen)
    screen.click(page.visible("header.startButton"))
    until(lambda: starts(page) == 1, what="the start")


BLOCKERS = [
    (
        "missing-role",
        {"role": "drain", "kind": "SourceMeter"},
        "drain needs a channel",
        "Go to the bench",
    ),
    (
        "not-connected",
        {"role": "gate", "instrument": "smu1"},
        "smu1 is not connected",
        "Go to the bench",
    ),
    (
        "limits-incomplete",
        {"role": "gate"},
        "gate has incomplete limits",
        "Go to the bench",
    ),
    ("no-limits", {"role": "gate"}, "gate has no limits", "Go to the bench"),
    (
        "output-not-zero",
        {"role": "gate", "value": 2.0},
        "gate is at 2.000 V: bring outputs to zero first",
        "All outputs to 0 V",
    ),
    ("bench-busy", {}, "The bench is busy", "Go to the bench"),
    (
        "not-safe",
        {"role": "gate", "channel": "smu1:a"},
        "NOT safe: gate may still be live",
        "Go to the bench",
    ),
    (
        "run-active",
        {"experiment": "Resistance over time"},
        "A run is going: Resistance over time",
        "Go to the run",
    ),
    (
        "preparing",
        {"plugin": "transfer-curve"},
        "Plugin not prepared yet (first time only)",
        "Prepare",
    ),
    ("unavailable", {"detail": "No uv here"}, "No uv here", ""),
    ("unavailable", {}, "Runs are not available", ""),
    ("closed", {}, "The bench is not open.", ""),
]


@pytest.mark.parametrize(("code", "facts", "text", "action"), BLOCKERS)
def test_the_line_under_start_says_why_in_words_with_its_way_out(
    experiments_screen: Make, code: str, facts: dict, text: str, action: str
) -> None:
    screen, page = opened_form(
        experiments_screen, form_offer(blockers=(Problem(code, facts),))
    )
    until(lambda: page.run.blocker.get("code") == code, what="the blocker")
    screen.shown.settle()
    assert under_start(screen) == (text, action)
    assert page.visible("header.startButton").property("enabled") is False
    assert len(page.present("header.startLine")) == 1  # ONE line


def test_a_wrong_field_is_the_line_by_its_label(
    experiments_screen: Make, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = run_fake.StillControl.check

    def check(self: Any, request: Any) -> Any:
        values, _, blockers = original(self, request)
        return values, {"n": Problem("not-an-integer")}, blockers

    monkeypatch.setattr(run_fake.StillControl, "check", check)
    screen, page = opened_form(experiments_screen)
    until(lambda: page.run.blocker.get("code") == "field", what="the field blocker")
    screen.shown.settle()
    assert under_start(screen) == ("Repeats is not valid", "")
    assert page.parameter_texts("errorLine") == ["a whole number"]


def test_the_line_changes_when_the_blocker_does(experiments_screen: Make) -> None:
    screen, page = opened_form(
        experiments_screen,
        form_offer(blockers=(Problem("no-limits", {"role": "gate"}),)),
    )
    until(lambda: page.run.blocker.get("code") == "no-limits", what="the blocker")
    screen.shown.settle()
    assert under_start(screen)[0] == "gate has no limits"
    screen.offer_now((form_offer(), OTHER))
    type_in(screen, "runNameInput", "x")  # any edit makes the bridge check again
    until(lambda: page.run.blocker == {}, what="no blocker")
    screen.shown.settle()
    assert (
        under_start(screen) == ("", "")
        and page.visible("header.startButton").property("enabled") is True
    )


def test_outputs_to_zero_calls_the_benchs_zero(experiments_screen: Make) -> None:
    screen, page = opened_form(
        experiments_screen,
        form_offer(
            blockers=(Problem("output-not-zero", {"role": "gate", "value": 2.0}),)
        ),
    )
    until(lambda: page.run.blocker.get("code") == "output-not-zero", what="the blocker")
    screen.shown.settle()
    screen.click(page.visible("header.startAction"))
    until(lambda: ("zero",) in screen.live.calls, what="the bench's zero")


def test_go_to_the_bench_goes_to_the_bench(experiments_screen: Make) -> None:
    screen, page = opened_form(
        experiments_screen,
        form_offer(blockers=(Problem("no-limits", {"role": "gate"}),)),
    )
    until(lambda: page.run.blocker.get("code") == "no-limits", what="the blocker")
    screen.shown.settle()
    screen.click(page.visible("header.startAction"))
    screen.shown.wait_until(lambda: screen.section() == "bench", "the bench")


def test_a_run_going_leads_to_that_runs_page_and_preparing_builds_the_plugin(
    experiments_screen: Make,
) -> None:
    going = form_offer(
        blockers=(Problem("run-active", {"experiment": "Resistance over time"}),)
    )
    screen, page = opened_form(experiments_screen, going)
    until(lambda: page.run.blocker.get("code") == "run-active", what="the blocker")
    screen.shown.settle()
    screen.click(page.visible("header.startAction"))
    until(lambda: page.run.experiment.get("ref") == OTHER.ref, what="the other page")
    assert OTHER.ref in screen.opened


def test_preparing_asks_the_bridge_to_prepare(experiments_screen: Make) -> None:
    screen, page = opened_form(
        experiments_screen,
        form_offer(blockers=(Problem("preparing", {"plugin": "transfer-curve"}),)),
    )
    until(lambda: page.run.blocker.get("code") == "preparing", what="the blocker")
    screen.shown.settle()
    screen.click(page.visible("header.startAction"))
    until(lambda: screen.builds == ["transfer-curve"], what="the build")


def test_a_refusal_of_the_core_is_shown_as_a_message(
    experiments_screen: Make, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(self: Any, request: Any) -> str:
        raise RunRefused("no", (Problem("no-limits", {"role": "gate"}),))

    monkeypatch.setattr(run_fake.StillControl, "start", refuse)
    screen, page = opened_form(experiments_screen)
    screen.shown.key(Qt.Key.Key_Return, Qt.KeyboardModifier.ControlModifier)
    screen.shown.wait_until(
        lambda: len(page.present("messageLine")) == 1, "the message"
    )
    assert (
        page.visible("messageLine").property("text")
        == "Could not start: gate has no limits"
    )
    screen.shown.key(
        Qt.Key.Key_Return, Qt.KeyboardModifier.ControlModifier
    )  # again: the message is replaced, not stacked
    screen.shown.wait_until(  # the refusal comes back from a job: wait for its message
        lambda: len(page.present("messageLine")) >= 1, "the message again"
    )
    screen.shown.settle()
    assert len(page.present("messageLine")) == 1
    assert starts(page) == 0 and screen.section() == "experiments"


# 5. focus order, the form kept, geometry


def focus_path(screen: ExperimentsScreen, key: Qt.Key, times: int) -> list[str]:
    path = []
    for _ in range(times):
        screen.shown.key(key)
        path.append(screen.shown.focus_name())
    return path


def test_the_first_focus_is_the_first_field_and_tab_goes_through_the_page_in_order(
    experiments_screen: Make,
) -> None:
    screen, page = opened_form(experiments_screen)
    assert page.input_focused()  # never Start: a held Enter starts nothing
    path = focus_path(screen, Qt.Key.Key_Tab, 10)
    assert path == ["parameterInput"] * 4 + [
        "addToQueueButton",
        "addSeriesButton",
        "runNameInput",
        "runSampleInput",
        "runNotesInput",
        "runPlot",
    ]
    leaving = focus_path(screen, Qt.Key.Key_Tab, 1)
    assert (
        "experimentPage" not in screen.shown.focus_names() and leaving[0] != "runPlot"
    )
    # the page leaves into the side bar's foot, then its card and rows (no run bar: nothing is running),
    # and comes round again: Back, Start, Defaults, then the fields
    rest = focus_path(screen, Qt.Key.Key_Tab, 15)
    assert rest == [
        "helpRow",
        "languageSwitch",
        "schemeSwitch",
        "userProjectCard",
        "backRow",
        "benchRow",
        "experimentsRow",
        "runsRow",
        "backButton",
        "startButton",
        "defaultsButton",
        "parameterInput",
        "parameterInput",
        "parameterInput",
        "parameterInput",
    ]
    assert leaving == ["settingsRow"]


def test_shift_tab_goes_the_other_way_and_a_blocked_start_is_skipped(
    experiments_screen: Make,
) -> None:
    screen, page = opened_form(
        experiments_screen,
        form_offer(blockers=(Problem("no-limits", {"role": "gate"}),)),
    )
    until(lambda: page.run.blocker.get("code") == "no-limits", what="the blocker")
    screen.shown.settle()
    screen.focus_on(page.inputs()[0])
    back = [screen.shown.focus_name()]
    for _ in range(3):
        screen.shown.key(Qt.Key.Key_Backtab, Qt.KeyboardModifier.ShiftModifier)
        back.append(screen.shown.focus_name())
    assert back == [
        "parameterInput",
        "defaultsButton",
        "startAction",
        "backButton",
    ] or back[1:3] == [
        "defaultsButton",
        "startAction",
    ]
    assert "startButton" not in back


def test_the_form_is_kept_when_leaving_the_section_and_coming_back(
    experiments_screen: Make,
) -> None:
    screen, page = opened_form(experiments_screen)
    type_over(page, 0, "0.5")
    settled_on(page, "vds", "0.5")
    type_over(page, 4, "tagged")
    type_in(screen, "runNameInput", "S9")
    type_in(screen, "runNotesInput", "kept")
    screen.shown.key(Qt.Key.Key_Tab)
    until(lambda: page.run.notes == "kept", what="the notes")
    screen.focus_on(page.visible("header.backButton"))
    screen.shown.key(Qt.Key.Key_1)
    screen.shown.wait_until(lambda: screen.section() == "bench", "the bench")
    screen.shown.key(Qt.Key.Key_2)
    screen.shown.wait_until(lambda: screen.section() == "experiments", "Experiments")
    screen.shown.wait_until(lambda: page.shows(), "the page")
    assert [str(h.property("text")) for h in page.inputs()[:2]] == ["0.5", "3"]
    assert page.inputs()[4].property("text") == "tagged"
    assert page.visible("details.nameField.field").property("text") == "S9"
    assert page.visible("details.notesField.field").property("text") == "kept"
    # and through the list: Esc, then the same experiment again
    screen.focus_on(page.visible("header.backButton"))
    screen.shown.key(Qt.Key.Key_Escape)
    screen.shown.wait_until(lambda: screen.cards() == 2, "the list")
    screen.experiments.open(FORM.ref)
    screen.shown.wait_until(lambda: page.shows(), "the page again")
    assert page.inputs()[0].property("text") == "0.5"
    assert page.visible("details.nameField.field").property("text") == "S9"


def test_the_other_experiment_has_its_own_form(experiments_screen: Make) -> None:
    screen, page = opened_form(experiments_screen)
    type_in(screen, "runNameInput", "mine")
    until(lambda: page.run.name == "mine", what="the name")
    screen.focus_on(page.visible("header.backButton"))
    screen.shown.key(Qt.Key.Key_Escape)
    screen.shown.wait_until(lambda: screen.cards() == 2, "the list")
    open_page(screen, OTHER.ref)
    assert page.visible("details.nameField.field").property("text") == ""


LONG_LABEL = (
    "A parameter label that is far too long to fit in a column of a narrow window"
)
LONG_NAME = "Transfer curve of a field effect transistor measured at low temp"[:60]


def long_offer(blockers: tuple[Problem, ...] = ()) -> Any:
    long = (
        {"name": "vds", "label": LONG_LABEL, "help": LONG_LABEL * 2, "type": "float", "unit": "V",
         "default": 0.1, "min": -1.0, "max": 1.0},
        {"name": "mode", "label": LONG_LABEL, "help": "", "type": "str", "choices": ["a", "b"], "default": "a"},
        {"name": "fast", "label": LONG_LABEL, "help": "", "type": "bool", "default": False},
        {"name": "tag", "label": "Tag", "help": "", "type": "str", "default": ""},
    )  # fmt: skip
    return form_offer(
        LONG_NAME,
        blockers=blockers,
        parameters=long,
        roles=tuple((f"a long role name {n}", "SourceMeter") for n in range(1, 4)),
    )


def inside_window(screen: ExperimentsScreen) -> None:
    """No text of the page sticks out of the window, none is clipped without eliding."""
    from tests.harness.items import walk

    width = screen.shown.window.width()
    page = screen.root()
    for _ in range(2):
        screen.shown.settle()
        screen.shown.window.grabWindow()
    bad = []
    seen = 0
    for item in walk(page, "the page"):
        # a text; the scroller (its content width, a Flickable) reaches past the window by design
        if (
            not item.isVisible()
            or item.property("contentWidth") is None
            or item.property("contentY") is not None
        ):
            continue
        seen += 1
        left = item.mapToScene(item.boundingRect().topLeft()).x()
        right = left + item.width()
        if right > width + 1 or left < -1:
            bad.append((item.objectName(), left, right))
        if item.property("contentWidth") > item.width() + 2 and not item.property(
            "truncated"
        ):
            bad.append(
                (
                    item.objectName(),
                    "overflows",
                    item.property("contentWidth"),
                    item.width(),
                )
            )
    assert seen > 20 and bad == [], (seen, bad)


@pytest.mark.parametrize("size", [(960, 600), (1120, 700), (1400, 800)])
def test_long_labels_and_a_60_character_name_overlap_and_clip_nothing(
    experiments_screen: Make, size: tuple[int, int]
) -> None:
    from tests.harness.items import items_named

    shaky = long_offer(
        (
            Problem(
                "not-connected",
                {
                    "role": "a long role name 1",
                    "instrument": "SIM::instrument-with-a-long-address-0001",
                },
            ),
        )
    )
    screen = experiments_screen((shaky, OTHER), real_open=True, size=size)
    open_page(screen, shaky.ref)
    until(
        lambda: screen.shown.bridges.run.blocker.get("code") == "not-connected",
        what="the blocker",
    )
    inside_window(screen)
    assert len(LONG_NAME) == 60
    left = (
        PageScreen(screen)
        .visible("paramsCard")
        .rect_in(PageScreen(screen).visible("body"))
    )
    right = (
        PageScreen(screen)
        .visible("instrumentsCard")
        .rect_in(PageScreen(screen).visible("body"))
    )
    assert left.right() <= right.left() + 1  # the two columns do not meet
    start = PageScreen(screen).visible("header.startButton")
    assert (
        start.property("implicitWidth") <= start.width() + 2
    )  # the button stays whole
    line = PageScreen(screen).visible("header.startLine")
    assert line.item().mapToScene(line.item().boundingRect().topRight()).x() <= size[0]
    assert len(items_named(screen.root(), "parameterInput")) == 4
    # a field below the fold is brought into view by the focus
    screen.focus_on(PageScreen(screen).visible("details.notesField.field"))
    screen.shown.settle()
    notes = (
        PageScreen(screen)
        .visible("details.notesField.field")
        .rect_in(PageScreen(screen).visible("body"))
    )
    body = PageScreen(screen).visible("body")
    assert notes.top() >= -1 and notes.bottom() <= body.height() + 1
    inside_window(screen)
