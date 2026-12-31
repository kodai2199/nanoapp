"""The Run bridge's form of M6.4: roles and their picks, settings, headings, `when`, the plugin's own
problems and error, the Writes line (step 6a). Fake control and instruments roles; one test on the real
core with the lock-in sweep test plugin."""

from __future__ import annotations

import threading
from dataclasses import replace
from typing import Any

import pytest
from nanoapp_core.errors import Refused

from tools.fakes import run as run_fake
from core_support import live as core_live
from nanoapp_core.formcheck import FormResult, Pick, PlanResult
from nanoapp_core.runcontrol import Request, RunControl
from nanoapp_core.runner import RunSettings

from tests.bridges_support import enter_project, until
from tests.run_support import (
    wired,
    collect_refusals,
    LOCKIN_INSTRUMENTS,
    RunSet,
    instruments_role,
    open_lockin,
    open_project,
    set_instruments_roles,
)

pytest_plugins = ("tests.bridges_support", "tests.run_support")

LOCKIN = run_fake.LOCKIN


def requests(control: Any, name: str = "form") -> list[Request]:
    return [call[0] for call in control.called(name)]


def checked(rs: RunSet, control: Any, before: int, name: str = "form") -> Request:
    """Wait for one more check than `before`, with the form's last state; answer its request."""
    until(lambda: len(control.called(name)) > before, what="a check")
    until(lambda: not rs.run.launching("check"), what="the check done")
    return requests(control, name)[-1]


def change(rs: RunSet, control: Any, action: Any) -> Request:
    before = len(control.called("form"))
    action()
    return checked(rs, control, before)


def offering(rs: RunSet, offer: Any) -> Any:
    """A project whose control offers just `offer`; returns the control."""
    rs.controls.setup = lambda control: setattr(control, "offer_list", [offer])
    return open_project(rs)


# the experiment map


def test_the_experiment_gives_roles_with_their_settings_and_offered_channels(
    run_set: RunSet,
) -> None:
    open_lockin(run_set)
    roles = {r["name"]: r for r in run_set.run.experiment["roles"]}
    assert list(roles) == ["lockin", "sources", "meter"]
    lockin, sources, meter = roles["lockin"], roles["sources"], roles["meter"]
    assert (lockin["shape"], lockin["min"], lockin["max"]) == ("one", 1, 1)
    assert lockin["atEnds"] == ["keep"]  # the role allows both, the kind only keeps
    assert (sources["shape"], sources["min"], sources["max"]) == ("list", 0, 6)
    assert sources["label"] == "Sources" and sources["kindLabel"] == "DC source"
    assert sources["atEnds"] == ["zero", "keep"]
    assert (meter["shape"], meter["min"], meter["max"]) == ("optional", 0, 1)
    assert [o["channel"] for o in sources["offered"]] == ["smu1:a", "sr830:aux1"]
    assert sources["offered"][1]["instrument"] == "sr830"
    by_name = {s["name"]: s for s in sources["settings"]}
    assert by_name["use"]["kind"] == "choice" and by_name["use"]["when"] is None
    assert by_name["start"]["when"] == {"name": "use", "values": ["inner", "outer"]}
    assert by_name["start"]["unit"] == "V" and by_name["start"]["heading"] == ""
    assert by_name["points"]["kind"] == "integer" and by_name["points"]["max"] == 201
    assert lockin["settings"] == [] and meter["offered"][0]["channel"] == "dmm:v"


def test_a_role_offers_only_the_channels_the_instruments_have_usable(
    run_set: RunSet,
) -> None:
    instruments = (
        *LOCKIN_INSTRUMENTS[:2],
        instruments_role(
            "sources[1]", "sr830:aux1", "DCSource", missing="not-on-this-pc"
        ),
        instruments_role("meter", "", "Voltmeter"),  # not bound
        LOCKIN_INSTRUMENTS[0] | {"name": "other", "role": "other"},
    )
    open_lockin(run_set, instruments)
    roles = {r["name"]: r for r in run_set.run.experiment["roles"]}
    assert [o["channel"] for o in roles["sources"]["offered"]] == ["smu1:a"]
    assert roles["meter"]["offered"] == []
    assert list(run_set.run.picks) == ["lockin", "sources", "meter"]
    assert run_set.run.picks["meter"] == []  # an optional role without a channel: None


