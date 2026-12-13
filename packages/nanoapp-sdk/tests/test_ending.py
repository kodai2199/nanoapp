"""M6.4 F8: how a run ends an instrument: walk to zero, or keep it on, and say what is kept."""

import io

import pytest

from nanoapp_sdk.wire import Connect, Call, RunBegin, Safe
from nanoapp_sdk import ParameterError, Role, Roles, driver, experiment, kinds, testing
from nanoapp_sdk.transport import driver_dispatch
from nanoapp_sdk.transport.driver_dispatch import _DriverWorker


class DC(kinds.Kind):
    methods = ("set_level", "level", "park")
    setting = ("level", "V", "set_level")
    level = "level"
    at_end = ("zero", "keep")
    safe = "park"


class Sine(kinds.Kind):
    methods = ("set_frequency", "read_frequency")
    setting = ("frequency", "Hz", "set_frequency")
    level = "read_frequency"
    at_end = ("keep",)


class Beacon(kinds.Kind):
    methods = ("flash",)
    at_end = ("keep",)


class Plain(kinds.Kind):
    methods = ("read",)


@driver(name="Rack", channels=("c1", "c2"))
class Rack(DC):
    def __init__(self):
        self.levels = {"c1": 0.0, "c2": 0.0}
        self.parked = []
        self.reads = []

    def connect(self, address=None):
        pass

    def set_level(self, channel, volts):
        self.levels[channel] = volts

    def level(self, channel):
        self.reads.append(channel)
        return self.levels[channel]

    def park(self, channel):
        self.parked.append(channel)


@driver(name="Gen", channels=("g",))
class Gen(Sine):
    def __init__(self):
        self.frequency = None

    def connect(self, address=None):
        pass

    def set_frequency(self, channel, hertz):
        self.frequency = hertz

    def read_frequency(self, channel):
        return self.frequency or 0.0


@driver(name="Lamp", channels=("l",))
class Lamp(Beacon):
    def connect(self, address=None):
        pass

    def flash(self, channel):
        pass


@driver(name="Reader", channels=("r",))
class Reader(Plain):
    def connect(self, address=None):
        pass

    def read(self, channel):
        return 1.0


@experiment(name="Two", columns={"n": ""})
def two(run, sources: list[DC] = Roles(min=1, max=2)):
    for source, level in zip(sources, (1.0, 2.0)):
        source.set_level(level)
    run.emit(n=1)


@experiment(name="Kept", columns={"n": ""})
def kept(run, out: DC = Role(at_end=("keep", "zero"))):
    out.set_level(1.5)
    run.emit(n=1)


def refused(build):
    with pytest.raises(ParameterError) as caught:
        build()
    return str(caught.value)


# --- the engine (testing.start) ---------------------------------------------------------------


def test_the_default_at_end_is_the_roles_first_and_zero_walks_back():
    rack = Rack()
    result = testing.start(two, roles={"sources": [(rack, "c1"), (rack, "c2")]}).wait()
    assert result.state == "done" and rack.levels == {"c1": 0.0, "c2": 0.0}
    assert rack.parked == ["c1", "c2"]
    assert result.kept == {}


def test_a_role_whose_first_at_end_is_keep_leaves_the_channel_and_reports_it():
    rack = Rack()
    result = testing.start(kept, roles={"out": (rack, "c1")}).wait()
    assert result.state == "done"
    assert rack.levels["c1"] == 1.5 and rack.parked == []
    assert result.kept == {"out": {"value": 1.5, "unit": "V"}}


def test_at_end_chooses_per_role_or_per_item():
    rack = Rack()
    roles = {"sources": [(rack, "c1"), (rack, "c2")]}
    result = testing.start(two, roles=roles, at_end={"sources[1]": "keep"}).wait()
    assert rack.levels == {"c1": 0.0, "c2": 2.0}
    assert result.kept == {"sources[1]": {"value": 2.0, "unit": "V"}}
    rack = Rack()
    roles = {"sources": [(rack, "c1"), (rack, "c2")]}
    result = testing.start(two, roles=roles, at_end={"sources": "keep"}).wait()
    assert rack.levels == {"c1": 1.0, "c2": 2.0}
    assert sorted(result.kept) == ["sources[0]", "sources[1]"]
    rack = Rack()
    result = testing.start(
        kept, roles={"out": (rack, "c1")}, at_end={"out": "zero"}
    ).wait()
    assert rack.levels["c1"] == 0.0 and result.kept == {}


def test_an_at_end_the_role_does_not_allow_is_refused_naming_the_item():
    rack = Rack()
    text = refused(
        lambda: testing.start(
            kept,
            roles={"out": (rack, "c1")},
            at_end={"out": "park"},
        ).wait()
    )
    assert "out" in text and "park" in text

    @experiment(name="Zeroed", columns={"n": ""})
    def zeroed(run, out: DC = Role(at_end=("zero",))):
        pass

    text = refused(
        lambda: testing.start(
            zeroed, roles={"out": (rack, "c1")}, at_end={"out": "keep"}
        ).wait()
    )
    assert "'out'" in text and "keep" in text
    assert "ghost" in refused(
        lambda: testing.start(
            two, roles={"sources": [(rack, "c1")]}, at_end={"ghost": "keep"}
        ).wait()
    )


def test_a_kept_channel_never_set_is_read_with_the_kinds_level():
    rack = Rack()
    rack.levels["c1"] = 0.75

    @experiment(name="Look", columns={"n": ""})
    def look(run, out: DC = Role(at_end=("keep",))):
        run.emit(n=1)

    result = testing.start(look, roles={"out": (rack, "c1")}).wait()
    assert result.kept == {"out": {"value": 0.75, "unit": "V"}}
    assert rack.reads == ["c1"]


