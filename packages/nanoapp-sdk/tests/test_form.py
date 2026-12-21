"""M6.4 F5, F6, F9: the form an experiment's check, layout and confirm see; the field at fault; hidden fields."""

import hashlib

import pytest

from nanoapp_sdk import (
    File,
    Noted,
    Layout,
    Param,
    ParameterError,
    Plot,
    Role,
    Roles,
    Settings,
    driver,
    experiment,
    kinds,
    testing,
)
from nanoapp_sdk.declare.form import (
    PluginError,
    build_form,
    checked as problems_and_notes,
    collect_form,
    run_check,
    run_confirm,
    run_layout,
)
from nanoapp_sdk.runtime.control import Control
from nanoapp_sdk.runtime.engine import execute
from sdk_support import DC, refused_parameter as refused


class Source(Settings):
    use: str = Param("fixed", choices=("fixed", "inner"))
    value: float = Param(0.0, unit="V", when=("use", "fixed"))


def make(check=None, layout=None, confirm=None):
    options = {"name": "Mix", "check": check, "layout": layout, "confirm": confirm}
    if layout is None:
        options["columns"] = {"x": "V"}

    @experiment(**options)
    def mix(
        run,
        gate: DC,
        probe: kinds.SourceMeter | None = None,
        sources: list[DC] = Roles(min=1, max=3, each=Source),
        top: float = Param(1.0, unit="V", min=0, max=5),
        trim: float = Param(0.0, when=("top", [2.0])),
        table: File = Param(suffixes=(".csv",), when=("top", [2.0])),
    ):
        pass

    return mix.__nanoapp__


def pick(channel, kind="DC", **settings):
    return {"channel": channel, "kind": kind, "settings": settings}


ROLES = {
    "gate": pick("Rack:c1"),
    "probe": None,
    "sources": [pick("Rack:c2", use="inner"), pick("Rack:c3", value=0.5)],
}


# --- build_form -----------------------------------------------------------------------


def test_picks_carry_checked_settings_with_hidden_ones_left_out():
    form = build_form(make(), None, ROLES)
    first, second = form.sources
    assert isinstance(first.settings, Source)
    assert first.settings.use == "inner"
    with pytest.raises(AttributeError):
        first.settings.value  # hidden: use is not "fixed"
    assert (second.settings.use, second.settings.value) == ("fixed", 0.5)


def test_a_hidden_parameter_is_none_and_a_file_parameter_is_a_file():
    form = build_form(make(), None, ROLES)
    assert form.trim is None and form.table is None
    wire = {"name": "v.csv", "data": "MSwyCg=="}
    form = build_form(make(), {"top": 2.0, "table": wire}, ROLES)
    assert isinstance(form.table, File) and form.table.text == "1,2\n"


def test_an_optional_role_may_be_left_out_and_a_given_one_is_a_pick():
    roles = dict(ROLES)
    del roles["probe"]
    assert build_form(make(), None, roles).probe is None
    roles["probe"] = pick("Rack:c4", kind="SourceMeter")
    assert build_form(make(), None, roles).probe.channel == "Rack:c4"


def test_an_unknown_attribute_says_what_the_form_has():
    form = build_form(make(), None, ROLES)
    with pytest.raises(AttributeError) as caught:
        form.nothing
    assert "nothing" in str(caught.value) and "top" in str(caught.value)


def test_a_required_role_must_be_picked():
    roles = {k: v for k, v in ROLES.items() if k != "gate"}
    assert "'gate'" in refused(lambda: build_form(make(), None, roles))
    roles["gate"] = None
    assert "'gate'" in refused(lambda: build_form(make(), None, roles))


def test_a_list_is_counted_against_min_and_max():
    one = dict(ROLES, sources=[])
    assert "'sources'" in refused(lambda: build_form(make(), None, one))
    four = dict(ROLES, sources=[pick(f"Rack:c{i}") for i in range(4)])
    text = refused(lambda: build_form(make(), None, four))
    assert "'sources'" in text and "3" in text


def test_a_shape_that_does_not_fit_the_role_is_refused():
    assert "'gate'" in refused(
        lambda: build_form(make(), None, dict(ROLES, gate=[pick("x")]))
    )
    assert "'sources'" in refused(
        lambda: build_form(make(), None, dict(ROLES, sources=pick("x")))
    )


def test_bad_settings_are_refused_naming_the_pick():
    bad = dict(ROLES, sources=[pick("Rack:c2", use="outer")])
    text = refused(lambda: build_form(make(), None, bad))
    assert "sources[0]" in text and "use" in text
    plain = dict(ROLES, gate=pick("Rack:c1", use="inner"))
    assert "'gate'" in refused(lambda: build_form(make(), None, plain))


# --- field keys -------------------------------------------------------------------------


