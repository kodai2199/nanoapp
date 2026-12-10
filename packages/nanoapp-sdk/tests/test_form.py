"""M6.4 F5, F6, F9: the form an experiment's check, layout and confirm see."""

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
    experiment,
    kinds,
)
from nanoapp_sdk.declare.form import (
    Form,
    Pick,
    PluginError,
    build_form,
    run_check,
    run_confirm,
    run_layout,
)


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