def test_a_keep_only_kind_reports_what_the_run_set_and_otherwise_its_read_back():
    gen = Gen()

    @experiment(name="Tone", columns={"n": ""})
    def tone(run, out: Sine):
        out.set_frequency(1000.0)

    result = testing.start(tone, roles={"out": (gen, "g")}).wait()
    assert result.kept == {"out": {"value": 1000.0, "unit": "Hz"}}
    assert gen.frequency == 1000.0

    @experiment(name="Silent", columns={"n": ""})
    def silent(run, out: Sine):
        pass

    result = testing.start(silent, roles={"out": (Gen(), "g")}).wait()
    assert result.kept == {"out": {"value": 0.0, "unit": "Hz"}}


def test_a_keep_only_kind_with_no_setting_reports_nothing_kept():
    @experiment(name="Blink", columns={"n": ""})
    def blink(run, out: Beacon):
        out.flash()

    result = testing.start(blink, roles={"out": (Lamp(), "l")}).wait()
    assert result.kept == {}


# --- the driver worker -----------------------------------------------------------------------


def worker(cls):
    made = _DriverWorker("m:Drv", cls, io.BytesIO(), io.BytesIO())
    made.send = lambda message: None
    made._connect(Connect(address="x"))
    return made


def item(name, kind="DC", channel="c1", **extra):
    return {"name": name, "channel": channel, "kind": kind, "limits": {}} | extra


def call(made, name, method, *args, run=1):
    return made._call(
        Call.from_json({"run": run, "name": name, "method": method, "args": list(args)})
    )


def test_safe_keeps_what_the_binding_says_and_reports_it():
    made = worker(Rack)
    made._begin(
        RunBegin.from_json(
            {
                "run": 1,
                "bindings": [
                    item("a"),
                    item("b", channel="c2", at_end="keep"),
                ],
            }
        )
    )
    call(made, "a", "set_level", 1.0)
    call(made, "b", "set_level", 2.0)
    reply = made._safe(Safe.from_json({"run": 1}))
    rack = made._driver
    assert reply == {
        "results": {"a": None, "b": None},
        "kept": {"b": {"value": 2.0, "unit": "V"}},
    }
    assert rack.levels == {"c1": 0.0, "c2": 2.0} and rack.parked == ["c1"]


def test_a_kept_binding_nothing_set_is_read_with_level():
    made = worker(Rack)
    made._driver.levels["c2"] = 0.4
    made._begin(
        RunBegin.from_json(
            {"run": 1, "bindings": [item("b", channel="c2", at_end="keep")]}
        )
    )
    assert made._safe(Safe.from_json({"run": 1}))["kept"] == {
        "b": {"value": 0.4, "unit": "V"}
    }


def test_a_reply_without_a_keep_has_no_kept_key():
    made = worker(Rack)
    made._begin(RunBegin.from_json({"run": 1, "bindings": [item("a")]}))
    assert made._safe(Safe.from_json({"run": 1})) == {"results": {"a": None}}


def test_the_default_at_end_of_a_binding_is_the_kinds_first():
    made = worker(Gen)
    made._begin(
        RunBegin.from_json(
            {"run": 1, "bindings": [item("g", kind="Sine", channel="g")]}
        )
    )
    call(made, "g", "set_frequency", 50.0)
    assert made._safe(Safe.from_json({"run": 1}))["kept"] == {
        "g": {"value": 50.0, "unit": "Hz"}
    }


def test_a_keep_on_a_kind_that_does_not_allow_it_is_refused_naming_the_binding():
    made = worker(Reader)
    text = refused(
        lambda: made._begin(
            RunBegin.from_json(
                {
                    "run": 1,
                    "bindings": [item("r", kind="Plain", channel="r", at_end="keep")],
                }
            )
        )
    )
    assert "'r'" in text and "keep" in text
    text = refused(
        lambda: worker(Rack)._begin(
            RunBegin.from_json({"run": 1, "bindings": [item("a", at_end="park")]})
        )
    )
    assert "'a'" in text and "park" in text


def test_the_end_of_input_makes_a_kept_channel_safe_too(monkeypatch, capsys):
    # only the core remembers a kept channel, and at the end of input the core is gone
    monkeypatch.setattr(driver_dispatch, "_LAST_RESORT", 3600)
    made = worker(Rack)
    made._begin(
        RunBegin.from_json(
            {"run": 1, "bindings": [item("a"), item("b", channel="c2", at_end="keep")]}
        )
    )
    call(made, "a", "set_level", 1.0)
    call(made, "b", "set_level", 2.0)
    made._end_of_input()
    assert made._driver.levels == {"c1": 0.0, "c2": 0.0}
    assert "'b'" in capsys.readouterr().err


class _DeadPipe(io.TextIOBase):
    """A stderr whose reader is gone, as when the process that started the worker died."""

    def write(self, text):
        raise BrokenPipeError(32, "Broken pipe")


def test_the_end_of_input_makes_a_kept_channel_safe_with_stderr_gone(monkeypatch):
    # the owner died: its pipes close together, and the complaint must not stop the walk
    monkeypatch.setattr(driver_dispatch, "_LAST_RESORT", 3600)
    monkeypatch.setattr(driver_dispatch.sys, "stderr", _DeadPipe())
    made = worker(Rack)
    made._begin(
        RunBegin.from_json(
            {"run": 1, "bindings": [item("b", channel="c2", at_end="keep")]}
        )
    )
    call(made, "b", "set_level", 2.0)
    made._end_of_input()
    assert made._driver.levels == {"c1": 0.0, "c2": 0.0}
