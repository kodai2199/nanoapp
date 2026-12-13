"""F11: a class marked with @driver, and every way to mark it wrongly."""

import pytest

from nanoapp_sdk import DeclarationError, driver, kinds
from nanoapp_sdk.declare.driver import DeclaredDriver


def _channels(decl):
    return tuple(channel.name for channel in decl.spec.channels)


def _channel_kinds(decl):
    """Channel name -> the names of the kinds it plays, as the manifest holds them."""
    return {channel.name: channel.kinds for channel in decl.spec.channels}


def _named(classes):
    return tuple(kind.__name__ for kind in classes)


class Meter(kinds.SourceMeter):
    def __init__(self, serial="none"):
        self.serial = serial

    def connect(self, address):
        self.address = address

    def set_voltage(self, channel, volts):
        pass

    def measure_voltage(self, channel):
        return 0.0

    def measure_current(self, channel):
        return 0.0


def test_the_class_is_returned_unchanged_and_carries_its_declaration():
    marked = driver(name="My source meter", channels=("1", "2"))(Meter)
    assert marked is Meter
    assert Meter(serial="42").serial == "42"
    spec = Meter.__nanoapp__
    assert isinstance(spec, DeclaredDriver)
    assert (spec.spec.kind, spec.spec.name, spec.cls) == (
        "driver",
        "My source meter",
        Meter,
    )
    assert spec.kinds == (kinds.SourceMeter,)
    assert _channels(spec) == ("1", "2")


def test_a_driver_with_write_and_query_also_plays_raw():
    @driver(name="Talkative", channels=["1"])
    class Talkative(Meter):
        def write(self, command):
            pass

        def query(self, command):
            return ""

    assert Talkative.__nanoapp__.kinds == (kinds.SourceMeter, kinds.Raw)
    assert _channels(Talkative.__nanoapp__) == ("1",)


def test_a_driver_may_be_raw_only_or_play_a_kind_from_outside_the_sdk():
    class Thermometer(kinds.Kind):
        methods = ("read_temperature",)

    @driver(name="Box", channels=("1",))
    class Box(kinds.Raw):
        def connect(self, address):
            pass

        def write(self, command):
            pass

        def query(self, command):
            return ""

    @driver(name="Probe", channels=("stage",))
    class Probe(Thermometer):
        def connect(self, address):
            pass

        def read_temperature(self, channel):
            return 4.2

    assert Box.__nanoapp__.kinds == (kinds.Raw,)
    assert Probe.__nanoapp__.kinds == (Thermometer,)


def refused(cls, **kwargs):
    options = {"name": "Bad", "channels": ("1",)} | kwargs
    with pytest.raises(DeclarationError) as caught:
        driver(**options)(cls)
    return str(caught.value)


def test_the_message_starts_with_the_file_and_line_of_the_class():
    class NoKind:
        def connect(self, address):
            pass

    message = refused(NoKind)
    assert message.startswith("test_driver.py:")
    assert "kinds." in message


def test_a_missing_method_is_named():
    class Incomplete(kinds.SourceMeter):
        def connect(self, address):
            pass

        def set_voltage(self, channel, volts):
            pass

        def measure_voltage(self, channel):
            return 0.0

    assert "measure_current" in refused(Incomplete)


def test_connect_is_required():
    class NoConnect(kinds.Raw):
        def write(self, command):
            pass

        def query(self, command):
            return ""

    assert "connect" in refused(NoConnect)


@pytest.mark.parametrize(
    ("kwargs", "word"),
    [
        ({"channels": ()}, "channels"),
        ({"channels": ("1", "1")}, "channels"),
        ({"channels": (1, 2)}, "channels"),
        ({"channels": "ab"}, "channels"),
        ({"name": ""}, "name"),
    ],
)
def test_wrong_names_and_channels_are_refused(kwargs, word):
    assert word in refused(Meter, **kwargs)


def test_a_driver_is_not_simulated_unless_it_says_so():
    marked = driver(name="Real", channels=("1",))(type("Real", (Meter,), {}))
    assert marked.__nanoapp__.spec.simulated is False
    fake = driver(name="Fake", channels=("1",), simulated=True)(
        type("Fake", (Meter,), {})
    )
    assert fake.__nanoapp__.spec.simulated is True


@pytest.mark.parametrize("value", [1, 0, "yes", None, 1.0])
def test_simulated_must_be_a_bool_and_the_message_names_the_driver(value):
    class Odd(Meter):
        pass

    message = refused(Odd, simulated=value)
    assert "Odd" in message and "simulated" in message and "True" in message


# M6.4 F2: kinds per channel ---------------------------------------------------------


class Reader(kinds.Kind):
    methods = ("read_x",)


class Output(kinds.Kind):
    methods = ("set_y",)


class Both(Reader, Output):
    def connect(self, address):
        pass

    def read_x(self, channel):
        return 0.0

    def set_y(self, channel, value):
        pass


def test_a_tuple_of_channels_plays_every_kind_on_every_channel():
    driver(name="Both", channels=("a", "b"))(Both)
    spec = Both.__nanoapp__
    assert _channels(spec) == ("a", "b")
    both = _named(spec.kinds)
    assert _channel_kinds(spec) == {"a": both, "b": both}
    assert set(spec.kinds) == {Reader, Output}


def test_channels_may_be_a_dict_of_kinds_per_channel():
    class Split(Both):
        pass

    driver(
        name="Split", channels={"in1": Reader, "out1": (Output,), "x": (Reader, Output)}
    )(Split)
    spec = Split.__nanoapp__
    assert _channels(spec) == ("in1", "out1", "x")
    assert _channel_kinds(spec) == {
        "in1": _named((Reader,)),
        "out1": _named((Output,)),
        "x": _named((Reader, Output)),
    }


