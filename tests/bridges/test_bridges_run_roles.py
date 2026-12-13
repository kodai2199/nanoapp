"""The Run bridge's form of M6.4: roles and their picks, settings, groups, `when`, the plugin's own
problems and error, the Writes line (step 6a). Fake control and bench roles; one test on the real
core with the lock-in sweep test plugin."""

from __future__ import annotations

import threading
from typing import Any

from tools.fakes import run as run_fake
from core_support import live as core_live
from nanoapp_core.formcheck import FormResult, Pick, check_roles
from nanoapp_core.runcontrol import Request, RunControl
from nanoapp_core.runner import RunSettings

from tests.bridges_support import enter_project, until
from tests.run_support import (
    collect_refusals,
    LOCKIN_BENCH,
    RunSet,
    bench_role,
    open_lockin,
    open_project,
)
from tools.fakes.run import make_offer
from nanoapp_sdk.problem import Problem
from nanoapp_sdk.spec import ParamSpec

pytest_plugins = ("tests.bridges_support", "tests.run_support")

LOCKIN = run_fake.LOCKIN
OFFERED = {
    "lockin": ["sr830:ref"],
    "sources": ["smu1:a", "sr830:aux1"],
    "meter": ["dmm:v"],
}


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


def core_rule(control: Any) -> None:
    """The control's form answers with the core's own rule on the picks (`check_roles`)."""
    decls = run_fake.lockin_spec().roles

    def hook(request: Request) -> FormResult:
        _, found = check_roles(decls, OFFERED, request.roles or {})
        return FormResult(tuple(found), None, None, request)

    control.form_hook = hook


# the experiment map


def test_the_experiment_gives_roles_with_their_settings_and_offered_channels(
    run_set: RunSet,
) -> None:
    open_lockin(run_set)
    roles = {r["name"]: r for r in run_set.run.experiment["roles"]}
    assert list(roles) == ["lockin", "sources", "meter"]
    lockin, sources, meter = roles["lockin"], roles["sources"], roles["meter"]
    assert (lockin["label"], lockin["kind"], lockin["kindLabel"]) == (
        "Lock-in",
        "LockIn",
        "Lock-in",
    )
    assert (lockin["shape"], lockin["min"], lockin["max"]) == ("one", 1, 1)
    assert lockin["atEnds"] == ["keep"]  # the role allows both, the kind only keeps
    assert (sources["shape"], sources["min"], sources["max"]) == ("list", 0, 6)
    assert sources["label"] == "Sources" and sources["kindLabel"] == "DC source"
    assert sources["atEnds"] == ["zero", "keep"]
    assert (meter["shape"], meter["min"], meter["max"]) == ("optional", 0, 1)
    assert [o["channel"] for o in sources["offered"]] == ["smu1:a", "sr830:aux1"]
    assert sources["offered"][1]["instrument"] == "sr830"
    assert [s["name"] for s in sources["settings"]] == [
        "use",
        "value",
        "start",
        "stop",
        "points",
    ]
    by_name = {s["name"]: s for s in sources["settings"]}
    assert by_name["use"]["kind"] == "choice" and by_name["use"]["when"] is None
    assert by_name["start"]["when"] == {"name": "use", "values": ["inner", "outer"]}
    assert by_name["start"]["unit"] == "V" and by_name["start"]["group"] == ""
    assert by_name["points"]["kind"] == "integer" and by_name["points"]["max"] == 201
    assert lockin["settings"] == [] and meter["offered"][0]["channel"] == "dmm:v"


def test_a_role_offers_only_the_channels_the_bench_has_usable(run_set: RunSet) -> None:
    bench = (
        *LOCKIN_BENCH[:2],
        bench_role("sources[1]", "sr830:aux1", "DCSource", missing="not-on-this-pc"),
        bench_role("meter", "", "Voltmeter"),  # not bound
        LOCKIN_BENCH[0] | {"name": "other", "role": "other"},
    )
    open_lockin(run_set, bench)
    roles = {r["name"]: r for r in run_set.run.experiment["roles"]}
    assert [o["channel"] for o in roles["sources"]["offered"]] == ["smu1:a"]
    assert roles["meter"]["offered"] == []
    assert list(run_set.run.picks) == ["lockin", "sources", "meter"]
    assert run_set.run.picks["meter"] == []  # an optional role without a channel: None


