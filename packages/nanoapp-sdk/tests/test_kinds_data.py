"""M6.4 F1/F8/D11: a kind's safety and words as declarations, and a kind as plain data."""

import inspect
import re

import pytest

from nanoapp_sdk import DeclarationError, LimitError, kinds


class FakeLink:
    """The parts of a link a kind uses, on a made-up level."""

    def __init__(self, limits=None, level=0.0):
        self.limits = dict(limits or {})
        self.name = "src"
        self.state = {}
        self.sent = []
        self.slept = []
        self.checkpoints = 0
        self.level = level

    def send(self, method, *args):
        self.sent.append((method, *args))
        if method == "set_level":
            self.level = args[0]
        if method == "get_level":
            return self.level
        return None

    def sleep(self, seconds):
        self.slept.append(seconds)

    def checkpoint(self):
        self.checkpoints += 1

    def log(self, message):
        pass


class Heater(kinds.Kind):
    methods = ("set_power", "read_power", "read_temperature", "cool_down")
    limits = ("max_power", "max_step", "step_delay")
    limit_units = {"max_power": "W", "max_step": "W", "step_delay": "s"}
    readings = (("temperature", "K", "read_temperature"),)
    setting = ("power", "W", "set_power")
    level = "read_power"
    bound = "max_power"
    zero = 0.0
    safe = "cool_down"
    label = {"en": "Heater", "it": "Riscaldatore"}
    at_end = ("keep", "zero")


class Plain(kinds.Kind):
    methods = ("read_a",)


class Level(kinds.Kind):
    methods = ("set_level", "get_level")
    limits = ("max_level",)
    limit_units = {"max_level": "mV"}
    setting = ("level", "mV", "set_level")
    level = "get_level"
    bound = "max_level"


# the declarations ----------------------------------------------------------------------


def test_the_new_attributes_have_safe_defaults():
    assert Plain.label is None and Plain.level is None and Plain.bound is None
    assert Plain.zero == 0.0 and Plain.safe is None
    assert Plain.at_end == ("zero",)


def test_source_meter_is_declarations_only():
    assert kinds.SourceMeter.level == "measure_voltage"
    assert kinds.SourceMeter.bound == "max_voltage"
    assert kinds.SourceMeter.setting == ("voltage", "V", "set_voltage")
    assert kinds.SourceMeter.label == {"en": "Source meter", "it": "Source meter"}
    assert kinds.SourceMeter.at_end == ("zero", "keep")
    for name in ("call", "make_safe", "_walk"):
        assert name not in vars(kinds.SourceMeter)


def test_raw_ends_kept_and_has_a_label():
    assert kinds.Raw.at_end == ("keep",)
    assert kinds.Raw.label == {"en": "Raw", "it": "Grezzo"}


@pytest.mark.parametrize(
    ("change", "word"),
    [
        ({"level": "nope"}, "level"),
        ({"safe": "nope"}, "safe"),
        ({"bound": "max_nope"}, "bound"),
        ({"setting": ("x", "V", "nope")}, "setting"),
        ({"at_end": ()}, "at_end"),
        ({"at_end": ("zero", "zero")}, "at_end"),
        ({"at_end": ("stay",)}, "at_end"),
        ({"label": {"it": "Solo"}}, "label"),
        ({"label": 5}, "label"),
    ],
)
def test_describe_refuses_a_wrong_declaration_naming_the_kind_and_field(change, word):
    wrong = type("Wrong", (kinds.Kind,), {**vars(Heater), **change})
    with pytest.raises(DeclarationError, match="Wrong") as caught:
        wrong.describe()
    assert word in str(caught.value)


# the generic walk ----------------------------------------------------------------------


def test_the_walk_goes_in_steps_and_lands_on_the_target():
    link = FakeLink({"max_step": 1.0, "step_delay": 0.5})
    Level.call(link, "set_level", 3.0)
    assert [a[1] for a in link.sent if a[0] == "set_level"] == [1.0, 2.0, 3.0]
    assert ("get_level",) in link.sent  # the start is read once
    assert link.state["level"] == 3.0
    assert link.slept == [0.5, 0.5] and link.checkpoints == 2


