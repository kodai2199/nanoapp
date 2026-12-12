"""M6.4 F3, F4, F7, F8: how the engine runs optional and list roles, settings, files, layouts."""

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
from nanoapp_sdk.runtime.control import Control
from nanoapp_sdk.runtime.engine import bind, execute


class DC(kinds.Kind):
    methods = ("set_level", "level")
    setting = ("level", "V", "set_level")
    level = "level"
    at_end = ("zero", "keep")


class Volt(kinds.Kind):
    methods = ("read",)


class Source(Settings):
    use: str = Param("fixed", choices=("fixed", "inner"))
    value: float = Param(0.0, unit="V", when=("use", "fixed"))


@driver(name="Rack", channels=("c1", "c2", "c3"))
class Rack(DC):
    def __init__(self):
        self.levels = {"c1": 0.0, "c2": 0.0, "c3": 0.0}
        self.calls = []

    def connect(self, address=None):
        pass

    def set_level(self, channel, volts):
        self.calls.append(("set_level", channel, volts))
        self.levels[channel] = volts

    def level(self, channel):
        return self.levels[channel]


@driver(name="Lock-in", channels={"in1": Volt, "out": DC})
class LockIn(Volt, DC):
    def connect(self, address=None):
        pass

    def read(self, channel):
        return 1.5

    def set_level(self, channel, volts):
        pass

    def level(self, channel):
        return 0.0


def refused(build):
    with pytest.raises(ParameterError) as caught:
        build()
    return str(caught.value)


# --- the shapes ----------------------------------------------------------------------------


@experiment(name="Many", columns={"n": ""})
def many(
    run,
    sources: list[DC] = Roles(min=1, max=3, each=Source),
    probe: Volt | None = None,
):
    run.log(f"probe is {probe}")
    for source in sources:
        run.log(f"{source.channel} {source.settings.use}")
        source.set_level(1.0)
    run.emit(n=len(sources))


def test_a_list_role_gives_a_list_of_ports_in_the_order_given():
    rack = Rack()
    result = testing.start(
        many,
        roles={"sources": [(rack, "c3"), (rack, "c1", {"use": "inner"})]},
    ).wait()
    assert result.state == "done", result.error
    assert result.points == [{"n": 2}]
    assert result.log == ["probe is None", "Rack:c3 fixed", "Rack:c1 inner"]
    assert [c[1] for c in rack.calls if c[2] == 1.0] == ["c3", "c1"]


def test_an_optional_role_gets_a_port_when_given_and_none_when_not():
    lock = LockIn()
    rack = Rack()

    @experiment(name="Opt", columns={"n": ""})
    def opt(run, gate: DC, probe: Volt | None = None):
        run.emit(n=0 if probe is None else probe.read())

    plain = testing.start(opt, roles={"gate": (rack, "c1")}).wait()
    assert plain.points == [{"n": 0}]
    given = testing.start(
        opt, roles={"gate": (rack, "c1"), "probe": (lock, "in1")}
    ).wait()
    assert given.points == [{"n": 1.5}]
    nothing = testing.start(opt, roles={"gate": (rack, "c1"), "probe": None}).wait()
    assert nothing.points == [{"n": 0}]


def test_a_port_carries_its_channel_text_and_its_settings():
    rack = Rack()
    seen = []

    @experiment(name="Gate", columns={"n": ""})
    def gate(run, out: DC = Role(each=Source)):
        seen.append((out.channel, out.settings.use, out.settings.value))
        run.emit(n=1)

    testing.start(gate, roles={"out": (rack, "c2", {"value": 0.25})}).wait()
    assert seen == [("Rack:c2", "fixed", 0.25)]
    seen.clear()
    testing.start(gate, roles={"out": (rack, "c2")}).wait()
    assert seen == [("Rack:c2", "fixed", 0.0)]


def test_a_role_without_settings_has_settings_none():
    rack = Rack()
    seen = []

    @experiment(name="Plain", columns={"n": ""})
    def plain(run, out: DC):
        seen.append((out.channel, out.settings))

    testing.start(plain, roles={"out": (rack, "c1")}).wait()
    assert seen == [("Rack:c1", None)]