def test_field_keys_for_parameters_roles_and_picks():
    form = build_form(make(), None, ROLES)
    assert form.field("top") == "top"
    assert form.field("gate") == "gate"
    assert form.field("sources") == "sources"
    assert form.gate.field() == "gate"
    first = form.sources[0]
    assert first.field() == "sources[0]"
    assert first.field("use") == "sources[0].use"
    assert form.sources[1].field("value") == "sources[1].value"
    with pytest.raises(KeyError):
        form.field("nothing")
    with pytest.raises(KeyError):
        first.field("nothing")


def test_a_single_role_with_settings_gives_dotted_keys():
    @experiment(name="One", columns={"x": ""})
    def one(run, gate: DC = Role(each=Source)):
        pass

    form = build_form(one.__nanoapp__, None, {"gate": pick("Rack:c1")})
    assert form.gate.field("use") == "gate.use"
    assert form.gate.settings.use == "fixed"


# --- check ---------------------------------------------------------------------------------


def checked(returned, spec=None):
    spec = spec or make(check=lambda form: returned)
    return run_check(spec, build_form(spec, None, ROLES))


def test_check_sees_the_form_and_uses_its_field_keys():
    def check(form):
        if form.sources[0].settings.use == "inner":
            return {form.sources[0].field("use"): "no inner source here"}

    spec = make(check=check)
    assert run_check(spec, build_form(spec, None, ROLES)) == [
        {"field": "sources[0].use", "message": "no inner source here"}
    ]


def test_a_message_may_be_a_language_dict_with_english():
    said = {"en": "Too high", "it": "Troppo alto"}
    assert checked({"top": said}) == [{"field": "top", "message": said}]
    with pytest.raises(PluginError) as caught:
        checked({"top": {"it": "Troppo"}})
    assert "en" in str(caught.value)


def test_an_unknown_field_is_the_plugins_error():
    with pytest.raises(PluginError) as caught:
        checked({"tpo": "typo"})
    assert str(caught.value) == "check returned an unknown field 'tpo'"
    assert caught.value.error.message == "check returned an unknown field 'tpo'"
    assert caught.value.error.file.endswith("test_form.py")


def test_a_check_that_returns_something_else_is_the_plugins_error():
    with pytest.raises(PluginError) as caught:
        checked(42)
    assert "check" in str(caught.value)


def test_an_exception_in_check_is_reported_with_the_authors_file_and_line():
    def check(form):
        return 1 / 0  # MARK check

    spec = make(check=check)
    with pytest.raises(PluginError) as caught:
        run_check(spec, build_form(spec, None, ROLES))
    error = caught.value.error
    assert error.type == "ZeroDivisionError"
    assert error.file.endswith("test_form.py")
    lines = open(error.file, encoding="utf-8").read().splitlines()
    assert "MARK check" in lines[error.line - 1]


# --- layout ----------------------------------------------------------------------------------


def test_layout_gets_the_form_and_returns_a_checked_layout():
    def layout(form):
        columns = {f"v{p.index}": "V" for p in form.sources}
        return Layout(columns, plots=[Plot("v0", ["v1"])])

    spec = make(layout=layout)
    result = run_layout(spec, build_form(spec, None, ROLES))
    assert isinstance(result, Layout)
    assert list(result.columns) == ["v0", "v1"]


def test_a_layout_function_must_return_a_layout():
    spec = make(layout=lambda form: {"x": "V"})
    with pytest.raises(PluginError) as caught:
        run_layout(spec, build_form(spec, None, ROLES))
    assert str(caught.value) == "layout must return Layout(columns, plots)"


def test_an_exception_in_layout_is_reported_with_the_authors_file_and_line():
    def layout(form):
        return form.nothing  # MARK layout

    spec = make(layout=layout)
    with pytest.raises(PluginError) as caught:
        run_layout(spec, build_form(spec, None, ROLES))
    error = caught.value.error
    assert error.type == "AttributeError"
    lines = open(error.file, encoding="utf-8").read().splitlines()
    assert "MARK layout" in lines[error.line - 1]


# --- confirm ---------------------------------------------------------------------------------


def test_confirm_gives_lines_texts_or_language_dicts():
    assert run_confirm(make(), build_form(make(), None, ROLES)) == []
    said = {"en": "Sweep", "it": "Scansione"}
    spec = make(confirm=lambda form: [f"top {form.top} V", said])
    assert run_confirm(spec, build_form(spec, None, ROLES)) == ["top 1.0 V", said]
    none = make(confirm=lambda form: None)
    assert run_confirm(none, build_form(none, None, ROLES)) == []


def test_confirm_must_return_a_list_of_lines():
    spec = make(confirm=lambda form: "one line")
    with pytest.raises(PluginError) as caught:
        run_confirm(spec, build_form(spec, None, ROLES))
    assert "confirm" in str(caught.value)