def test_the_walk_starts_from_the_state_not_from_a_read():
    link = FakeLink()
    link.state["level"] = 1.0
    Level.call(link, "set_level", 2.0)
    assert link.sent == [("set_level", 2.0)]


def test_beyond_the_bound_nothing_is_sent():
    link = FakeLink({"max_level": 5.0})
    with pytest.raises(LimitError, match=r"beyond the limit of 5.0 mV \(max_level\)"):
        Level.call(link, "set_level", -6.0)
    assert link.sent == []


@pytest.mark.parametrize("value", [True, "1", float("nan"), float("inf"), None])
def test_the_walk_refuses_what_is_not_a_finite_number(value):
    with pytest.raises(TypeError, match=r"level must be a finite number, in mV"):
        Level.call(FakeLink(), "set_level", value)


def test_the_setter_takes_exactly_one_value():
    with pytest.raises(
        TypeError, match=r"src.set_level\(\) takes one value, the level"
    ):
        Level.call(FakeLink(), "set_level", 1.0, 2.0)


def test_another_method_goes_straight_to_the_driver():
    link = FakeLink()
    Level.call(link, "get_level")
    assert link.sent == [("get_level",)]


def test_a_kind_without_a_level_refuses_to_run():
    class NoLevel(kinds.Kind):
        methods = ("set_x",)
        setting = ("x", "V", "set_x")

    link = FakeLink()
    # nothing is sent unbounded: the call and the walk to safety both refuse
    with pytest.raises(DeclarationError, match="declares a setting but no level"):
        NoLevel.call(link, "set_x", 1.0, 2.0)
    with pytest.raises(DeclarationError, match="declares a setting but no level"):
        NoLevel.make_safe(link)
    assert link.sent == []
    # such a kind is a mistake, and describe() says so
    with pytest.raises(DeclarationError, match="declares a setting but no level"):
        NoLevel.describe()


def test_make_safe_walks_to_zero_then_calls_safe():
    link = FakeLink({"max_step": 1.0}, level=2.0)
    Heater_ = type("H", (kinds.Kind,), {**vars(Heater), "zero": 1.0})
    link.state["power"] = 3.0
    Heater_.make_safe(link)
    assert link.sent == [("set_power", 2.0), ("set_power", 1.0), ("cool_down",)]


def test_make_safe_with_only_a_safe_method():
    class OnlySafe(kinds.Kind):
        methods = ("park",)
        safe = "park"

    link = FakeLink()
    OnlySafe.make_safe(link)
    assert link.sent == [("park",)]


def test_make_safe_of_a_plain_kind_does_nothing():
    link = FakeLink()
    Plain.make_safe(link)
    assert link.sent == []


# a kind as data ------------------------------------------------------------------------


def test_describe_lists_the_keys_in_order_and_omits_the_empty_ones():
    data = Heater.describe()
    assert list(data) == [
        "name",
        "label",
        "methods",
        "limits",
        "limit_units",
        "readings",
        "setting",
        "level",
        "bound",
        "zero",
        "safe",
        "at_end",
    ]
    assert data["readings"] == [["temperature", "K", "read_temperature"]]
    assert data["setting"] == ["power", "W", "set_power"]
    assert data["methods"] == list(Heater.methods)
    assert data["at_end"] == ["keep", "zero"]
    assert data["zero"] == 0.0 and isinstance(data["zero"], float)
    assert list(Plain.describe()) == ["name", "methods", "zero", "at_end"]


def test_describe_says_whole_instrument_and_by_methods_when_true():
    data = kinds.Raw.describe()
    assert data["whole_instrument"] is True and data["by_methods"] is True
    assert list(data)[-2:] == ["whole_instrument", "by_methods"]
    assert "whole_instrument" not in kinds.SourceMeter.describe()


@pytest.mark.parametrize("kind", [kinds.SourceMeter, kinds.Raw, Heater, Plain, Level])
def test_a_kind_survives_the_round_trip(kind):
    built = kinds.from_data(kind.describe())
    assert built.__name__ == kind.__name__
    assert built.describe() == kind.describe()