def test_bind_names_list_items_by_role_and_index():
    rack = Rack()
    bound = bind(many.__nanoapp__, {"sources": [(rack, "c1"), (rack, "c2")]}, None)
    assert [b.argument for b in bound] == ["sources[0]", "sources[1]"]
    assert [b.channel for b in bound] == ["c1", "c2"]
    single = bind(_one.__nanoapp__, {"gate": (rack, "c1")}, None)  # keeps its name
    assert [b.argument for b in single] == ["gate"]


@experiment(name="One", columns={"n": ""})
def _one(run, gate: DC):
    pass


def test_wrong_shapes_and_counts_are_refused_naming_the_role():
    rack = Rack()
    spec = many.__nanoapp__
    assert "'sources'" in refused(lambda: bind(spec, {}, None))  # min 1
    assert "'sources'" in refused(lambda: bind(spec, {"sources": []}, None))
    four = [(rack, "c1")] * 4
    assert "'sources'" in refused(lambda: bind(spec, {"sources": four}, None))
    assert "'sources'" in refused(lambda: bind(spec, {"sources": (rack, "c1")}, None))
    assert "sources[1]" in refused(
        lambda: bind(spec, {"sources": [(rack, "c1"), (rack, "c9")]}, None)
    )
    assert "'gate'" in refused(
        lambda: bind(_one.__nanoapp__, {"gate": [(rack, "c1")]}, None)
    )


def test_bad_settings_are_refused_naming_the_pick():
    rack = Rack()
    text = refused(
        lambda: bind(
            many.__nanoapp__,
            {"sources": [(rack, "c1"), (rack, "c2", {"use": "outer"})]},
            None,
        )
    )
    assert "sources[1]" in text and "use" in text
    assert "'gate'" in refused(
        lambda: bind(_one.__nanoapp__, {"gate": (rack, "c1", {"use": "inner"})}, None)
    )


def test_a_channel_that_does_not_play_the_kind_is_refused_naming_what_it_plays():
    lock = LockIn()
    text = refused(lambda: bind(many.__nanoapp__, {"sources": [(lock, "in1")]}, None))
    assert text == (
        "'sources[0]': channel 'in1' of Lock-in does not play DC; it plays Volt"
    )
    assert bind(many.__nanoapp__, {"sources": [(lock, "out")]}, None)


class Limited(kinds.Kind):
    methods = ("set_level", "level")
    setting = ("level", "V", "set_level")
    level = "level"
    limits = ("max_step",)


def test_limits_by_role_and_by_binding_name():
    @driver(name="Lim", channels=("a", "b"))
    class Lim(Limited):
        def connect(self, address=None):
            pass

        def set_level(self, channel, volts):
            pass

        def level(self, channel):
            return 0.0

    @experiment(name="Lims", columns={"n": ""})
    def lims(run, outs: list[Limited] = Roles(max=2)):
        pass

    lim = Lim()
    roles = {"outs": [(lim, "a"), (lim, "b")]}
    bound = bind(lims.__nanoapp__, roles, {"outs": {"max_step": 0.5}})
    assert [b.limits for b in bound] == [{"max_step": 0.5}] * 2
    bound = bind(
        lims.__nanoapp__,
        roles,
        {"outs": {"max_step": 0.5}, "outs[1]": {"max_step": 0.1}},
    )
    assert [b.limits for b in bound] == [{"max_step": 0.5}, {"max_step": 0.1}]
    assert "outs[2]" in refused(
        lambda: bind(lims.__nanoapp__, roles, {"outs[2]": {"max_step": 1.0}})
    )


# --- a file parameter ------------------------------------------------------------------------


@experiment(name="Table", columns={"n": ""})
def table(run, voltages: File = Param(suffixes=(".csv",))):
    run.log(f"{type(voltages).__name__} {voltages.name}")
    run.emit(n=len(voltages.text.split()))


def test_a_file_value_arrives_as_a_file_from_a_dict_or_a_file():
    wire = {"name": "v.csv", "data": "MSAyIDMK"}
    assert testing.start(table, params={"voltages": wire}).wait().points == [{"n": 3}]
    result = testing.start(table, params={"voltages": File("v.csv", b"1 2\n")}).wait()
    assert result.log == ["File v.csv"] and result.points == [{"n": 2}]
    assert "voltages" in refused(lambda: testing.start(table).wait())


