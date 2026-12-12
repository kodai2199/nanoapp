"""Review fixes of the engine and the test harness (M6.4 step 2): the skipped ending,
one channel bound once, hidden parameters as None, kinds matched by name."""

import pytest

from nanoapp_sdk import (
    DeclarationError,
    ParameterError,
    Param,
    Roles,
    driver,
    experiment,
    kinds,
    testing,
)


def refuse(form):
    raise RuntimeError("no layout today")


def bad_layout(form):
    return {"x": "V"}


@experiment(name="Refused", layout=refuse)
def refused(run, gate: kinds.SourceMeter):
    pass


@experiment(name="Refused too", layout=bad_layout)
def refused_too(run, gate: kinds.SourceMeter):
    pass


@experiment(name="Fine", columns={"x": "V"})
def fine(run, gate: kinds.SourceMeter):
    gate.set_voltage(1.0)
    run.emit(x=1.0)


@pytest.fixture
def smu():
    meter = testing.SimSourceMeter(noise=0)
    meter.connect("x")
    return meter


# -- the ending is skipped when the function never started --------------------


@pytest.mark.parametrize("exp", [refused, refused_too])
def test_a_refused_layout_leaves_a_channel_where_it_was(smu, exp):
    smu.voltages["a"] = 3.0
    result = testing.start(exp, roles={"gate": (smu, "a")}).wait()
    assert result.state == "failed"
    assert smu.voltages["a"] == 3.0
    assert smu.history == []  # no walk, no read: no call at all


def test_a_function_that_started_is_still_made_safe(smu):
    smu.voltages["a"] = 3.0
    result = testing.start(fine, roles={"gate": (smu, "a")}).wait()
    assert result.state == "done"
    assert smu.voltages["a"] == 0.0


def test_a_failing_function_is_still_made_safe(smu):
    @experiment(name="Boom", columns={"x": "V"})
    def boom(run, gate: kinds.SourceMeter):
        gate.set_voltage(2.0)
        raise RuntimeError("boom")

    result = testing.start(boom, roles={"gate": (smu, "a")}).wait()
    assert result.state == "failed"
    assert smu.voltages["a"] == 0.0


# -- one channel bound once ---------------------------------------------------


@experiment(name="Many", columns={"x": "V"})
def many(
    run,
    srcs: list[kinds.SourceMeter] = Roles(min=1, max=3),
    gate: kinds.SourceMeter | None = None,
):
    pass


def test_a_channel_in_two_items_of_a_list_is_refused(smu):
    with pytest.raises(ParameterError) as caught:
        testing.start(many, roles={"srcs": [(smu, "a"), (smu, "a")]}).wait()
    text = str(caught.value)
    assert "srcs[0]" in text and "srcs[1]" in text
    assert "Simulated source meter:a" in text
    assert smu.history == []


def test_a_channel_in_two_roles_is_refused(smu):
    with pytest.raises(ParameterError) as caught:
        testing.start(many, roles={"srcs": [(smu, "a")], "gate": (smu, "a")}).wait()
    text = str(caught.value)
    assert "'srcs[0]'" in text and "'gate'" in text
    assert "Simulated source meter:a" in text


def test_start_and_check_refuse_it_too(smu):
    with pytest.raises(ParameterError, match="both"):
        testing.start(many, roles={"srcs": [(smu, "a"), (smu, "a")]})
    with pytest.raises(ParameterError, match="both"):
        testing.check(many, roles={"srcs": [(smu, "a"), (smu, "a")]})


def test_different_channels_of_one_driver_are_fine(smu):
    result = testing.start(many, roles={"srcs": [(smu, "a"), (smu, "b")]}).wait()
    assert result.state == "done", result.error


def test_the_same_channel_on_two_driver_objects_is_fine():
    one, two = testing.SimSourceMeter(), testing.SimSourceMeter()
    result = testing.start(many, roles={"srcs": [(one, "a"), (two, "a")]}).wait()
    assert result.state == "done", result.error


# -- binding names in messages, an item given None, at_end -------------------


@experiment(name="Climb", columns={"x": "V"})
def climb(run, srcs: list[kinds.SourceMeter] = Roles(min=1, max=3)):
    for index, source in enumerate(srcs):
        source.set_voltage(1.0 + index)


def test_a_limit_failure_names_the_binding(smu):
    result = testing.start(
        climb,
        roles={"srcs": [(smu, "a"), (smu, "b")]},
        limits={"srcs[1]": {"max_voltage": 1.5}},
    ).wait()
    assert result.state == "failed"
    assert result.error.message.startswith("srcs[1]: ")
    assert smu.voltages == {"a": 0.0, "b": 0.0, "c": 0.0}