def test_a_kind_from_data_works_like_the_class_and_is_not_found_by_name():
    built = kinds.from_data(Level.describe())
    link = FakeLink({"max_step": 1.0})
    built.call(link, "set_level", 2.0)
    assert [a[1] for a in link.sent if a[0] == "set_level"] == [1.0, 2.0]
    assert built is not Level
    assert kinds.by_name("SourceMeter") is kinds.SourceMeter


def test_a_kind_from_data_never_shadows_a_registered_kind():
    built = kinds.from_data(kinds.SourceMeter.describe())
    assert built is not kinds.SourceMeter
    assert kinds.by_name("SourceMeter") is kinds.SourceMeter


@pytest.mark.parametrize(
    ("change", "word"),
    [
        ({"name": ""}, "name"),
        ({"name": 3}, "name"),
        ({"methods": "read"}, "methods"),
        ({"limit_units": {"max_x": "V"}}, "limit_units"),
        ({"readings": [["t", "K"]]}, "readings"),
        ({"setting": ["power"]}, "setting"),
        ({"level": "nope"}, "level"),
        ({"zero": "0"}, "zero"),
        ({"at_end": []}, "at_end"),
        ({"at_end": ["stay"]}, "at_end"),
        ({"label": {"it": "x"}}, "label"),
    ],
)
def test_from_data_refuses_invalid_data_naming_the_field(change, word):
    with pytest.raises(ValueError, match=word):
        kinds.from_data({**Heater.describe(), **change})


def test_from_data_refuses_what_is_not_a_dict():
    with pytest.raises(ValueError, match="name"):
        kinds.from_data("Heater")


# M6.4 review: shapes, duplicates, orphans ------------------------------------------------


def _wrong(change, base=Heater):
    return type("Wrong", (kinds.Kind,), {**vars(base), **change})


@pytest.mark.parametrize(
    ("change", "word"),
    [
        ({"methods": "set_power"}, "trailing comma"),
        ({"limits": "max_power"}, "trailing comma"),
        ({"readings": "temperature"}, "trailing comma"),
        ({"readings": ("temperature",)}, "readings"),
        ({"readings": (("temperature", "K"),)}, "readings"),
        ({"readings": (("temperature", "K", 3),)}, "readings"),
        ({"methods": ("set_power", 3)}, "methods"),
        ({"limit_units": "W"}, "limit_units"),
        ({"limit_units": {"max_power": 3}}, "limit_units"),
        ({"limit_units": {"max_nope": "W"}}, "max_nope"),
        (
            {"methods": ("set_power", "read_power", "read_power", "read_temperature")},
            "repeated",
        ),
        ({"limits": ("max_power", "max_power", "max_step")}, "repeated"),
        (
            {
                "readings": (
                    ("temperature", "K", "read_temperature"),
                    ("temperature", "C", "read_temperature"),
                )
            },
            "repeated",
        ),
        ({"readings": (("temperature", "K", "read_nope"),)}, "read_nope"),
        ({"level": None}, "declares a setting but no level"),
        ({"whole_instrument": 1}, "whole_instrument"),
    ],
)
def test_describe_refuses_wrong_shapes_duplicates_and_orphans(change, word):
    with pytest.raises(DeclarationError, match="Wrong") as caught:
        _wrong(change).describe()
    assert word in str(caught.value)


def test_a_bare_string_for_methods_says_to_write_a_tuple():
    with pytest.raises(DeclarationError, match=r"\(\"read\",\)"):
        _wrong({"methods": "read", "setting": None, "level": None}).describe()


@pytest.mark.parametrize(
    "change",
    [
        {"setting": None, "level": None},  # bound, max_step but nothing to set
        {"setting": None, "level": None, "bound": None},  # max_step alone
    ],
)
def test_a_bound_or_a_max_step_needs_a_setting(change):
    with pytest.raises(DeclarationError, match="Wrong.*no setting"):
        _wrong(change).describe()