def test_parameters_carry_heading_when_and_headings_come_in_order(
    run_set: RunSet,
) -> None:
    open_lockin(run_set)
    experiment = run_set.run.experiment
    by_name = {p["name"]: p for p in experiment["parameters"]}
    assert [
        by_name[n]["heading"] for n in ("frequency", "harmonic", "tau", "wait")
    ] == [
        "Reference",
        "Reference",
        "Timing",
        "Timing",
    ]
    assert by_name["frequency"]["when"] is None
    assert experiment["headings"] == [
        {"name": "Reference", "label": "Reference", "folded": False},
        {"name": "Timing", "label": "Timing", "folded": True},
    ]
    run_set.base.context.language = "it"
    run_set.run.relabel()
    experiment = run_set.run.experiment
    assert [g["label"] for g in experiment["headings"]] == ["Reference", "Tempi"]
    assert [g["name"] for g in experiment["headings"]] == ["Reference", "Timing"]
    by_name = {r["name"]: r for r in experiment["roles"]}
    assert by_name["sources"]["label"] == "Sorgenti"


# the picks


def test_the_first_picks_follow_the_shape_of_each_role(run_set: RunSet) -> None:
    open_lockin(run_set)
    picks = run_set.run.picks
    defaults = {"use": "fixed", "value": "0", "start": "0", "stop": "1", "points": "11"}
    assert picks["lockin"] == [
        {"channel": "sr830:ref", "settings": {}, "atEnd": None, "atEndDefault": "keep"}
    ]
    assert picks["sources"] == [
        {
            "channel": "smu1:a",
            "settings": defaults,
            "atEnd": None,
            "atEndDefault": "zero",
        },
        {
            "channel": "sr830:aux1",
            "settings": defaults,
            "atEnd": None,
            "atEndDefault": "zero",
        },
    ]
    assert picks["meter"] == [
        {"channel": "dmm:v", "settings": {}, "atEnd": None, "atEndDefault": "keep"}
    ]


def test_the_start_sends_the_picks_in_the_request(run_set: RunSet) -> None:
    control = open_lockin(run_set)
    until(lambda: run_set.run.canStart, what="Start on")
    wired(run_set)
    run_set.run.start()  # lock-in sweep declares `confirm`: asks, then starts on confirmStart
    until(lambda: run_set.run.confirmation, what="the summary")
    run_set.run.confirmStart()
    until(lambda: control.called("start"), what="the start")
    (request,) = requests(control, "start")
    assert request.roles == {
        "lockin": Pick("sr830:ref", {}, None),  # the core chooses the at_end
        "sources": (
            Pick("smu1:a", {"use": "fixed", "value": 0.0}, None),
            Pick("sr830:aux1", {"use": "fixed", "value": 0.0}, None),
        ),
        "meter": Pick("dmm:v", {}, None),
    }
    assert request.confirmation == ("Will apply 3 points",)


def test_a_role_without_a_channel_is_named_as_empty(run_set: RunSet) -> None:
    control = open_project(run_set)
    run_set.experiments.open("plug:mod:exp")
    until(lambda: run_set.run.folderName, what="the check")
    assert run_set.run.picks == {
        "gate": [],
        "drain": [],
    }  # no channel on the instruments
    assert requests(control)[-1].roles == {"gate": None, "drain": None}


