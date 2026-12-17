"""``@driver``: a class becomes an instrument driver."""

from __future__ import annotations

import inspect
import keyword
import os
from dataclasses import dataclass

from nanoapp_sdk import kinds as _kinds
from nanoapp_sdk.declare._signature import checked_name, refuser
from nanoapp_sdk.errors import DeclarationError
from nanoapp_sdk.spec import ChannelSpec, DriverSpec


@dataclass(frozen=True)
class Switch:
    """One on/off option of a driver's channel, shown on its Instruments card.

    ``Switch(label, help=None, default=False)``: ``label`` and ``help`` are text, or one
    text per language. The driver reads the state as ``self.switches[channel][name]``
    (a ``bool``; ``default`` fills in until the user sets it) and raises ``OutputOff``
    when it finds that a channel's output went off while an experiment used it.

    Example:

        >>> from nanoapp_sdk import Switch
        >>> Switch("Check the output", default=True).default
        True
    """

    label: str | dict
    help: str | dict | None = None
    default: bool = False


MAX_SWITCHES = 4


def _switches_of(cls, refuse, switches) -> dict:
    """The manifest form of ``switches``, or ``refuse(message)``."""
    if not isinstance(switches, dict):
        refuse('switches must be a dict, example switches={"name": Switch("Label")}')
    if len(switches) > MAX_SWITCHES:
        refuse(f"{cls.__name__} has {len(switches)} switches; at most {MAX_SWITCHES}")
    data = {}
    for key, item in switches.items():
        if not isinstance(key, str) or not key.isidentifier() or keyword.iskeyword(key):
            refuse(f"switch name {key!r} is not a Python name, such as output_check")
        if not isinstance(item, Switch) or not isinstance(item.default, bool):
            refuse(f"switch '{key}' must be Switch(label, help=None, default=False)")
        entry = {
            "label": checked_name(
                refuse, item.label, f"switch '{key}' label", '"Label"'
            )
        }
        if item.help is not None:
            entry["help"] = checked_name(
                refuse, item.help, f"switch '{key}' help", '"Help"'
            )
        data[key] = {**entry, "default": item.default}
    return data


@dataclass(frozen=True)
class DeclaredDriver:
    """What ``@driver`` made of a class, stored as ``cls.__nanoapp__``.

    ``spec`` is the description (what the manifest holds and the core reads); the rest is
    what only the process that runs the class has: the class and the kind classes it plays
    (``Raw`` included when it can write and query).
    """

    spec: DriverSpec
    cls: type
    kinds: tuple