def test_a_kind_that_limits_nothing_it_sets_is_fine_without_a_setting():
    kind = _wrong(
        {
            "setting": None,
            "level": None,
            "bound": None,
            "limits": ("max_power",),
            "limit_units": {"max_power": "W"},
        }
    )
    assert "setting" not in kind.describe()


@pytest.mark.parametrize(
    ("change", "word"),
    [
        ({"readings": "temperature"}, "readings"),
        ({"methods": ["a", "a"]}, "repeated"),
        ({"limits": ["max_power", "max_power", "max_step", "step_delay"]}, "repeated"),
        ({"readings": [["t", "K", "read_nope"]]}, "read_nope"),
        ({"limit_units": {"max_nope": "W"}}, "max_nope"),
        ({"setting": None}, "bound"),
    ],
)
def test_from_data_refuses_duplicates_and_orphans(change, word):
    with pytest.raises(ValueError, match=word):
        kinds.from_data({**Heater.describe(), **change})


def test_from_data_refuses_unknown_keys_naming_them():
    with pytest.raises(ValueError, match=r"bond.*setings|setings.*bond"):
        kinds.from_data({"name": "K", "methods": ["a"], "setings": [], "bond": "x"})


def test_the_round_trip_never_breaks_on_a_kind_describe_accepted():
    for kind in (Heater, Level, Plain, kinds.SourceMeter, kinds.Raw):
        assert kinds.from_data(kind.describe()).describe() == kind.describe()


# by_name -----------------------------------------------------------------------------


def test_by_name_skips_driver_classes():
    from nanoapp_sdk import driver

    class Gauge(kinds.Kind):
        methods = ("read_gauge",)

    @driver(name="Gauge driver", channels=("a",))
    class GaugeDriver(Gauge):
        def connect(self, address):
            pass

        def read_gauge(self, channel):
            return 0.0

    assert kinds.by_name("Gauge") is Gauge
    with pytest.raises(LookupError, match="no kind named 'GaugeDriver'"):
        kinds.by_name("GaugeDriver")


def test_two_kinds_with_one_name_are_refused_naming_both():
    first = type("Twin", (kinds.Kind,), {"methods": ("a",), "__module__": "mod_one"})
    second = type("Twin", (kinds.Kind,), {"methods": ("b",), "__module__": "mod_two"})
    with pytest.raises(
        LookupError, match=r"Twin.*mod_one.*mod_two|Twin.*mod_two.*mod_one"
    ):
        kinds.by_name("Twin")
    assert kinds.by_name("SourceMeter") is kinds.SourceMeter  # others unaffected
    assert first and second


def test_a_class_written_on_a_kind_from_data_is_found_by_name():
    built = kinds.from_data({"name": "BuiltBase", "methods": ["q"]})

    class OnBuilt(built):
        pass

    assert kinds.by_name("OnBuilt") is OnBuilt
    with pytest.raises(LookupError):
        kinds.by_name("BuiltBase")


# kind errors point at the author's line ------------------------------------------


def test_a_kind_error_starts_with_the_file_and_line_of_the_kind_class():
    class Odd(kinds.Kind):
        methods = ("read_x",)
        level = "read_y"

    line = inspect.getsourcelines(Odd)[1]
    with pytest.raises(DeclarationError) as caught:
        Odd.describe()
    assert re.match(rf"test_kinds_data\.py:{line}: kind Odd: level ", str(caught.value))


def test_a_kind_built_from_data_keeps_its_plain_message():
    with pytest.raises(ValueError, match=r"^kind Odd: level "):
        kinds.from_data({"name": "Odd", "methods": ["read_x"], "level": "read_y"})


def test_the_old_ending_name_is_refused_naming_keep():
    with pytest.raises(
        ValueError, match=r'at_end must list the endings, "zero" or "keep"'
    ):
        kinds.from_data({"name": "Odd", "methods": ["read_x"], "at_end": ["hold"]})

    class Old(kinds.Kind):
        methods = ("read_x",)
        at_end = ("hold",)

    with pytest.raises(DeclarationError, match=r'may only list "zero" and "keep"'):
        Old.describe()