def test_parameters_carry_group_when_and_groups_come_in_order(run_set: RunSet) -> None:
    open_lockin(run_set)
    experiment = run_set.run.experiment
    by_name = {p["name"]: p for p in experiment["parameters"]}
    assert [by_name[n]["group"] for n in ("frequency", "harmonic", "tau", "wait")] == [
        "Reference",
        "Reference",
        "Timing",
        "Timing",
    ]
    assert by_name["frequency"]["when"] is None
    assert experiment["groups"] == [
        {"name": "Reference", "label": "Reference", "folded": False},
        {"name": "Timing", "label": "Timing", "folded": True},
    ]
    run_set.base.context.language = "it"
    run_set.run.relabel()
    experiment = run_set.run.experiment
    assert [g["label"] for g in experiment["groups"]] == ["Reference", "Tempi"]
    assert [g["name"] for g in experiment["groups"]] == ["Reference", "Timing"]
    by_name = {r["name"]: r for r in experiment["roles"]}
    assert by_name["sources"]["label"] == "Sorgenti"


def test_a_file_parameter_says_its_suffixes_and_largest_size(run_set: RunSet) -> None:
    file = {"name": "volts", "type": "file", "suffixes": [".csv"], "max_kb": 512}
    offering(run_set, make_offer(parameters=(file,)))
    run_set.experiments.open("plug:mod:exp")
    until(lambda: run_set.run.experiment.get("parameters"), what="the form")
    (volts,) = run_set.run.experiment["parameters"]
    assert (volts["kind"], volts["suffixes"], volts["maxKb"]) == ("file", [".csv"], 512)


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


def test_a_list_role_starts_with_every_bench_channel_up_to_its_largest(
    run_set: RunSet,
) -> None:
    many = tuple(bench_role(f"sources[{n}]", f"smu{n}:a", "DCSource") for n in range(8))
    open_lockin(run_set, (LOCKIN_BENCH[0], *many))
    assert [p["channel"] for p in run_set.run.picks["sources"]] == [
        f"smu{n}:a" for n in range(6)
    ]


def test_the_start_sends_the_picks_in_the_request(run_set: RunSet) -> None:
    control = open_lockin(run_set)
    until(lambda: run_set.run.canStart, what="Start on")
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


def test_a_form_without_roles_to_pick_sends_none(run_set: RunSet) -> None:
    control = open_project(run_set)
    run_set.experiments.open("plug:mod:exp")
    until(lambda: run_set.run.folderName, what="the check")
    assert run_set.run.picks == {"gate": [], "drain": []}  # no channel on the bench
    assert requests(control)[-1].roles is None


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
    )  # not the bench's