def test_an_exception_in_confirm_is_the_plugins_error():
    def confirm(form):
        raise RuntimeError("no summary")

    spec = make(confirm=confirm)
    with pytest.raises(PluginError) as caught:
        run_confirm(spec, build_form(spec, None, ROLES))
    assert caught.value.error.type == "RuntimeError"
    assert caught.value.error.message == "no summary"


# --- the field at fault ----------------------------------------------------------------


class BoundedSource(Settings):
    use: str = Param("fixed", choices=("fixed", "inner"))
    value: float = Param(0.0, unit="V", min=0, max=5, when=("use", "fixed"))


def make_rev(check=None):
    @experiment(name="Rev", columns={"x": "V"}, check=check)
    def rev(
        run,
        gate: DC = Role(at_end=("keep", "zero")),
        sources: list[DC] = Roles(min=1, max=2, each=BoundedSource),
        x: float = Param(1.0, max=5),
        table: File = Param(suffixes=(".csv",), max_kb=5),
        trim: float = Param(0.0, max=1, when=("x", [2.0])),
    ):
        pass

    return rev.__nanoapp__


def pick_flat(channel, kind="DC", **more):
    return {"channel": channel, "kind": kind, **more}


FILE = {"name": "a.csv", "data": "MQ==", "sha256": hashlib.sha256(b"1").hexdigest()}
REV_ROLES = {"gate": pick_flat("R:1"), "sources": [pick_flat("R:2")]}


def fields(problems):
    return [p["field"] for p in problems]


def test_the_blame_goes_to_the_parameter_at_fault_not_to_the_first_key():
    spec = make_rev()
    _form, problems = collect_form(spec, {"x": 2}, REV_ROLES)  # the file is missing
    assert fields(problems) == ["table"]
    with pytest.raises(ParameterError) as caught:
        build_form(spec, {"x": 2}, REV_ROLES)
    assert caught.value.field == "table"
    _form, problems = collect_form(spec, {"x": 9, "table": FILE, "zz": 1}, REV_ROLES)
    assert fields(problems) == ["zz", "x"]


def test_every_parameter_and_role_problem_is_listed_in_order():
    spec = make_rev()
    roles = {
        "gate": pick_flat("R:1", kind="Other"),
        "sources": [pick_flat("R:2", settings={"value": 9}), "junk", pick_flat("R:3")],
        "ghost": None,
    }
    form, problems = collect_form(spec, {"x": 9}, roles)
    assert form is None
    assert fields(problems) == [
        "x",
        "table",
        "ghost",
        "gate",
        "sources",
        "sources[0].value",
        "sources[1]",
    ]


def test_an_at_end_the_role_does_not_allow_is_a_problem_on_the_pick():
    spec = make_rev()
    roles = {"gate": pick_flat("R:1", at_end="park"), "sources": [pick_flat("R:2")]}
    _form, problems = collect_form(spec, {"table": FILE}, roles)
    assert fields(problems) == ["gate"] and "park" in problems[0]["message"]


@pytest.mark.parametrize("bad", [5, None])
def test_a_field_that_is_not_text_is_the_unknown_field_error(bad):
    def check(form):
        return [(bad, "message")]

    spec = make_rev(check)
    form = build_form(spec, {"table": FILE}, REV_ROLES)
    with pytest.raises(PluginError) as caught:
        run_check(spec, form)
    assert "unknown field" in str(caught.value)
    assert caught.value.error.file.endswith("test_form.py")
    assert caught.value.error.line == check.__code__.co_firstlineno


# --- hidden fields -----------------------------------------------------------------------


class StartSource(Settings):
    use: str = Param("fixed", choices=("fixed", "inner"))
    start: float = Param(0.0, unit="V", when=("use", "inner"))


@driver(name="Rack", channels=("c1",))
class Rack(DC):
    def connect(self, address=None):
        pass

    def set_level(self, channel, volts):
        pass

    def level(self, channel):
        return 0.0


def make_hid(check):
    @experiment(name="Hid", columns={"x": "V"}, check=check)
    def hid(
        run,
        sources: list[DC] = Roles(max=2, each=StartSource),
        mode: str = Param("a", choices=("a", "b")),
        g: float = Param(1.0, when=("mode", "b")),
    ):
        run.emit(x=1.0)

    return hid


def test_run_check_drops_a_problem_on_a_hidden_role_setting():
    def check(form):
        return {form.sources[0].field("start"): "bad"}

    spec = make_hid(check).__nanoapp__
    form, problems = collect_form(spec, {}, {"sources": [pick("R:1", use="fixed")]})
    assert problems == [] and run_check(spec, form) == []
    shown = {"sources": [pick("R:1", use="inner")]}
    form, _ = collect_form(spec, {}, shown)
    assert [p["field"] for p in run_check(spec, form)] == ["sources[0].start"]