def driver(*, name: str, channels, simulated: bool = False, switches=None):
    """Mark a class as a driver and return it unchanged, with ``__nanoapp__`` set.

    The class builds on at least one kind class and has ``connect(address)`` and every
    method of the kinds it builds on. ``disconnect()`` and ``identify()`` are optional.
    ``channels`` is a non-empty list of distinct names (text); every channel then plays
    every kind the class builds on. It may instead be a dict of channel name to the
    kind, or the tuple of kinds, that channel plays: each must be one the class builds
    on, and every kind the class builds on must be played by some channel (``Raw``
    excepted). ``simulated=True`` says
    that the driver only pretends to be an instrument, so that NanoApp tags it as such
    (a plain ``True`` or ``False``; anything else is refused).
    ``switches={name: Switch(label, help=None, default=False)}`` (at most 4, names are
    Python names) adds on/off options to the channel card on Instruments. Before a run's
    first call NanoApp sets ``self.switches`` on the instance: a read-only mapping
    ``{channel: {name: bool}}`` with every declared default filled in, so
    ``self.switches[channel]["output_check"]`` says what the user chose. A driver that
    finds a channel's output off raises ``OutputOff(channel)``; the run fails and says so.

    How NanoApp uses the class. It builds the class with no arguments, so do not rely on
    ``__init__``: set up all state (the link, the identification answer) in
    ``connect(address)``, which it calls next, once, on that object.

    * ``connect(address)`` opens the link to the instrument at ``address`` (text typed
      by the user or taken from ``discover``). When nothing answers there, raise
      ``ConnectionError(f"nothing answers at {address}")``: the message is shown as it
      is, beside the instrument, as the reason it could not be connected.
    * ``identify()`` returns one line of text, usually the instrument's own answer to
      ``*IDN?``. NanoApp calls it right after ``connect`` and shows the line as the
      instrument's name on the instruments (the driver's name when there is no
      ``identify``, or when it returns ``None``). While the instrument is connected
      and no run is using it, NanoApp calls it again from time to time as an idle
      check: if it raises or does not answer, the instrument is shown as lost. So it
      must be quick, touch nothing and not change the instrument's state.
    * ``disconnect()`` closes the link. NanoApp calls it when the instrument is
      disconnected and when the worker ends, if the instrument was connected. It only
      lets go of the link: the kind brings an output to its safe state when a run ends,
      so ``disconnect`` need not change a level.

    Every mistake raises ``DeclarationError`` when the file is loaded, starting with the
    file name and the class's line and naming what is missing. A class that is not
    written as a subclass of a kind but has callable ``write`` and ``query`` plays
    ``kinds.Raw`` all the same.

    Example:

        >>> from nanoapp_sdk import driver, kinds
        >>> @driver(name="Toy meter", channels=("a",))
        ... class Toy(kinds.SourceMeter):
        ...     def connect(self, address):
        ...         pass
        ...     def set_current_limit(self, channel, amps):
        ...         pass
        ...     def set_voltage(self, channel, volts):
        ...         pass
        ...     def measure_voltage(self, channel):
        ...         return 0.0
        ...     def measure_current(self, channel):
        ...         return 0.0
        >>> [c.name for c in Toy.__nanoapp__.spec.channels]
        ['a']
        >>> Toy.__nanoapp__.kinds == (kinds.SourceMeter,)
        True
        >>> Toy.__nanoapp__.spec.simulated
        False

    One instrument with several kinds, each channel playing its own:

        >>> class ToySource(kinds.Kind):
        ...     methods = ("set_level",)
        >>> class ToyMeter(kinds.Kind):
        ...     methods = ("read_level",)
        >>> @driver(name="Toy two-kind", channels={"out": ToySource, "in": (ToyMeter,)})
        ... class TwoKinds(ToySource, ToyMeter):
        ...     def connect(self, address):
        ...         pass
        ...     def set_level(self, channel, value):
        ...         pass
        ...     def read_level(self, channel):
        ...         return 0.0
        >>> spec = TwoKinds.__nanoapp__.spec
        >>> [(c.name, c.kinds) for c in spec.channels]
        [('out', ('ToySource',)), ('in', ('ToyMeter',))]

    Letting NanoApp find your instrument:

    A driver may also define ``discover(self)``, which lists the instruments it can find.
    Each item is an address (text) or a pair ``(address, description)`` of two texts.
    It may be called before ``connect`` and while connected, on the same object: it must
    not need a connection and must not change the instrument's state. Without it, the instrument is added by typing its address.

        >>> @driver(name="Toy finder", channels=("a",), simulated=True)
        ... class Finder(Toy):
        ...     def discover(self):
        ...         return [("TOY::1", "Toy meter 1"), "TOY::2"]
        >>> Finder().discover()
        [('TOY::1', 'Toy meter 1'), 'TOY::2']
        >>> Finder.__nanoapp__.spec.simulated
        True

    What ``connect`` may do. NanoApp connects an instrument as soon as a project opens,
    before anyone has chosen a voltage. So ``connect`` must only open the link and
    identify the instrument. It must never switch an output on, reset the instrument or
    change a level; leave that to ``set_voltage`` and the other kind methods::

        def connect(self, address):      # right: open the link, ask who is there
            self.link = open_link(address); self.idn = self.link.query("*IDN?")
        def connect(self, address):      # wrong: the output goes on at once
            self.link = open_link(address); self.link.write("OUTP ON")

    How long ``discover`` may take. NanoApp asks every driver in a short-lived worker
    and gives up on one that has not answered after 15 seconds, saying so next to that
    driver. So answer within a few seconds and do not wait for a connection::

        def discover(self):              # right: one quick look at the bus
            return [a for a in list_resources(timeout=2)]
        def discover(self):              # wrong: needs a link and a long scan
            self.connect(self.default); return self.scan_every_address()

    A complete driver, for a single-channel source meter on a pretend link. The class
    owns its link and its state; ``Link`` stands in for a serial or VISA session, with
    a 1 kilo-ohm load behind it:

        >>> class Link:
        ...     def __init__(self, address):
        ...         if address != "PRETEND::1":
        ...             raise ConnectionError(f"nothing answers at {address}")
        ...         self.volts = 0.0
        ...     def query(self, text):
        ...         if text == "*IDN?":
        ...             return "ACME,P100,0,1.0"
        ...         return str(self.volts if text == "V?" else self.volts / 1000)
        ...     def write(self, text):
        ...         self.volts = float(text.split()[1])
        >>> @driver(name="ACME P100", channels=("main",))
        ... class P100(kinds.SourceMeter):
        ...     def discover(self):
        ...         return [("PRETEND::1", "ACME P100")]
        ...     def connect(self, address):
        ...         self.link = Link(address)
        ...     def identify(self):
        ...         return self.link.query("*IDN?")
        ...     def set_current_limit(self, channel, amps):
        ...         pass
        ...     def set_voltage(self, channel, volts):
        ...         self.link.write(f"VOLT {volts}")
        ...     def measure_voltage(self, channel):
        ...         return float(self.link.query("V?"))
        ...     def measure_current(self, channel):
        ...         return float(self.link.query("I?"))
        ...     def disconnect(self):
        ...         self.link = None
        >>> meter = P100()
        >>> meter.connect("PRETEND::1")
        >>> meter.identify()
        'ACME,P100,0,1.0'
        >>> meter.set_voltage("main", 0.5)
        >>> meter.measure_current("main")
        0.0005
        >>> meter.disconnect()
        >>> P100().connect("PRETEND::9")
        Traceback (most recent call last):
          ...
        ConnectionError: nothing answers at PRETEND::9

    To try a driver in an experiment, see ``testing.start``: there your object is used as
    you give it, so call ``connect`` yourself first.
    """

    def decorate(cls):
        refuse = refuser(_where(cls))
        text = checked_name(refuse, name, "the driver's name", '"Keithley 2636B"')
        if not isinstance(simulated, bool):
            refuse(
                f"{cls.__name__}: simulated must be True or False, "
                f"for example simulated=True; got {simulated!r}"
            )
        by_channel = isinstance(channels, dict)
        if (
            isinstance(channels, (str, bytes))
            or not isinstance(channels, (list, tuple, dict))
            or not channels
        ):
            refuse(
                'channels must be a non-empty list of names, for example channels=("a", "b"), '
                "or a dict of kinds per channel, for example {'a': kinds.SourceMeter}"
            )
        for channel in channels:
            if not isinstance(channel, str) or not channel:
                refuse(
                    f'channels must be names written as text, such as "a"; got {channel!r}'
                )
        if len(set(channels)) != len(channels):
            refuse(f"channels must be distinct; got {tuple(channels)!r}")

        played = _kinds_of(cls)
        if not played:
            refuse(
                f"{cls.__name__} plays no kind: write 'class {cls.__name__}(kinds.SourceMeter)' "
                "or another kind from nanoapp_sdk.kinds"
            )
        if not callable(getattr(cls, "connect", None)):
            refuse(
                f"{cls.__name__} has no connect(address): add 'def connect(self, address)'"
            )
        for kind in played:
            kind.describe()  # a kind that cannot walk must not run unbounded
            for method in kind.methods:
                if not callable(getattr(cls, method, None)):
                    refuse(
                        f"{cls.__name__} is missing '{method}', which {kind.__name__} needs: "
                        f"add 'def {method}(self, ...)'"
                    )

        if by_channel:
            channel_kinds = {}
            for channel, given in channels.items():
                members = given if isinstance(given, (list, tuple)) else (given,)
                for kind in members:
                    if not (isinstance(kind, type) and issubclass(kind, _kinds.Kind)):
                        refuse(
                            f"channel '{channel}': {kind!r} is not a kind; write a "
                            "class from nanoapp_sdk.kinds, such as kinds.SourceMeter"
                        )
                if not members or len(set(members)) != len(members):
                    refuse(
                        f"channel '{channel}': write one kind, or a tuple of distinct "
                        f"kinds, for example {{'{channel}': {played[0].__name__}}}; "
                        f"got {given!r}"
                    )
                for kind in members:
                    if kind not in played:
                        refuse(
                            f"channel '{channel}': {kind.__name__} is not a kind "
                            f"{cls.__name__} builds on; add it to the class's bases"
                        )
                channel_kinds[channel] = tuple(members)
            for kind in played:
                if kind is not _kinds.Raw and not any(
                    kind in members for members in channel_kinds.values()
                ):
                    refuse(
                        f"{kind.__name__} is built on by {cls.__name__} but no channel "
                        f"plays it; name it in channels, for example "
                        f"{{'a': {kind.__name__}}}, or remove it from the class's bases"
                    )
        else:
            channel_kinds = {channel: played for channel in channels}

        specs = []
        for kind in played:
            try:
                specs.append(kind.spec())
            except DeclarationError as error:
                refuse(str(error))
        cls.__nanoapp__ = DeclaredDriver(
            spec=DriverSpec(
                entry=f"{cls.__module__}:{cls.__name__}",
                name=text,
                kinds=tuple(specs),
                channels=tuple(
                    ChannelSpec(
                        channel, tuple(k.__name__ for k in channel_kinds[channel])
                    )
                    for channel in channels
                ),
                simulated=simulated,
                discover=callable(getattr(cls, "discover", None)),
                switches=_switches_of(cls, refuse, switches or {}),
            ),
            cls=cls,
            kinds=played,
        )
        return cls

    return decorate


