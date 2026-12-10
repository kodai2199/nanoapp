"""M6.4 step 10 fix d: a hidden field's check problem is dropped; one layout per run."""

from nanoapp_sdk import (
    Layout,
    Param,
    Roles,
    Settings,
    driver,
    experiment,
    kinds,
    testing,
)
from nanoapp_sdk.declare.form import collect_form, run_check
from nanoapp_sdk.runtime.control import Control
from nanoapp_sdk.runtime.engine import execute


class DC(kinds.Kind):
    methods = ("set_level", "level")
    setting = ("level", "V", "set_level")
    level = "level"


class Source(Settings):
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


def pick(channel, **settings):
    return {"channel": channel, "kind": "DC", "settings": settings}


def make(check):
    @experiment(name="Hid", columns={"x": "V"}, check=check)
    def hid(
        run,
        sources: list[DC] = Roles(max=2, each=Source),
        mode: str = Param("a", choices=("a", "b")),
        g: float = Param(1.0, when=("mode", "b")),
    ):
        run.emit(x=1.0)

    return hid


def test_run_check_drops_a_problem_on_a_hidden_role_setting():
    def check(form):
        return {form.sources[0].field("start"): "bad"}

    spec = make(check).__nanoapp__
    form, problems = collect_form(spec, {}, {"sources": [pick("R:1", use="fixed")]})
    assert problems == [] and run_check(spec, form) == []
    shown = {"sources": [pick("R:1", use="inner")]}
    form, _ = collect_form(spec, {}, shown)
    assert [p["field"] for p in run_check(spec, form)] == ["sources[0].start"]


def test_run_check_drops_a_problem_on_a_hidden_parameter():
    spec = make(lambda form: {form.field("g"): "bad"}).__nanoapp__
    form, _ = collect_form(spec, {}, {"sources": []})
    assert run_check(spec, form) == []
    form, _ = collect_form(spec, {"mode": "b"}, {"sources": []})
    assert [p["field"] for p in run_check(spec, form)] == ["g"]


def test_a_run_whose_only_problem_is_on_a_hidden_field_starts():
    def check(form):
        return {form.sources[0].field("start"): "bad"}

    rack = Rack()
    result = execute(
        make(check).__nanoapp__,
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

    assert testing.run(once).state == "done"
    assert calls == [1]