def test_a_limit_for_an_item_that_does_not_exist_is_refused(smu):
    with pytest.raises(ParameterError, match=r"srcs\[5\]"):
        testing.start(
            climb,
            roles={"srcs": [(smu, "a")]},
            limits={"srcs[5]": {"max_voltage": 1.5}},
        ).wait()


def test_a_walk_names_the_binding(smu):
    result = testing.start(
        climb,
        roles={"srcs": [(smu, "a"), (smu, "b")]},
        limits={"srcs": {"max_voltage": 1.5}},
    ).wait()
    assert result.error.message.startswith("srcs[1]: ")


def test_a_list_role_given_none_is_refused_like_a_missing_one(smu):
    with pytest.raises(ParameterError, match="at least 1"):
        testing.start(climb, roles={"srcs": None}).wait()


def test_a_list_role_given_none_is_empty_when_min_is_zero(smu):
    @experiment(name="Zero", columns={"x": "V"})
    def zero(run, srcs: list[kinds.SourceMeter] = Roles(max=2)):
        run.emit(x=len(srcs))

    result = testing.start(zero, roles={"srcs": None}).wait()
    assert result.state == "done" and result.points == [{"x": 0.0}]


def test_start_honours_at_end(smu):
    handle = testing.start(
        climb, roles={"srcs": [(smu, "a"), (smu, "b")]}, at_end={"srcs[1]": "keep"}
    )
    result = handle.wait(timeout=20)
    assert result.state == "done", result.error
    assert smu.voltages["a"] == 0.0 and smu.voltages["b"] == 2.0
    assert result.kept == {"srcs[1]": {"value": 2.0, "unit": "V"}}


def test_a_port_says_how_its_channel_ends(smu):
    seen = {}

    @experiment(name="Ends", columns={"x": "V"})
    def ends(run, srcs: list[kinds.SourceMeter] = Roles(min=2, max=2)):
        seen["ends"] = [source.at_end for source in srcs]

    testing.start(
        ends, roles={"srcs": [(smu, "a"), (smu, "b")]}, at_end={"srcs[1]": "keep"}
    ).wait()
    assert seen["ends"] == ["zero", "keep"]


def test_a_kept_value_that_cannot_be_read_is_logged():
    class Deaf(testing.SimSourceMeter):
        def measure_voltage(self, channel):
            raise OSError("no reply")

    deaf = Deaf()

    @experiment(name="Idle", columns={"x": "V"})
    def idle(run, s: kinds.SourceMeter):
        pass

    result = testing.start(idle, roles={"s": (deaf, "a")}, at_end={"s": "keep"}).wait()
    assert result.kept == {"s": {"value": None, "unit": "V"}}
    assert any("unknown" in line and "s" in line for line in result.log)
    assert result.state == "done"


def test_a_kept_value_that_is_known_adds_no_log_line(smu):
    result = testing.start(
        climb, roles={"srcs": [(smu, "a")]}, at_end={"srcs": "keep"}
    ).wait()
    assert result.log == []


# -- hidden parameters reach the function as None ----------------------------


def test_a_hidden_parameter_is_none_in_the_function():
    seen = {}

    @experiment(name="Hide", columns={"x": "V"})
    def hide(
        run,
        mode: str = Param("a", choices=("a", "b")),
        top: float = Param(1.0, when=("mode", "b")),
    ):
        seen["top"] = top

    testing.start(hide).wait()
    assert seen["top"] is None
    testing.start(hide, params={"mode": "b", "top": 3}).wait()
    assert seen["top"] == 3.0


def test_a_hidden_file_is_none_in_the_function():
    from nanoapp_sdk import File

    seen = {}

    @experiment(name="HideFile", columns={"x": "V"})
    def hide(
        run,
        mode: str = Param("a", choices=("a", "b")),
        data: File = Param(suffixes=(".csv",), max_kb=4, when=("mode", "b")),
    ):
        seen["data"] = data

    testing.start(hide).wait()
    assert seen["data"] is None
    testing.start(hide, params={"mode": "b", "data": File("a.csv", b"1")}).wait()
    assert isinstance(seen["data"], File)


# -- a parameter or instrument called field is refused -----------------------


def test_a_parameter_called_field_is_refused_with_its_place():
    with pytest.raises(
        DeclarationError, match=r"test_engine_endings_and_harness\.py:\d+.*'field'"
    ):

        @experiment(name="F", columns={"x": "V"})
        def f(run, field: float = Param(1.0)):
            pass