def test_the_layout_is_called_once_per_run_and_its_columns_are_the_runs():
    calls = []

    def layout(form):
        calls.append(1)  # not deterministic: a new name each call
        return Layout({f"c{len(calls)}": "V"})

    @experiment(name="Once", layout=layout, check=lambda form: None)
    def once(run, out: DC):
        run.emit(c1=1.0)  # the first call's column: the one checked

    events = []
    result = execute(
        once.__nanoapp__,
        None,
        {"out": (Rack(), "c1")},
        None,
        Control(),
        on_event=lambda kind, payload: events.append(kind),
    )
    assert calls == [1]
    assert result.state == "done", result.error
    assert list(result.layout.columns) == ["c1"] and events.count("layout") == 1


def test_a_layout_without_a_check_is_also_called_once():
    calls = []

    def layout(form):
        calls.append(1)
        return Layout({"x": "V"})

    @experiment(name="Once", layout=layout)
    def once(run):
        run.emit(x=1.0)

    assert testing.start(once).wait().state == "done"
    assert calls == [1]


def test_pick_carries_limits():
    roles = {
        **ROLES,
        "gate": {**pick("Rack:c1"), "limits": {"max_voltage": 5.0, "max_edge": 1.0}},
    }
    form = build_form(make(), None, roles)
    assert dict(form.gate.limits) == {"max_voltage": 5.0, "max_edge": 1.0}
    assert dict(form.sources[0].limits) == {}  # none sent: empty, not missing
    with pytest.raises(TypeError):
        form.gate.limits["max_voltage"] = 99.0  # read-only


def test_pick_carries_the_model_and_switches_read_only():
    facts = {
        "model": "Keithley 2450",
        "label": "rack · c1 — back gate",
        "switches": {
            "output_check": {"label": {"en": "Stop", "it": "Ferma"}, "on": True}
        },
    }
    form = build_form(make(), None, {**ROLES, "gate": {**pick("Rack:c1"), **facts}})
    assert form.gate.model == "Keithley 2450"
    assert form.gate.label == "rack · c1 — back gate"
    assert form.sources[0].label is None
    assert form.gate.switches["output_check"]["on"] is True
    assert dict(form.gate.switches["output_check"]["label"]) == {
        "en": "Stop",
        "it": "Ferma",
    }
    assert form.sources[0].model is None and dict(form.sources[0].switches) == {}
    with pytest.raises(TypeError):
        form.gate.switches["output_check"]["on"] = False
    with pytest.raises(TypeError):
        form.gate.switches["other"] = {}


def test_testing_gives_a_pick_its_driver_facts():
    from sdk_support import DC

    from nanoapp_sdk import Switch, driver

    @driver(
        name={"en": "Checked meter", "it": "Misuratore"},
        channels=("a", "b"),
        switches={
            "check": Switch("Stop on off"),
            "alt": Switch({"en": "Alt"}, default=True),
        },
    )
    class Meter(DC):
        def connect(self, address=None):
            pass

        def set_level(self, channel, volts):
            pass

        def level(self, channel):
            return 0.0

    seen = []

    @experiment(
        name="Look",
        columns={"x": "V"},
        confirm=lambda form: seen.append(form.out) or [],
    )
    def look(run, out: DC):
        run.emit(x=0.0)

    testing.confirm(
        look, roles={"out": (Meter(), "a")}, switches={"out": {"check": True}}
    )
    (pick_,) = seen
    assert pick_.model == "Checked meter"
    assert {k: v["on"] for k, v in pick_.switches.items()} == {
        "check": True,
        "alt": True,
    }
    assert dict(pick_.switches["check"]["label"]) == {
        "en": "Stop on off",
        "it": "Stop on off",
    }
    assert dict(pick_.switches["alt"]["label"]) == {"en": "Alt", "it": "Alt"}


def test_check_may_give_notes_beside_its_problems():
    spec = make(check=lambda form: Noted([("top", "too high")], {"top": "a note"}))
    problems, notes = problems_and_notes(spec, build_form(spec, None, ROLES))
    assert [p["field"] for p in problems] == ["top"] and notes == {"top": "a note"}


def test_check_notes_alone_and_none():
    spec = make(check=lambda form: Noted(None, {"top": {"en": "a", "it": "b"}}))
    assert problems_and_notes(spec, build_form(spec, None, ROLES)) == (
        [],
        {"top": {"en": "a", "it": "b"}},
    )
    assert problems_and_notes(make(), build_form(make(), None, ROLES)) == ([], {})


def test_check_note_on_an_unknown_field_is_refused():
    spec = make(check=lambda form: Noted(None, {"nope": "x"}))
    with pytest.raises(PluginError, match="unknown field 'nope'"):
        problems_and_notes(spec, build_form(spec, None, ROLES))