@pytest.mark.parametrize(
    ("channel", "most", "code"),
    [
        ("smu1:a", None, "used-twice"),
        ("smu1", None, "used-twice"),  # the whole instrument of a channel picked
        ("dmm:v", 2, "too-many"),
    ],
)
def test_what_a_check_would_refuse_of_the_channels_is_not_confirmable(
    run_set: RunSet,
    monkeypatch: pytest.MonkeyPatch,
    channel: str,
    most: int | None,
    code: str,
) -> None:
    """One channel picked twice, or a list over its most: neither confirmable nor confirmed."""
    spec = run_fake.lockin_spec()
    roles = tuple(
        replace(r, max=most) if r.name == "sources" else r for r in spec.roles
    )
    monkeypatch.setattr(run_fake, "lockin_spec", lambda: replace(spec, roles=roles))
    control = open_lockin(run_set)
    run = run_set.run
    change(run_set, control, lambda: run.movePick("sources", 1, 0))
    # offered too once the form is touched: only the add below picks it
    more = instruments_role("sources[1]", channel, "DCSource")
    set_instruments_roles(run_set, (*LOCKIN_INSTRUMENTS, more))
    until(lambda: not run.launching("check"), what="the check done")
    assert run.confirmable
    change(run_set, control, lambda: run.addPick("sources", channel))
    assert not run.confirmable
    assert not run.confirmed
    assert run.unready["code"] == code


def test_an_added_row_is_empty_and_says_it_needs_a_channel(run_set: RunSet) -> None:
    control = open_lockin(run_set)
    run = run_set.run
    request = change(run_set, control, lambda: run.addPick("sources", ""))
    assert [p["channel"] for p in run.picks["sources"]][-1] == ""
    assert not run.confirmable and not run.confirmed
    assert run.unready["code"] == "not-bound" and "sources" not in run.problems
    assert "" not in [p.channel for p in request.roles["sources"]]
    with pytest.raises(Refused) as error:
        run.run_request()
    assert error.value.problem.code == "not-bound"


def test_a_pick_made_by_hand_follows_a_renamed_instrument(run_set: RunSet) -> None:
    control = open_lockin(run_set)
    run = run_set.run
    change(run_set, control, lambda: run.removePick("sources", 1))
    change(run_set, control, lambda: run.addPick("sources", "sr830:aux1"))
    renamed = tuple(
        {**item, "channel": item["channel"].replace("sr830:", "lab2:")}
        for item in LOCKIN_INSTRUMENTS
    )
    run._instruments.channel_key = lambda text: text.replace("sr830:", "lab2:")
    set_instruments_roles(run_set, renamed)
    until(lambda: not run.launching("check"), what="the check done")
    assert [p["channel"] for p in run.picks["sources"]] == ["smu1:a", "lab2:aux1"]
    assert [p["channel"] for p in run.picks["lockin"]] == ["lab2:ref"]
    assert run.confirmable


def test_add_remove_and_move_a_pick_re_check_the_form(run_set: RunSet) -> None:
    control = open_lockin(run_set)
    run = run_set.run
    request = change(run_set, control, lambda: run.removePick("sources", 0))
    assert [p["channel"] for p in run.picks["sources"]] == ["sr830:aux1"]
    assert [p.channel for p in request.roles["sources"]] == ["sr830:aux1"]
    request = change(run_set, control, lambda: run.addPick("sources", "smu1:a"))
    assert [p.channel for p in request.roles["sources"]] == ["sr830:aux1", "smu1:a"]
    added = run.picks["sources"][1]
    assert added["settings"]["use"] == "fixed" and added["atEnd"] is None
    request = change(run_set, control, lambda: run.movePick("sources", 1, 0))
    assert [p.channel for p in request.roles["sources"]] == ["smu1:a", "sr830:aux1"]
    assert [p["channel"] for p in run.picks["sources"]] == ["smu1:a", "sr830:aux1"]
    request = change(run_set, control, lambda: run.removePick("sources", 0))
    request = change(run_set, control, lambda: run.removePick("sources", 0))
    assert (
        run.picks["sources"] == [] and request.roles["sources"] == ()
    )  # not the instruments'