def test_an_instrument_called_field_is_refused():
    with pytest.raises(DeclarationError, match="'field'.*Form.field"):

        @experiment(name="F", columns={"x": "V"})
        def f(run, field: kinds.SourceMeter):
            pass


# -- kinds matched by name ----------------------------------------------------


def dc_source():
    """A fresh class each time: what two separate plugins would each write."""

    class DCSource(kinds.Kind):
        methods = ("set_level", "level")
        setting = ("level", "V", "set_level")
        level = "level"
        bound = "max_level"
        limits = ("max_level",)
        limit_units = {"max_level": "V"}

    return DCSource


DriverDC = dc_source()
ExperimentDC = dc_source()


@driver(name="Rack", channels=("c1", "c2"))
class Rack(DriverDC):
    def __init__(self):
        self.levels = {"c1": 0.0, "c2": 0.0}
        self.calls = []

    def connect(self, address=None):
        pass

    def set_level(self, channel, value):
        self.calls.append((channel, value))
        self.levels[channel] = value

    def level(self, channel):
        return self.levels[channel]


@experiment(name="Own copy", columns={"x": "V"}, check=lambda form: None)
def own_copy(run, out: ExperimentDC):
    out.set_level(0.4)
    run.emit(x=0.4)


def test_an_experiments_own_copy_of_a_kind_runs_against_the_drivers():
    rack = Rack()
    result = testing.start(own_copy, roles={"out": (rack, "c1")}).wait()
    assert result.state == "done", result.error
    assert rack.calls[0] == ("c1", 0.4)


def test_the_drivers_kind_decides_limits_and_the_walk():
    rack = Rack()
    # max_level is the driver's kind's limit; the experiment's copy has the same
    result = testing.start(
        own_copy, roles={"out": (rack, "c1")}, limits={"max_level": 0.1}
    ).wait()
    assert result.state == "failed"
    assert "max_level" in result.error.message
    assert rack.levels["c1"] == 0.0  # made safe through the driver's kind


def test_the_ports_methods_are_those_of_the_experiments_kind():
    class Narrow(kinds.Kind):
        methods = ("level",)

    Narrow.__name__ = "DCSource"
    seen = {}

    @experiment(name="Narrow", columns={"x": "V"})
    def narrow(run, out: Narrow):
        try:
            out.set_level(1.0)
        except AttributeError as error:
            seen["error"] = str(error)

    rack = Rack()
    result = testing.start(narrow, roles={"out": (rack, "c1")}).wait()
    assert result.state == "done", result.error
    assert "no method 'set_level'" in seen["error"]
    assert ("c1", 1.0) not in rack.calls


def test_a_copy_that_needs_more_methods_than_the_driver_has_is_refused():
    class Greedy(kinds.Kind):
        methods = ("set_level", "level", "reset")

    Greedy.__name__ = "DCSource"

    @experiment(name="Greedy", columns={"x": "V"})
    def greedy(run, out: Greedy):
        pass

    with pytest.raises(ParameterError, match="reset"):
        testing.start(greedy, roles={"out": (Rack(), "c1")}).wait()


def test_a_kind_of_another_name_is_still_refused():
    class Other(kinds.Kind):
        methods = ("set_level",)

    @experiment(name="Other", columns={"x": "V"})
    def other(run, out: Other):
        pass

    with pytest.raises(ParameterError, match="does not play Other"):
        testing.start(other, roles={"out": (Rack(), "c1")}).wait()


def test_check_layout_confirm_and_start_match_by_name_too():
    rack = Rack()
    roles = {"out": (rack, "c1")}
    assert testing.check(own_copy, roles=roles) == []
    assert testing.layout(own_copy, roles=roles) is None
    assert testing.confirm(own_copy, roles=roles) == []
    assert testing.start(own_copy, roles=roles).wait(timeout=20).state == "done"


class ExperimentVolt(kinds.Kind):
    methods = ("measure",)


class DriverVolt(kinds.Kind):
    methods = ("measure",)


ExperimentVolt.__name__ = DriverVolt.__name__ = "Voltmeter"


@driver(name="Mixed", channels={"out": DriverDC, "in": DriverVolt})
class Mixed(DriverDC, DriverVolt):
    def connect(self, address=None):
        pass

    def set_level(self, channel, value):
        pass

    def level(self, channel):
        return 0.0

    def measure(self, channel):
        return 0.0