_DECLARATIONS = (
    "methods limits limit_units default_limits optional_limits readings setting whole_instrument by_methods label "
    "level bound zero safe at_end"
).split()


def _kinds_of(cls) -> tuple:
    """The kinds the class builds on, in MRO order, then Raw if it has write and query.

    A class on a kind that declares anything of its own (``at_end = ("keep",)`` is
    enough) is a kind of its own: it, not the kind it refines, is the one played.
    """
    found = []
    for base in cls.__mro__[1:]:
        if (
            issubclass(base, _kinds.Kind)
            and any(name in base.__dict__ for name in _DECLARATIONS)
            and "__nanoapp__" not in base.__dict__
        ):
            found.append(base)
    found = [
        k for k in found if not any(o is not k and issubclass(o, k) for o in found)
    ]
    if (
        not any(issubclass(k, _kinds.Raw) for k in found)
        and callable(getattr(cls, "write", None))
        and callable(getattr(cls, "query", None))
    ):
        found.append(_kinds.Raw)
    return tuple(found)


def _where(cls) -> str:
    """``file.py:line`` of the ``class`` statement, as well as it can be found."""
    try:
        lines, first = inspect.getsourcelines(cls)
        for offset, text in enumerate(lines):
            if text.lstrip().startswith("class "):
                return f"{os.path.basename(inspect.getsourcefile(cls) or '?')}:{first + offset}:"
    except (OSError, TypeError):
        pass
    for member in vars(cls).values():
        code = getattr(member, "__code__", None)
        if code is not None:
            return f"{os.path.basename(code.co_filename)}:{code.co_firstlineno}:"
    return f"{cls.__module__}.{cls.__name__}:"