def test_a_slot_that_cannot_do_it_says_why_and_changes_nothing(run_set: RunSet) -> None:
    open_lockin(run_set)
    run = run_set.run
    seen = collect_refusals(run.refusedProblem)
    before = dict(run.picks)
    run.addPick("sources", "nowhere:x")  # not a set of instruments channel of the role
    run.addPick("lockin", "sr830:ref")  # a one-channel role already has it
    run.addPick("nothing", "sr830:ref")
    run.removePick("sources", 5)
    run.movePick("sources", 0, 9)
    run.setPickChannel("lockin", 0, "")  # only an optional role can be left out
    run.setPickSetting("sources", 0, "nope", "1")
    run.setPickAtEnd("lockin", 0, "zero")  # the lock-in only keeps
    run.setPickAtEnd("sources", 0, "sideways")
    assert [(a, c) for a, c, _ in seen] == [
        ("addPick", "not-on-instruments"),
        ("addPick", "full"),
        ("addPick", "not-found"),
        ("removePick", "not-found"),
        ("movePick", "not-found"),
        ("setPickChannel", "not-optional"),
        ("setPickSetting", "not-found"),
        ("setPickAtEnd", "bad-at-end"),
        ("setPickAtEnd", "bad-at-end"),
    ]
    assert run.picks == before


def test_a_setting_and_an_at_end_of_a_pick_go_in_the_request(run_set: RunSet) -> None:
    control = open_lockin(run_set)
    run = run_set.run
    change(run_set, control, lambda: run.setPickSetting("sources", 1, "use", "inner"))
    change(run_set, control, lambda: run.setPickSetting("sources", 1, "start", "-2,5"))
    request = change(run_set, control, lambda: run.setPickAtEnd("sources", 1, "keep"))
    assert run.picks["sources"][1]["settings"]["start"] == "-2,5"
    assert run.picks["sources"][1]["atEnd"] == "keep"
    assert request.roles["sources"][1] == Pick(
        "sr830:aux1", {"use": "inner", "start": -2.5, "stop": 1.0, "points": 11}, "keep"
    )
    request = change(
        run_set, control, lambda: run.setPickChannel("sources", 1, "smu1:a")
    )
    assert request.roles["sources"][1].channel == "smu1:a"
    assert run.picks["sources"][1]["settings"]["start"] == "-2,5"  # settings stay


# hidden by `when`


def test_a_field_hidden_by_when_is_not_sent(run_set: RunSet) -> None:
    control = open_lockin(run_set)
    run = run_set.run
    assert "sources[0].start" in run.hidden and "sources[0].value" not in run.hidden
    request = change(
        run_set, control, lambda: run.setPickSetting("sources", 1, "use", "inner")
    )
    assert "sources[1].start" not in run.hidden and "sources[1].value" in run.hidden
    assert "sources[0].start" in run.hidden
    assert request.roles["sources"][1].settings == {
        "use": "inner",
        "start": 0.0,
        "stop": 1.0,
        "points": 11,
    }
    assert request.roles["sources"][0].settings == {"use": "fixed", "value": 0.0}


# the answer of the check


def test_a_plugins_problem_is_in_the_apps_language(run_set: RunSet) -> None:
    control = open_lockin(run_set)
    control.plugin_problems = [
        {"field": "sources[1]", "message": {"en": "Too hot", "it": "Troppo caldo"}},
        {"field": "frequency", "message": "Out of range"},
    ]
    run_set.base.context.language = "it"
    run_set.run.setName("x")
    until(lambda: run_set.run.problems, what="the problems")
    problems = run_set.run.problems
    assert {name: problem["code"] for name, problem in problems.items()} == {
        "sources[1]": "plugin-said",
        "frequency": "plugin-said",
    }
    assert problems["sources[1]"]["words"] == {"en": "Too hot", "it": "Troppo caldo"}
    assert problems["frequency"]["words"]["en"] == "Out of range"
    assert not run_set.run.canStart
    control.plugin_problems = []
    run_set.run.setName("y")
    until(lambda: run_set.run.problems == {}, what="no problems")
    until(lambda: run_set.run.canStart, what="Start on")