def test_a_per_channel_kind_is_matched_by_name_on_its_channel():
    @experiment(name="Pair", columns={"x": "V"})
    def pair(run, src: ExperimentDC, probe: ExperimentVolt):
        run.emit(x=probe.measure())

    mixed = Mixed()
    result = testing.start(
        pair, roles={"src": (mixed, "out"), "probe": (mixed, "in")}
    ).wait()
    assert result.state == "done", result.error
    with pytest.raises(ParameterError, match="channel 'in'.*does not play DCSource"):
        testing.start(pair, roles={"src": (mixed, "in"), "probe": (mixed, "in")}).wait()


# -- the author's mistakes come out as a public error -------------------------


def sloppy_check(form):
    return "top"


def sloppy_layout(form):
    return {"x": "V"}


def sloppy_confirm(form):
    return "Sweep"


def unknown_field(form):
    return {"nowhere": "x"}


@pytest.mark.parametrize(
    "call, what, func",
    [
        (testing.check, "check", sloppy_check),
        (testing.check, "check", unknown_field),
        (testing.layout, "layout", sloppy_layout),
        (testing.confirm, "confirm", sloppy_confirm),
    ],
)
def test_a_bad_return_value_is_a_public_error_pointing_at_the_function(
    call, what, func
):
    shown = {} if what == "layout" else {"columns": {"x": "V"}}

    @experiment(name="Sloppy", **shown, **{what: func})
    def sloppy(run, top: float = Param(1.0)):
        pass

    with pytest.raises(testing.FormError) as caught:
        call(sloppy)
    text = str(caught.value)
    assert what in text and func.__name__ in text
    assert (
        "test_engine_endings_and_harness.py" in text
        and f"line {func.__code__.co_firstlineno}" in text
    )
    assert caught.value.line == func.__code__.co_firstlineno
    assert caught.value.file.endswith("test_engine_endings_and_harness.py")


def test_an_exception_inside_the_function_stays_as_it_is():
    def broken(form):
        raise KeyError("inside")

    @experiment(name="Broken", columns={"x": "V"}, check=broken)
    def broken_one(run):
        pass

    with pytest.raises(KeyError, match="inside"):
        testing.check(broken_one)


# -- a run vets the form's check first; the result says whether the function started --


def check_top(form):
    if form.top > 5:
        return {form.field("top"): "Too high"}


def check_boom(form):
    raise RuntimeError("check broke")


def check_sloppy(form):
    return "top"


def make_checked(check):
    @experiment(name="Checked", columns={"x": "V"}, check=check)
    def checked(run, gate: kinds.SourceMeter, top: float = Param(1.0)):
        gate.set_voltage(1.0)
        run.emit(x=top)

    return checked


def test_a_problem_found_by_check_fails_the_run_before_any_call(smu):
    smu.voltages["a"] = 3.0
    result = testing.start(
        make_checked(check_top), params={"top": 9}, roles={"gate": (smu, "a")}
    ).wait()
    assert result.state == "failed"
    assert result.started is False
    assert result.problems == [{"field": "top", "message": "Too high"}]
    assert "top: Too high" in result.error.message
    assert result.points == []
    assert smu.history == [] and smu.voltages["a"] == 3.0  # no call, no ending


@pytest.mark.parametrize("check", [check_boom, check_sloppy])
def test_a_plugin_error_in_check_fails_the_run_pointing_at_the_function(smu, check):
    smu.voltages["a"] = 3.0
    result = testing.start(make_checked(check), roles={"gate": (smu, "a")}).wait()
    assert result.state == "failed" and result.started is False
    assert result.problems == []
    assert result.error.file.endswith("test_engine_endings_and_harness.py")
    assert result.error.line in (
        check.__code__.co_firstlineno,
        check.__code__.co_firstlineno + 1,
    )
    assert smu.history == [] and smu.voltages["a"] == 3.0
    if check is check_boom:
        assert result.error.type == "RuntimeError"
        assert "check broke" in result.error.message


def test_a_check_that_finds_nothing_lets_the_run_start(smu):
    result = testing.start(make_checked(check_top), roles={"gate": (smu, "a")}).wait()
    assert result.state == "done" and result.started is True
    assert result.problems == []


def test_start_vets_check_too(smu):
    handle = testing.start(
        make_checked(check_top), params={"top": 9}, roles={"gate": (smu, "a")}
    )
    result = handle.wait(timeout=20)
    assert result.state == "failed" and result.started is False
    assert smu.history == []


def test_started_is_true_when_the_function_ran_and_failed(smu):
    result = testing.start(
        climb, roles={"srcs": [(smu, "a")]}, limits={"max_voltage": 0.5}
    ).wait()
    assert result.state == "failed" and result.started is True


def test_started_is_false_when_the_layout_is_refused(smu):
    assert testing.start(refused, roles={"gate": (smu, "a")}).wait().started is False