# --- layout ----------------------------------------------------------------------------------


def lay(form):
    names = [f"v{p.index}" for p in form.sources]
    return Layout(
        {**{n: "V" for n in names}, "i": "A"},
        plots=[Plot(names[0], "i")],
    )


@experiment(name="Laid", layout=lay)
def laid(run, sources: list[DC] = Roles(min=1, max=3)):
    for source in sources:
        source.set_level(0.5)
    run.emit(v0=0.5, i=1e-6, **({"v1": 0.5} if len(sources) > 1 else {}))


def test_the_layout_gives_the_columns_the_points_are_checked_against():
    rack = Rack()
    result = testing.start(laid, roles={"sources": [(rack, "c1"), (rack, "c2")]}).wait()
    assert result.state == "done", result.error
    assert result.points == [{"v0": 0.5, "i": 1e-6, "v1": 0.5}]
    assert isinstance(result.layout, Layout)
    assert list(result.layout.columns) == ["v0", "v1", "i"]
    short = testing.start(laid, roles={"sources": [(Rack(), "c1")]}).wait()
    assert short.state == "done" and short.points == [{"v0": 0.5, "i": 1e-6}]


def test_a_point_that_does_not_fit_the_layout_fails_the_run():
    rack = Rack()

    @experiment(name="Odd", layout=lambda form: Layout({"x": "V"}))
    def odd(run, out: DC):
        run.emit(y=1.0)

    result = testing.start(odd, roles={"out": (rack, "c1")}).wait()
    assert result.state == "failed" and result.error.type == "ValueError"
    assert "'y'" in result.error.message


def test_the_layout_is_none_without_one_and_a_fixed_layout_sends_no_event():
    events = []
    rack = Rack()
    execute(
        _one.__nanoapp__,
        None,
        {"gate": (rack, "c1")},
        None,
        Control(),
        on_event=lambda kind, payload: events.append(kind),
    )
    assert "layout" not in events
    assert testing.start(_one, roles={"gate": (rack, "c1")}).wait().layout is None


def test_the_layout_event_comes_before_the_first_point():
    events, rack = [], Rack()
    result = execute(
        laid.__nanoapp__,
        None,
        {"sources": [(rack, "c1")]},
        None,
        Control(),
        on_event=lambda kind, payload: events.append((kind, payload)),
    )
    assert result.state == "done"
    kinds_seen = [kind for kind, _ in events]
    assert kinds_seen.index("layout") < kinds_seen.index("point")
    assert events[kinds_seen.index("layout")][1] is result.layout


def test_a_layout_refusal_fails_the_run_before_any_instrument_call():
    rack = Rack()

    @experiment(name="Bad", layout=lambda form: Layout({"x": "V"}, plots=[("x", "y")]))
    def bad(run, out: DC):
        out.set_level(1.0)

    result = testing.start(bad, roles={"out": (rack, "c1")}).wait()
    assert result.state == "failed"
    assert result.error.type == "LayoutError" and "'y'" in result.error.message
    assert [call for call in rack.calls if call[2] != 0.0] == []  # only the safe walk


def test_an_exception_in_layout_fails_the_run_at_the_authors_line():
    rack = Rack()

    def layout(form):
        return 1 / 0  # MARK layout

    @experiment(name="Boom", layout=layout)
    def boom(run, out: DC):
        out.set_level(1.0)

    result = testing.start(boom, roles={"out": (rack, "c1")}).wait()
    assert result.state == "failed" and result.error.type == "ZeroDivisionError"
    lines = open(result.error.file, encoding="utf-8").read().splitlines()
    assert "MARK layout" in lines[result.error.line - 1]
    assert [call for call in rack.calls if call[2] != 0.0] == []  # only the safe walk


def test_the_layout_sees_the_parameters_and_the_files():
    @experiment(
        name="Named",
        layout=lambda form: Layout({line: "V" for line in form.voltages.text.split()}),
    )
    def named(run, voltages: File = Param(suffixes=(".csv",))):
        run.emit(**{"1": 1.0, "2": 2.0})

    result = testing.start(named, params={"voltages": File("v.csv", b"1 2")}).wait()
    assert result.state == "done", result.error
    assert list(result.layout.columns) == ["1", "2"]