def test_the_plugins_error_turns_start_off(run_set: RunSet) -> None:
    control = open_lockin(run_set)
    until(lambda: run_set.run.canStart, what="Start on")
    assert run_set.run.pluginError is None
    error = {"type": "ValueError", "message": "boom", "file": "sweep.py", "line": 12}
    control.form_error = error
    run_set.run.setName("x")
    until(lambda: run_set.run.pluginError is not None, what="the error")
    assert run_set.run.pluginError == error
    assert not run_set.run.canStart
    control.form_error = None
    run_set.run.setName("y")
    until(lambda: run_set.run.pluginError is None, what="no error")
    until(lambda: run_set.run.canStart, what="Start on again")


def test_an_answer_to_an_older_request_is_dropped(run_set: RunSet) -> None:
    control = open_lockin(run_set)
    until(lambda: run_set.run.canStart, what="the opening form checked")
    gate, seen = threading.Event(), []

    def hook(request: Request) -> FormResult:
        seen.append(request)
        if len(seen) == 1:
            assert gate.wait(30)
            return FormResult(
                ({"field": "frequency", "message": "old", "code": "stale"},),
                None,
                None,
                request,
            )
        return FormResult((), None, None, request)

    control.form_hook = hook
    shown: list[dict] = []
    run_set.run.problemsChanged.connect(
        lambda: shown.append(dict(run_set.run.problems))
    )
    run_set.run.setName("a")
    until(lambda: len(seen) == 1, what="the first check out")
    run_set.run.setName("ab")
    gate.set()
    until(lambda: len(seen) == 2, what="the second check")
    until(lambda: not run_set.run.launching("check"), what="the checks done")
    assert seen[1].name == "ab"
    assert not any("frequency" in item for item in shown)
    assert run_set.run.problems == {}
    until(lambda: run_set.run.canStart, what="Start on")


# putting a request back


def test_the_instruments_moving_gives_an_untouched_form_the_new_channels(
    run_set: RunSet,
) -> None:
    from tests.run_support import set_instruments_roles

    open_lockin(run_set)
    set_instruments_roles(
        run_set,
        (*LOCKIN_INSTRUMENTS, instruments_role("sources[2]", "smu2:a", "DCSource")),
    )
    assert [p["channel"] for p in run_set.run.picks["sources"]][-1] == "smu2:a"
    run_set.run.removePick("sources", 0)
    set_instruments_roles(
        run_set, LOCKIN_INSTRUMENTS[:1]
    )  # the person chose: what is gone stays, flagged
    assert [p["channel"] for p in run_set.run.picks["sources"]] == [
        "sr830:aux1",
        "smu2:a",
    ]
    until(lambda: "sources" in run_set.run.problems, what="the problem")
    problem = run_set.run.problems["sources"]
    assert (problem["code"], problem["facts"]) == (
        "not-on-instruments",
        {"channels": ["sr830:aux1", "smu2:a"]},
    )
    offered = [r for r in run_set.run.experiment["roles"] if r["name"] == "sources"]
    assert offered[0]["offered"] == []
    until(
        lambda: requests(run_set.controls.control)[-1].roles["sources"] == (),
        what="no channel that is gone in the request",
    )


# the real core


