"""M6.4 F5, F6, F9: the form an experiment's check, layout and confirm see; the field at fault; hidden fields."""

import hashlib

import pytest

from nanoapp_sdk import (
    File,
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
    Form,
    Pick,
    PluginError,
    build_form,
    collect_form,
    run_check,
    run_confirm,
    run_layout,
)
from nanoapp_sdk.runtime.control import Control
from nanoapp_sdk.runtime.engine import execute


class DC(kinds.Kind):
    methods = ("set_level", "level")
    setting = ("level", "V", "set_level")
    level = "level"
    at_end = ("zero", "keep")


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


def test_the_form_gives_every_parameter_and_every_role_by_name():
    form = build_form(make(), {"top": 2.0, "table": File("v.csv", b"1")}, ROLES)
    assert isinstance(form, Form)
    assert form.top == 2.0 and form.trim == 0.0
    assert isinstance(form.gate, Pick)
    assert (form.gate.role, form.gate.index) == ("gate", None)
    assert (form.gate.channel, form.gate.kind) == ("Rack:c1", "DC")
    assert form.gate.settings is None
    assert form.probe is None
    assert [p.index for p in form.sources] == [0, 1]
    assert [p.channel for p in form.sources] == ["Rack:c2", "Rack:c3"]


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


def refused(build):
    with pytest.raises(ParameterError) as caught:
        build()
    return str(caught.value)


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


def test_a_role_that_does_not_exist_is_refused_by_name():
    text = refused(lambda: build_form(make(), None, dict(ROLES, extra=None)))
    assert "'extra'" in text and "gate" in text


def test_bad_settings_are_refused_naming_the_pick():
    bad = dict(ROLES, sources=[pick("Rack:c2", use="outer")])
    text = refused(lambda: build_form(make(), None, bad))
    assert "sources[0]" in text and "use" in text
    plain = dict(ROLES, gate=pick("Rack:c1", use="inner"))
    assert "'gate'" in refused(lambda: build_form(make(), None, plain))


def test_a_parameter_out_of_range_is_refused():
    assert "top" in refused(lambda: build_form(make(), {"top": 9.0}, ROLES))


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


def test_no_check_means_no_problems():
    assert run_check(make(), build_form(make(), None, ROLES)) == []


def checked(returned, spec=None):
    spec = spec or make(check=lambda form: returned)
    return run_check(spec, build_form(spec, None, ROLES))


def test_check_may_return_none_a_dict_or_a_list_of_pairs():
    assert checked(None) == []
    assert checked({"top": "too high"}) == [{"field": "top", "message": "too high"}]
    pairs = [("sources[1].value", "a"), ("top", "b"), ("top", "c")]
    assert checked(pairs) == [
        {"field": "sources[1].value", "message": "a"},
        {"field": "top", "message": "b"},
        {"field": "top", "message": "c"},
    ]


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


def test_no_layout_means_none():
    assert run_layout(make(), build_form(make(), None, ROLES)) is None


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


def test_a_layout_with_a_bad_plot_is_refused_with_the_layout_message():
    spec = make(layout=lambda form: Layout({"x": "V"}, plots=[("x", "y")]))
    with pytest.raises(PluginError) as caught:
        run_layout(spec, build_form(spec, None, ROLES))
    assert caught.value.error.type == "LayoutError"
    assert "'y'" in str(caught.value)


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


def test_a_hidden_parameter_is_not_checked_and_a_shown_one_is():
    spec = make_rev()
    _form, problems = collect_form(spec, {"table": FILE, "trim": 99}, REV_ROLES)
    assert problems == []  # trim shows only when x is 2.0
    _form, problems = collect_form(spec, {"table": FILE, "x": 2, "trim": 99}, REV_ROLES)
    assert fields(problems) == ["trim"]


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


def test_with_only_role_problems_the_form_is_still_built_without_them():
    spec = make_rev()
    roles = {"sources": [pick_flat("R:2"), "junk"]}
    form, problems = collect_form(spec, {"table": FILE}, roles)
    assert fields(problems) == ["gate", "sources[1]"]
    assert form.gate is None and [p.field() for p in form.sources] == ["sources[0]"]


def test_a_pick_of_another_kind_is_a_problem_on_that_pick():
    spec = make_rev()
    _form, problems = collect_form(
        spec, {"table": FILE}, {**REV_ROLES, "gate": pick_flat("R:1", kind="Voltmeter")}
    )
    assert fields(problems) == ["gate"]
    assert "Voltmeter" in problems[0]["message"] and "DC" in problems[0]["message"]


def test_a_pick_carries_its_ending_its_own_else_the_roles_first():
    spec = make_rev()
    roles = {
        "gate": pick_flat("R:1"),
        "sources": [pick_flat("R:2", at_end="keep"), pick_flat("R:3")],
    }
    form = build_form(spec, {"table": FILE}, roles)
    assert form.gate.at_end == "keep"  # the role's first ending
    assert [p.at_end for p in form.sources] == ["keep", "zero"]
    roles["gate"]["at_end"] = "zero"
    assert build_form(spec, {"table": FILE}, roles).gate.at_end == "zero"


def test_an_ending_the_role_does_not_allow_is_a_problem_on_the_pick():
    spec = make_rev()
    roles = {"gate": pick_flat("R:1", at_end="park"), "sources": [pick_flat("R:2")]}
    _form, problems = collect_form(spec, {"table": FILE}, roles)
    assert fields(problems) == ["gate"] and "park" in problems[0]["message"]


@pytest.mark.parametrize("bad", [["a"], {"a": 1}, 5, None, ("t", 1)])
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


def test_run_check_drops_a_problem_on_a_hidden_parameter():
    spec = make_hid(lambda form: {form.field("g"): "bad"}).__nanoapp__
    form, _ = collect_form(spec, {}, {"sources": []})
    assert run_check(spec, form) == []
    form, _ = collect_form(spec, {"mode": "b"}, {"sources": []})
    assert [p["field"] for p in run_check(spec, form)] == ["g"]


def test_a_run_whose_only_problem_is_on_a_hidden_field_starts():
    def check(form):
        return {form.sources[0].field("start"): "bad"}

    rack = Rack()
    result = execute(
        make_hid(check).__nanoapp__,
        None,
        {"sources": [(rack, "c1")]},
        None,
        Control(),
    )
    assert result.state == "done" and result.problems == []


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