def test_a_channel_kind_the_class_does_not_build_on_is_refused():
    class Lonely(Reader):
        def connect(self, address):
            pass

        def read_x(self, channel):
            return 0.0

    with pytest.raises(DeclarationError) as caught:
        driver(name="Lonely", channels={"aux1": Output, "m": Reader})(Lonely)
    assert (
        "channel 'aux1': Output is not a kind Lonely builds on; "
        "add it to the class's bases" in str(caught.value)
    )


def test_a_kind_no_channel_plays_is_refused():
    class Idle(Both):
        pass

    with pytest.raises(DeclarationError, match="Output.*no channel"):
        driver(name="Idle", channels={"a": Reader})(Idle)


def test_raw_need_not_be_played_by_a_channel():
    class Chatty(Reader):
        def connect(self, address):
            pass

        def read_x(self, channel):
            return 0.0

        def write(self, command):
            pass

        def query(self, command):
            return ""

    driver(name="Chatty", channels={"a": Reader})(Chatty)
    assert _channel_kinds(Chatty.__nanoapp__) == {"a": _named((Reader,))}
    assert kinds.Raw in Chatty.__nanoapp__.kinds


@pytest.mark.parametrize(
    "channels",
    [
        {},
        {"": Reader},
        {3: Reader},
        {"a": ()},
        {"a": "Reader"},
        {"a": (Reader, Reader)},
        {"a": [3]},
    ],
)
def test_wrong_channel_dicts_are_refused(channels):
    class Any(Both):
        pass

    with pytest.raises(DeclarationError):
        driver(name="Any", channels=channels)(Any)


# M6.4 review: a kind that only overrides declarations, bad members, Raw -------------


class Gentle(kinds.SourceMeter):
    at_end = ("keep",)


class GentleMeter(Gentle):
    def connect(self, address):
        pass

    def set_voltage(self, channel, volts):
        pass

    def measure_voltage(self, channel):
        return 0.0

    def measure_current(self, channel):
        return 0.0


def test_a_kind_that_only_overrides_declarations_is_a_kind_of_its_own():
    class Plain(GentleMeter):
        pass

    driver(name="Gentle", channels=("a",))(Plain)
    spec = Plain.__nanoapp__
    assert spec.kinds == (Gentle,)
    assert _channel_kinds(spec) == {"a": _named((Gentle,))}


def test_a_dict_of_channels_may_name_such_a_kind():
    class Named(GentleMeter):
        pass

    driver(name="Gentle", channels={"a": Gentle})(Named)
    assert _channel_kinds(Named.__nanoapp__) == {"a": _named((Gentle,))}


def test_a_driver_on_a_kind_that_overrides_raw_does_not_play_raw_twice():
    class Quiet(kinds.Raw):
        at_end = ("keep",)

    @driver(name="Quiet", channels=("a",))
    class QuietBox(Quiet):
        def connect(self, address):
            pass

        def write(self, command):
            pass

        def query(self, command):
            return ""

    assert QuietBox.__nanoapp__.kinds == (Quiet,)


@pytest.mark.parametrize("member", [[Reader], {"x": 1}, 3, "Reader", None])
def test_a_member_that_is_not_a_kind_is_a_declaration_error(member):
    class Odd(Both):
        pass

    with pytest.raises(DeclarationError, match="channel 'a'"):
        driver(name="Odd", channels={"a": (Reader, member)})(Odd)
    with pytest.raises(DeclarationError, match="channel 'a'"):
        driver(name="Odd", channels={"a": [member]})(Odd)


def test_the_channels_error_mentions_the_dict_form():
    class Odd(Both):
        pass

    with pytest.raises(DeclarationError, match="dict"):
        driver(name="Odd", channels=())(Odd)
    with pytest.raises(DeclarationError, match="dict"):
        driver(name="Odd", channels=3)(Odd)


class Voice(Reader):
    def connect(self, address):
        pass

    def read_x(self, channel):
        return 0.0

    def write(self, command):
        pass

    def query(self, command):
        return ""


def test_raw_follows_one_rule_in_both_forms_it_is_played_when_the_channel_lists_all():
    class AsTuple(Voice):
        pass

    class AsDict(Voice):
        pass

    class AsDictNamed(Voice):
        pass

    driver(name="Voice", channels=("a",))(AsTuple)
    driver(name="Voice", channels={"a": Reader})(AsDict)
    driver(name="Voice", channels={"a": (Reader, kinds.Raw)})(AsDictNamed)
    # the tuple form means "every kind the class plays", so Raw is there; the dict
    # form means "what is named", so Raw is there when named and only then
    assert _channel_kinds(AsTuple.__nanoapp__) == {"a": _named((Reader, kinds.Raw))}
    assert _channel_kinds(AsDict.__nanoapp__) == {"a": _named((Reader,))}
    assert _channel_kinds(AsDictNamed.__nanoapp__) == _channel_kinds(
        AsTuple.__nanoapp__
    )


def test_a_kind_that_cannot_walk_is_refused_when_the_driver_is_decorated():
    class Hv(kinds.Kind):
        methods = ("set_v", "get_v")
        limits = ("max_v", "max_step")
        setting = ("v", "V", "set_v")
        bound = "max_v"  # no level: it could never walk

    class Supply(Hv):
        def connect(self, address):
            pass

        def set_v(self, channel, volts):
            pass

        def get_v(self, channel):
            return 0.0

    with pytest.raises(
        DeclarationError,
        match=r"^test_driver\.py:\d+: kind Hv declares a setting but no level",
    ):
        driver(name="Supply", channels=("a",))(Supply)