def test_the_form_on_the_real_core_and_the_lockin_sweep_plugin(
    run_set: RunSet,
) -> None:
    run_set.base.context.control_factory = lambda live, folders, **kwargs: RunControl(
        live,
        [core_live.PLUGINS],
        settings=RunSettings(env=core_live.ENV),
        **kwargs,
    )
    enter_project(run_set.base)
    until(lambda: run_set.base.instruments.hub.control is not None, what="the control")
    until(lambda: run_set.experiments.offers, what="the offers")
    (offer,) = [o for o in run_set.experiments.offers if o["name"] == "Lock-in sweep"]
    run_set.experiments.open(offer["ref"])
    until(lambda: run_set.run.experiment.get("ref") == offer["ref"], what="the form")
    experiment = run_set.run.experiment
    roles = {r["name"]: r for r in experiment["roles"]}
    assert [roles[n]["shape"] for n in ("lockin", "sources", "meter")] == [
        "one",
        "list",
        "optional",
    ]
    assert roles["sources"]["max"] == 6
    assert {s["name"] for s in roles["sources"]["settings"]} == {
        "use",
        "value",
        "start",
        "stop",
        "points",
    }
    assert [g["name"] for g in experiment["headings"]] == ["Reference", "Timing"]
    # no instrument on these instruments: the core says so on the role, and no worker starts
    until(
        lambda: run_set.run.blocker.get("code") == "missing-role",
        what="the core's problems",
    )
    assert not run_set.run.canStart


def test_the_run_form_says_which_role_holds_each_channel(run_set: RunSet) -> None:
    control = open_lockin(run_set)
    until(lambda: run_set.run.canStart, what="Start on")
    wired(run_set)
    run_set.run.start()
    until(lambda: run_set.run.confirmation, what="the summary")
    run_set.run.confirmStart()
    until(lambda: control.called("start"), what="the start")
    (request,) = requests(control, "start")
    control.show(state="running", busy=True, experiment=LOCKIN, request=request)
    until(lambda: run_set.run.runForm["holds"], what="the run's channels")
    assert run_set.run.runForm["holds"] == {
        "sr830:ref": {"label": "Lock-in", "index": -1},
        "smu1:a": {"label": "Sources", "index": 0},
        "sr830:aux1": {"label": "Sources", "index": 1},
        "dmm:v": {"label": "Meter", "index": -1},
    }
    # the form is the next run's: what it picks says nothing of the going one
    run_set.run.movePick("sources", 1, 0)
    assert run_set.run.runForm["holds"]["smu1:a"] == {"label": "Sources", "index": 0}
    control.show(state="done", busy=False, experiment=LOCKIN, request=request)
    until(lambda: not run_set.run.runForm["holds"], what="nothing held any more")


def test_a_problem_shows_on_its_row_below_an_empty_one(run_set: RunSet) -> None:
    """The request names no empty row: its places are not the form's."""
    control = open_lockin(run_set)
    run = run_set.run
    change(run_set, control, lambda: run.addPick("sources", ""))
    last = len(run.picks["sources"]) - 1
    change(run_set, control, lambda: run.movePick("sources", last, 0))
    control.plugin_problems = [{"field": "sources[0].start", "message": "Too hot"}]
    run.setName("x")
    until(lambda: run.problems, what="the problem")
    assert list(run.problems) == ["sources[1].start"]


def test_a_plan_names_its_rows_below_an_empty_one(
    run_set: RunSet, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The preview's lines read their unit from the row's channel: a list's places as the
    request sends them are not the form's."""
    spec = replace(run_fake.lockin_spec(), plan=True)
    monkeypatch.setattr(run_fake, "lockin_spec", lambda: spec)
    control = open_lockin(run_set)
    run = run_set.run
    control.plan_hook = lambda request: PlanResult(
        {"sources[0]": (0.0, 1.0)}, {"sources[0]": 2}, request=request
    )
    change(run_set, control, lambda: run.addPick("sources", ""))
    last = len(run.picks["sources"]) - 1
    change(run_set, control, lambda: run.movePick("sources", last, 0))
    until(lambda: run.plan, what="the plan")
    assert list(run.plan["levels"]) == ["sources[1]"]
    assert list(run.plan["counts"]) == ["sources[1]"]