def test_a_slot_that_cannot_do_it_says_why_and_changes_nothing(run_set: RunSet) -> None:
    open_lockin(run_set)
    run = run_set.run
    seen = collect_refusals(run.refusedProblem)
    before = dict(run.picks)
    run.addPick("sources", "nowhere:x")  # not a bench channel of the role
    run.addPick("lockin", "sr830:ref")  # a one-channel role already has it
    run.addPick("nothing", "sr830:ref")
    run.removePick("sources", 5)
    run.movePick("sources", 0, 9)
    run.setPickChannel("lockin", 0, "")  # only an optional role can be left out
    run.setPickSetting("sources", 0, "nope", "1")
    run.setPickAtEnd("lockin", 0, "zero")  # the lock-in only keeps
    run.setPickAtEnd("sources", 0, "sideways")
    assert [(a, c) for a, c, _ in seen] == [
        ("addPick", "not-on-bench"),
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


def test_an_optional_role_is_a_channel_or_none(run_set: RunSet) -> None:
    control = open_lockin(run_set)
    run = run_set.run
    request = change(run_set, control, lambda: run.setPickChannel("meter", 0, ""))
    assert run.picks["meter"] == [] and request.roles["meter"] is None
    request = change(run_set, control, lambda: run.addPick("meter", "dmm:v"))
    assert request.roles["meter"] == Pick("dmm:v", {}, None)
    request = change(run_set, control, lambda: run.setPickChannel("meter", 0, "dmm:v"))
    assert run.picks["meter"][0]["channel"] == "dmm:v"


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


def test_a_text_that_is_no_number_goes_on_as_typed_for_the_core_to_refuse(
    run_set: RunSet,
) -> None:
    control = open_lockin(run_set)
    change(
        run_set,
        control,
        lambda: run_set.run.setPickSetting("sources", 0, "use", "inner"),
    )
    request = change(
        run_set,
        control,
        lambda: run_set.run.setPickSetting("sources", 0, "start", "abc"),
    )
    assert request.roles["sources"][0].settings["start"] == "abc"


def test_the_cores_codes_reach_the_field_the_sdk_names(run_set: RunSet) -> None:
    control = open_lockin(run_set)
    core_rule(control)
    run = run_set.run
    change(run_set, control, lambda: run.addPick("sources", "smu1:a"))
    until(lambda: run.problems.get("sources[2]"), what="the problem")
    assert list(run.problems) == ["sources[2]"]
    problem = run.problems["sources[2]"]
    assert (problem["code"], problem["facts"]) == (
        "used-twice",
        {"channel": "smu1:a", "holder": "sources[0]"},
    )
    assert problem["words"]["en"] == "this channel is already used"
    assert run.blocker["code"] == "field"
    assert run.blocker["facts"]["field"] == "sources[2]"
    change(run_set, control, lambda: run.removePick("sources", 2))
    change(run_set, control, lambda: run.setPickSetting("sources", 1, "use", "inner"))
    change(run_set, control, lambda: run.setPickSetting("sources", 1, "points", "1"))
    until(lambda: "sources[1].points" in run.problems, what="the setting's problem")
    assert run.problems["sources[1].points"]["code"] == "below-min"
    assert not run.canStart
    change(run_set, control, lambda: run.setPickSetting("sources", 1, "points", "5"))
    until(lambda: run.problems == {}, what="no problem")
    for _ in range(5):
        change(run_set, control, lambda: run.addPick("sources", "smu1:a"))
    until(lambda: "sources" in run.problems, what="too many")
    assert run.problems["sources"]["code"] == "too-many"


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


def test_a_parameter_hidden_by_when_is_not_sent_either(run_set: RunSet) -> None:
    parameters = (
        {"name": "mode", "type": "str", "choices": ["a", "b"], "default": "a"},
        {
            "name": "vds",
            "type": "float",
            "default": 0.1,
            "when": {"name": "mode", "values": ["b"]},
        },
        {"name": "n", "type": "int", "default": 3},
    )
    control = offering(run_set, make_offer(parameters=parameters))
    run_set.experiments.open("plug:mod:exp")
    until(lambda: run_set.run.folderName, what="the check")
    assert run_set.run.hidden == ["vds"]
    assert requests(control)[-1].values == {"mode": "a", "n": "3"}
    request = change(run_set, control, lambda: run_set.run.setValue("mode", "b"))
    assert run_set.run.hidden == [] and request.values["vds"] == "0.1"
    assert run_set.run.values["vds"] == "0.1"  # the form keeps what it holds


# the answer of the check


def test_core_problems_are_keyed_by_field_with_their_detail(run_set: RunSet) -> None:
    control = open_lockin(run_set)
    control.problems = {
        "sources[1].start": Problem("below-min", {"min": -1.0, "unit": "V"})
    }
    run_set.run.setName("x")
    until(lambda: run_set.run.problems, what="the problem")
    assert list(run_set.run.problems) == ["sources[1].start"]
    problem = run_set.run.problems["sources[1].start"]
    assert (problem["code"], problem["facts"]) == (
        "below-min",
        {"min": -1.0, "unit": "V"},
    )
    assert run_set.run.blocker["code"] == "field"
    assert run_set.run.blocker["facts"]["field"] == "sources[1].start"
    assert not run_set.run.canStart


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


def test_the_layouts_columns_are_what_the_run_writes(run_set: RunSet) -> None:
    control = open_lockin(run_set)
    assert run_set.run.columns == []
    control.layout = run_fake.lockin_layout()
    run_set.run.setName("x")
    until(lambda: run_set.run.columns, what="the columns")
    assert run_set.run.columns == [
        {"name": "gate", "label": "gate", "unit": "V"},
        {"name": "X", "label": "X", "unit": "V"},
        {"name": "Y", "label": "Y", "unit": "V"},
    ]
    control.layout = None
    run_set.run.setName("y")
    until(lambda: run_set.run.columns == [], what="no columns")


def test_a_kept_blocker_keeps_its_detail(run_set: RunSet) -> None:

    control = open_lockin(run_set)
    control.blockers = (
        Problem(
            "kept",
            {"role": "sources[0]", "channel": "smu1:a", "value": 0.5, "unit": "V"},
        ),
    )
    run_set.run.setName("x")
    until(lambda: run_set.run.blocker, what="the blocker")
    blocker = run_set.run.blocker
    assert (blocker["code"], blocker["facts"]) == (
        "kept",
        {"role": "sources[0]", "channel": "smu1:a", "value": 0.5, "unit": "V"},
    )
    assert not run_set.run.canStart


def test_an_answer_to_an_older_request_is_dropped(run_set: RunSet) -> None:
    control = open_lockin(run_set)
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


def test_a_request_put_back_restores_the_picks_settings_and_at_end(
    run_set: RunSet,
) -> None:
    open_lockin(run_set)
    request = Request(
        LOCKIN,
        {"frequency": "200"},
        "again",
        "S1",
        "",
        roles={
            "lockin": Pick("sr830:ref", {}, "keep"),
            "sources": (
                Pick(
                    "sr830:aux1",
                    {"use": "inner", "start": 0.5, "stop": 2.0, "points": 21},
                    "keep",
                ),
            ),
            "meter": None,
        },
    )
    assert run_set.run.fill_form(request) is None
    assert run_set.run.picks["sources"] == [
        {
            "channel": "sr830:aux1",
            "settings": {
                "use": "inner",
                "value": "0",
                "start": "0.5",
                "stop": "2",
                "points": "21",
            },
            "atEnd": "keep",
            "atEndDefault": "zero",
        }
    ]
    assert run_set.run.picks["meter"] == [] and run_set.run.values["frequency"] == "200"
    back = run_set.run.present_request()
    assert back is not None and back.roles == request.roles


def test_a_pick_the_bench_no_longer_has_is_dropped_and_shown(run_set: RunSet) -> None:
    open_lockin(run_set)
    request = Request(
        LOCKIN,
        {},
        roles={
            "sources": (
                Pick("smu1:a", {}, "zero"),
                Pick("gone:ch", {}, "zero"),
            ),
        },
    )
    assert run_set.run.fill_form(request) is None
    assert [p["channel"] for p in run_set.run.picks["sources"]] == ["smu1:a"]
    until(lambda: "sources" in run_set.run.problems, what="the problem")
    problem = run_set.run.problems["sources"]
    assert (problem["code"], problem["facts"]) == (
        "not-on-bench",
        {"channels": ["gone:ch"]},
    )
    assert not run_set.run.canStart
    run_set.run.addPick(
        "sources", "sr830:aux1"
    )  # the person goes on: the problem is theirs now
    until(lambda: "sources" not in run_set.run.problems, what="it cleared")


def test_the_bench_moving_gives_an_untouched_form_the_new_channels(
    run_set: RunSet,
) -> None:
    from tests.run_support import set_bench_roles

    open_lockin(run_set)
    set_bench_roles(
        run_set, (*LOCKIN_BENCH, bench_role("sources[2]", "smu2:a", "DCSource"))
    )
    assert [p["channel"] for p in run_set.run.picks["sources"]][-1] == "smu2:a"
    run_set.run.removePick("sources", 0)
    set_bench_roles(
        run_set, LOCKIN_BENCH[:1]
    )  # the person chose: what is gone stays, flagged
    assert [p["channel"] for p in run_set.run.picks["sources"]] == [
        "sr830:aux1",
        "smu2:a",
    ]
    until(lambda: "sources" in run_set.run.problems, what="the problem")
    problem = run_set.run.problems["sources"]
    assert (problem["code"], problem["facts"]) == (
        "not-on-bench",
        {"channels": ["sr830:aux1", "smu2:a"]},
    )
    offered = [r for r in run_set.run.experiment["roles"] if r["name"] == "sources"]
    assert offered[0]["offered"] == []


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
    until(lambda: run_set.base.bench.hub.control is not None, what="the control")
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
    assert [g["name"] for g in experiment["groups"]] == ["Reference", "Timing"]
    # no instrument on this bench: the core says so on the role, and no worker starts
    until(lambda: run_set.run.problems, what="the core's problems")
    assert run_set.run.problems["lockin"]["code"] == "no-bench-channel"
    assert not run_set.run.canStart


def test_an_accepted_answer_gives_the_live_plots_its_layout(run_set: RunSet) -> None:
    control = open_lockin(run_set)
    given: list[tuple[str, Any]] = []
    run_set.run.use_layout = lambda ref, layout: given.append((ref, layout))  # type: ignore[method-assign]
    control.layout = run_fake.lockin_layout()
    run_set.run.setName("x")
    until(lambda: given, what="the layout given")
    assert given[-1] == (LOCKIN, control.layout)


def test_a_group_starts_open_unless_the_author_flagged_it_folded() -> None:
    from nanoapp.bridges.run.fields import _groups

    advanced = {"en": "Advanced", "it": "Avanzate"}
    specs = [
        ParamSpec("a", "float", group="Reference"),
        ParamSpec("b", "float", group=advanced, folded=True),
        ParamSpec("c", "float", group=advanced, folded=True),
        ParamSpec("d", "float", group="Timing"),
        ParamSpec("e", "float"),
    ]
    assert _groups(specs, [], "it") == [
        {"name": "Reference", "label": "Reference", "folded": False},
        {"name": "Advanced", "label": "Avanzate", "folded": True},
        {"name": "Timing", "label": "Timing", "folded": False},
    ]


def test_a_choice_carries_its_labels_in_the_apps_language_aligned_with_its_values(
    run_set: RunSet,
) -> None:
    open_lockin(run_set)
    use = next(
        s for s in run_set.run.experiment["roles"][1]["settings"] if s["name"] == "use"
    )
    reference = next(
        p for p in run_set.run.experiment["parameters"] if p["name"] == "reference"
    )
    assert use["choices"] == ["fixed", "inner", "outer"]  # what is sent stays the value
    assert use["choiceLabels"] == ["Fixed", "Inner", "Outer"]
    assert reference["choiceLabels"] == ["Internal", "External"]
    run_set.base.context.language = "it"
    run_set.run.relabel()
    sources = next(r for r in run_set.run.experiment["roles"] if r["name"] == "sources")
    use = next(s for s in sources["settings"] if s["name"] == "use")
    assert use["choiceLabels"] == ["Fisso", "Interno", "Esterno"]
    assert use["choices"] == ["fixed", "inner", "outer"]


def test_a_choice_without_a_label_shows_its_text(run_set: RunSet) -> None:
    spec = {
        "name": "mode",
        "type": "str",
        "choices": ["a", "b", 3],
        "choice_labels": {"b": {"en": "Bee", "it": "Ape"}},
        "default": "a",
    }
    offering(run_set, make_offer(parameters=(spec,)))
    run_set.experiments.open("plug:mod:exp")
    until(lambda: run_set.run.experiment.get("parameters"), what="the form")
    (mode,) = run_set.run.experiment["parameters"]
    assert mode["choices"] == ["a", "b", "3"]
    assert mode["choiceLabels"] == ["a", "Bee", "3"]
