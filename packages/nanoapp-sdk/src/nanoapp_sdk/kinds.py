"""Kinds: what an instrument can do, whatever its model."""

from __future__ import annotations

import contextlib
import math

from nanoapp_sdk.spec import KindSpec
from ._text import check_text
from .errors import DeclarationError, LimitError

__all__ = [
    "Kind",
    "Raw",
    "SourceMeter",
    "TemperatureController",
    "by_name",
    "from_data",
]

_SENTINEL = 9.9e37  # SCPI's "infinity"; 9.91e37 is its "not a number"
MAX_STEPS = (
    1_000_000  # the most steps one walk may take; more is refused before it starts
)


class _TooManySteps(LimitError):
    """A walk refused for its length: ``make_safe`` must not turn it into a jump."""


class BeyondBound(LimitError):
    """A level read back beyond its limit: a walk refuses it, never another level instead."""


def _put_back(state, name, held):
    """``state[name]`` as it was (None: absent), after a command was refused."""
    if held is None:
        state.pop(name, None)
    else:
        state[name] = held


def usable_level(value, largest=None, *, who="", unit="", name="", bound=""):
    """A level read back from an instrument, as a float, or ``LimitError`` when it cannot
    start a walk: not a number (a bool or a text is not one), not finite, an overload's
    ``9.9e37``, or, given the ``largest`` the bound allows, more than 1 % beyond it (noise
    on a channel parked at the bound is tolerated). ``who``, ``unit``, ``name`` and
    ``bound`` only word the error. The one rule for the SDK's walks and the core's."""
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
        or abs(value) >= _SENTINEL  # what an overload reads, not a level
    ):
        raise LimitError(
            f"{who}read back {value!r}, not a finite number "
            f"in {unit}; check the instrument (an overload?) before setting the "
            f"{name}"
        )
    if largest is not None and abs(value) > largest * 1.01:
        raise BeyondBound(
            f"{who}read back {value} {unit}, beyond the limit "
            f"of {largest} {unit} ({bound}); check the instrument (an "
            f"overload?) before setting the {name}"
        )
    return float(value)


def pace(limits):
    """``(largest step, delay between steps)`` of a walk under ``limits``.

    ``max_rate`` (per minute) walks in steps of a sixtieth of it, one every second;
    otherwise ``max_step`` and ``step_delay`` shape it, ``None`` and 0 when absent. One
    rule for the SDK's walks and core's."""
    if limits.get("max_rate") is not None:
        return limits["max_rate"] / 60, 1.0
    return limits.get("max_step") or None, float(limits.get("step_delay") or 0.0)


def paced_by(limits):
    """The name of the limit that gives the walk its largest step (see ``pace``)."""
    return "max_rate" if limits.get("max_rate") is not None else "max_step"


class Stepper:
    """The steps of one walk from ``start`` to ``target``, none longer than ``largest``
    (``None``: one step), the last landing on ``target`` exactly. A walk longer than
    ``MAX_STEPS`` steps is refused (``LimitError``), never shortened into a jump. The one
    stepping for ``Kind``'s blocking walk and the core's, which sends one step a round.
    ``who``, ``unit`` and ``limit`` (the limit ``largest`` comes from, see ``paced_by``) only word
    the error."""

    def __init__(
        self, start, target, largest=None, *, who="", unit="", limit="max_step"
    ):
        self.start = start
        self.target = target
        self.delta = target - start
        self.done = 0
        self.steps = 1
        if largest is not None:
            ratio = abs(self.delta) / largest - 1e-9
            if not ratio <= MAX_STEPS:
                said = (
                    f"{largest * 60:g} {unit}/min"
                    if limit == "max_rate"
                    else f"{largest} {unit}"
                )
                count = math.ceil(ratio) if math.isfinite(ratio) else "too many"
                raise _TooManySteps(
                    f"{who}going from {start} to {target} {unit} with {limit} "
                    f"{said} takes {count} steps, more than the {MAX_STEPS} "
                    f"allowed; raise {limit}, or check the instrument's present level"
                )
            self.steps = max(1, math.ceil(ratio))

    @property
    def left(self) -> int:
        """Steps still to send."""
        return self.steps - self.done

    @property
    def next_level(self) -> float:
        """The level of the next step (nothing is counted until ``advance``)."""
        if self.done + 1 == self.steps:
            return self.target
        return self.start + self.delta * (self.done + 1) / self.steps

    def advance(self) -> None:
        """The next step was sent."""
        self.done += 1


class Kind:
    """The base of every kind. A new kind is a class on ``Kind``.

    ``methods``
        The calls an experiment may make, by name. Positional arguments only.
    ``limits``
        The names of the safety limits this kind understands.
    ``limit_units``
        One unit (text) for each name in ``limits``, so that a window can draw a form.
    ``default_limits``
        ``{name: number}``: the value of a limit (one of ``limits``, a finite number above 0)
        that a run leaves unset. The SDK fills these in at the start of a run, so ``link.limits``
        holds them; the manifest carries them.
    ``readings``
        What can be read: ``(name, unit, method)`` for each, the method one of ``methods``.
    ``setting``
        What can be set by hand: ``(name, unit, method)``, or ``None`` when nothing can.
    ``whole_instrument``
        False: an experiment gets one channel, and the driver's methods take the
        channel as their first argument. True: the experiment gets the whole
        instrument and the driver's methods take no channel.
    ``by_methods``
        False: a driver plays this kind by building on its class. True: any driver
        that has the methods can be bound to it.
    ``label``
        The kind's name for people: text, or one text per language (``"en"`` required).
    ``field_labels``
        What people call a reading, a limit or a setting of the kind: ``{name: text}``,
        a text or one text per language (``"en"`` required) each. Names are the
        kind's readings, limits and setting name; the forms and the instruments show them.
    ``level``
        A method (one of ``methods``) that reads the setting's present value back. A
        kind with a ``setting`` must have one; it gets one generic *walk*: ``max_step``
        and ``step_delay`` (or ``max_rate``; see ``pace``) shape it, each step is a checkpoint. A
        read-back that is not a finite number, or is beyond ``bound``, refuses the
        walk; a walk of more than ``MAX_STEPS`` steps is refused too.
    ``bound``
        A limit name (one of ``limits``): the size of a value given to the setter may
        not exceed it. ``zero`` is exempt: a walk to it always runs.
    ``zero``
        The safe value of the setting (default 0.0).
    ``safe``
        A driver method (one of ``methods``) called to make the channel safe, after
        the walk to ``zero``. A ``make_safe`` of your own must move the output with the
        setter or ``walker``: what is shown after a run is the level they were last given.
    ``at_end``
        The values a run may give the channel, the first the default: ``"zero"``
        (walk to ``zero`` and call ``safe``) or ``"keep"`` (leave it). Never empty.

    ``call`` and ``make_safe`` receive a *link*, the SDK's line to one bound channel:

    ``link.send(method, *args)``  one call of the driver's own method
    ``link.limits``               the limits of this run, as a dict (``default_limits`` filled in); a missing key is no limit
    ``link.name``                 the experiment's argument name, for messages
    ``link.state``                a dict the kind may use; empty at the start of each run. The key
                                  named like the setting is the SDK's: the level, or
                                  ``(low, high)`` after a set that raised. It is empty at
                                  the start of a run and, but for that level, of each walk
                                  the app takes
    ``link.sleep(seconds)``       a wait between two instructions
    ``link.checkpoint()``         lets Stop and Pause act in the middle of a long call
    ``link.log(message)``         a line in the run log

    Example:

        >>> from nanoapp_sdk import driver, experiment, kinds, testing
        >>> class Thermometer(kinds.Kind):
        ...     methods = ("read_temperature",)
        >>> @driver(name="Toy thermometer", channels=("stage",))
        ... class Toy(Thermometer):
        ...     def connect(self, address):
        ...         pass
        ...     def read_temperature(self, channel):
        ...         return 4.2
        >>> @experiment(name="Cold", columns={"t": "K"})
        ... def cold(run, stage: Thermometer):
        ...     run.emit(t=stage.read_temperature())
        >>> testing.start(cold, roles={"stage": Toy()}).wait().points
        [{'t': 4.2}]
    """

    methods: tuple = ()
    extra: tuple = ()  # calls the kind makes itself: on a port, not asked of a driver
    limits: tuple = ()
    limit_units: dict = {}
    default_limits: dict = {}
    optional_limits: tuple = ()  # limits a role may leave empty (empty means none)
    readings: tuple = ()
    setting: tuple | None = None
    whole_instrument: bool = False
    by_methods: bool = False
    label: str | dict | None = None
    field_labels: dict = {}
    level: str | None = None
    bound: str | None = None
    zero: float = 0.0
    safe: str | None = None
    at_end: tuple = ("zero",)

    @classmethod
    def call(cls, link, method, *args):
        """Carry out one call of an experiment.

        The setting's setter goes through the walk when the kind has one; any other
        method goes straight to the driver.
        """
        cls._refuse_unwalkable()
        if cls._walks() and method == cls.setting[2]:
            if len(args) != 1:
                raise TypeError(
                    f"{link.name}.{method}() takes one value, the {cls.setting[0]}; "
                    f"got {len(args)}"
                )
            return cls._walk(link, args[0])
        cls._first_touch(link)
        value = link.send(method, *args)
        if cls._walks() and method == cls.level and value == cls.zero:
            name = cls.setting[0]
            # a reading of 0 may be a shorted device: only the driver knows it is the level
            if link.state.get(name) is not None and cls._remembered(link) == cls.zero:
                link.state[name] = float(cls.zero)
        return value

    @staticmethod
    def _remembered(link):
        """The level the driver remembers across runs, or None: most remember none."""
        return link.send("_last_level") if link.has("_last_level") else None

    @classmethod
    def make_safe(cls, link):
        """Bring the channel to its safe state: walk to ``zero``, then call ``safe``.

        A kind whose ``at_end`` lacks ``"zero"`` is not walked to ``zero``: its zero may
        be one its setter refuses. ``safe`` is never skipped.

        A failed walk is tried again, from a new reading, one ``step_delay`` later, as
        long as it gets nearer ``zero``; two tries in a row that do not end it. ``zero``
        is sent once, directly, only when the instrument cannot be read and there is no
        level to walk from, or the walk is given up: an output left on with nobody there
        is worse than one edge. Ctrl+C sends that one zero and goes on up.
        A walk refused for needing more than ``MAX_STEPS`` steps is never sent as one
        jump. The first error is raised, after everything has been tried.
        """
        cls._refuse_unwalkable()
        first = None
        if cls._walks() and "zero" in cls.at_end:  # a keep-only kind may refuse zero
            try:
                cls._to_zero(link)
            except BaseException as error:
                first = error
                if not isinstance(error, Exception):
                    cls._zero_at_once(link)
        if cls.safe:
            try:
                link.send(cls.safe)
            except Exception as error:
                first = first or error
        if first is not None:
            raise first

    @classmethod
    def _to_zero(cls, link, jump=True):
        """The walk of ``make_safe`` and its retries; raises the first failure. ``jump``:
        a walk that gets nowhere ends in one direct ``zero``."""
        zero, delay = float(cls.zero), pace(link.limits)[1]
        failed, idle, best, returned = None, 0, None, []
        try:
            cls._first_touch(link)
        except Exception as error:  # nearer zero is safer with or without it
            failed = error
        cls._ask_level(link)
        while True:
            start = None
            try:
                start, blind = cls._start(link, zero, bounded=False)
                away = abs(start - zero)
                # the last try got somewhere: a command returned and no start was nearer
                # (than the one before is not enough: a noisy reading would never end)
                if best is not None:
                    idle = 0 if returned and away < best else idle + 1
                if idle < 2:
                    best, returned = away if best is None else min(best, away), []
                    cls._drive(link, start, zero, blind, returned)
                at_once = jump and blind and idle >= 2
                break
            except _TooManySteps as error:
                raise failed or error  # as one command it would be the jump refused
            except Exception as error:
                failed = failed or error
                if start is None:  # not read, and no level to go by
                    name, last = cls.setting[0], None
                    if link.state.get(name) is None:
                        last = cls._remembered(link)  # asked in a run before this one
                    if last is None or last == cls.zero:
                        at_once = True
                        break
                    link.state[name] = last
            if delay > 0:
                link.sleep(delay)
        if at_once:
            cls._zero_at_once(link)
        if failed:
            raise failed

    @classmethod
    def _ask_level(cls, link, tries=1):
        """Hold the level the instrument says it is programmed to; with none, keep ours.
        ``tries``: how often a question that raises is put."""
        for _ in range(tries):
            try:
                if not link.has("_programmed_level"):
                    return
                level = link.send("_programmed_level")
            except Exception:
                continue
            with contextlib.suppress(Exception):  # None: no live voltage output
                link.state[cls.setting[0]] = usable_level(level)
            return

    @classmethod
    def _zero_at_once(cls, link):
        with contextlib.suppress(Exception):
            link.send(cls.setting[2], float(cls.zero))

    @classmethod
    def _first_touch(cls, link):
        """Hook: the first call of a run that reaches a channel, before anything is sent."""

    @classmethod
    def _refuse_unwalkable(cls):
        """``DeclarationError`` for a setting with no ``level``: it could not walk."""
        if cls.setting and not cls.level:
            raise DeclarationError(
                f"{cls._where()}kind {cls.__name__} declares a setting but no "
                "level: add level = '<the method that reads it back>'"
            )

    @classmethod
    def _where(cls) -> str:
        """``file.py:line: `` of the kind's ``class`` statement; none for data."""
        if issubclass(cls, _FromData):
            return ""
        from nanoapp_sdk.declare.driver import (
            _where,
        )  # driver imports this module: late, one helper

        return _where(cls) + " "

    @classmethod
    def _walks(cls) -> bool:
        """True when the kind has a setting and a ``level`` to start a walk from."""
        return bool(cls.setting and cls.level)

    @classmethod
    def _read_back(cls, link, bounded=True) -> float:
        """The setting's present value, from ``level``; ``LimitError`` if unusable.

        The walk to safety (``bounded=False``) does not compare it with the bound: it
        goes down from wherever the channel is. An ordinary walk tolerates 1 % over
        the bound, for the noise of a channel parked at it. The walk to safety asks a
        reading that failed once more: one lost reply is no reason to jump to zero.
        """
        if not bounded:
            with contextlib.suppress(Exception):
                return cls._read_once(link, bounded)
        return cls._read_once(link, bounded)

    @classmethod
    def _read_once(cls, link, bounded) -> float:
        name, unit, _ = cls.setting
        value = link.send(cls.level)
        largest = link.limits.get(cls.bound) if cls.bound and bounded else None
        return usable_level(
            value,
            largest,
            who=f"{link.name}: {cls.level}() ",
            unit=unit,
            name=name,
            bound=cls.bound,
        )

    @classmethod
    def _walk(cls, link, value, bounded=True):
        """Go to ``value`` under the limits, in steps if ``max_step`` asks for them."""
        name, unit, setter = cls.setting
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
        ):
            raise TypeError(
                f"{link.name}: a {name} must be a finite number, in {unit}; got {value!r}"
            )
        value = float(value)
        largest = link.limits.get(cls.bound) if cls.bound and bounded else None
        held, zero = link.state.get(name), float(cls.zero)
        # a level left beyond a limit lowered since may always be walked down to zero
        down = isinstance(held, float) and min(held, zero) <= value <= max(held, zero)
        if largest is not None and abs(value) > largest and not down:
            raise LimitError(
                f"{link.name}: {value} {unit} is beyond the limit of {largest} {unit} "
                f"({cls.bound})"
            )
        cls._first_touch(link)
        start, blind = cls._start(link, value, bounded)
        cls._drive(link, start, value, blind)

    @classmethod
    def _drive(cls, link, start, value, blind, returned=None):
        """Walk from ``start`` to ``value``; ``blind`` as ``_start`` says. ``returned``
        gets each level whose command returned."""
        name, _unit, setter = cls.setting

        def send(level):
            link.send(setter, level)
            link.state[name] = level
            if returned is not None:
                returned.append(level)

        cls._steps(link, start, value, send, blind)

    @classmethod
    def _start(cls, link, target, bounded):
        """``(start, blind)``: where a walk to ``target`` starts.

        A level set before is the start. Never set, or in doubt after a set that raised:
        the instrument is read. ``blind``: in doubt and not read, so the start is the
        possible level nearest ``target`` and is sent first. Raises when there is no
        start.
        """
        held = link.state.get(cls.setting[0])
        if held is not None and not isinstance(held, tuple):
            return held, False
        try:
            return cls._read_back(link, bounded), False
        except BeyondBound:
            raise
        except Exception:
            near = cls._near(link, target)
            if near is None:
                raise
            return near, True

    @classmethod
    def _near(cls, link, target):
        """The possible level nearest ``target``, safe to send without a reading; None:
        never set, or in doubt over more than a step."""
        held = link.state.get(cls.setting[0])
        if not isinstance(held, tuple):
            return held
        step = pace(link.limits)[0]
        if step is None:
            return target
        low, high = held
        if high - low > step * (1 + 1e-9):
            return None
        return min(max(target, low), high)

    @classmethod
    def walker(cls, link):
        """``walk(start, target, send)``: a walk a driver asks for in the middle of one call.

        It goes from ``start`` to ``target`` as the setting's own walk does, under the
        link's ``max_step`` and ``step_delay`` (or ``max_rate``), a checkpoint at each step,
        and calls ``send(level)`` once per step. The kind hands it to the driver
        before a call that moves the setting itself, so that move keeps the channel's steps.
        """

        def walk(start, target, send):
            link._mine()  # not even the start is noted for a call that was given up

            def noting(level):
                with link.setting(level):
                    send(level)

            cls._steps(link, start, target, noting)

        return walk

    @classmethod
    def _steps(cls, link, start, value, send, blind=False):
        """``send`` each level of the walk from ``start`` to ``value`` under the link's
        limits; a ``blind`` start is sent itself before them."""
        largest, delay = pace(link.limits)
        steps = Stepper(
            start,
            value,
            largest,
            who=f"{link.name}: ",
            unit=cls.setting[1],
            limit=paced_by(link.limits),
        )
        name = cls.setting[0]
        held = link.state.get(name)
        if not blind:  # read or set: held from the first command, should one raise
            link.state[name] = float(start)
        first = blind and start != value
        try:
            if first:
                send(start)
            while steps.left:
                if first or steps.done:
                    link.checkpoint()
                    if delay > 0:
                        link.sleep(delay)
                send(steps.next_level)
                steps.advance()
        except LimitError:  # refused: before any command returned, nothing moved
            if not (steps.done or (first and link.state.get(name) == start)):
                _put_back(link.state, name, held)
            raise

    @classmethod
    def _check_shapes(cls, refuse):
        """The shapes of ``methods``, ``limits``, ``limit_units``, ``default_limits`` and ``readings``."""

        def names(field, value):
            if isinstance(value, str):
                refuse(
                    field,
                    "must be a tuple of texts, not one text; write a tuple with a "
                    f'trailing comma, for example {field} = ("{value}",); got {value!r}',
                )
            if not isinstance(value, (tuple, list)) or not all(
                isinstance(item, str) for item in value
            ):
                refuse(field, f"must be a tuple of texts; got {value!r}")
            if len(set(value)) != len(value):
                refuse(field, f"has a repeated name; got {tuple(value)!r}")

        names("methods", cls.methods)
        names("limits", cls.limits)
        units = cls.limit_units
        if not isinstance(units, dict) or not all(
            isinstance(k, str) and isinstance(v, str) for k, v in units.items()
        ):
            refuse("limit_units", f"must map limit names to unit texts; got {units!r}")
        for key in units:
            if key not in cls.limits:
                refuse(
                    "limit_units",
                    f"gives a unit to {key!r}, which is not one of the limits "
                    f"{list(cls.limits)}; remove it or add the limit",
                )
        defaults = cls.default_limits
        if not isinstance(defaults, dict) or not all(
            isinstance(k, str) for k in defaults
        ):
            refuse(
                "default_limits",
                f'must map limit names to numbers, example {{"max_voltage": 200.0}}; got {defaults!r}',
            )
        for key, value in defaults.items():
            if key not in cls.limits:
                refuse(
                    "default_limits",
                    f"gives a value for {key!r}, not one of the limits "
                    f"{list(cls.limits)}; remove it or add the limit",
                )
            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not math.isfinite(value)
                or value <= 0
            ):
                refuse(
                    "default_limits",
                    f"{key!r} must be a finite number above 0; got {value!r}",
                )
        readings = cls.readings
        if isinstance(readings, str):
            refuse(
                "readings",
                "must be a tuple of (name, unit, method), not one text; write a tuple "
                f'with a trailing comma, for example readings = (("{readings}", "V", '
                f'"read_{readings}"),); got {readings!r}',
            )
        if not isinstance(readings, (tuple, list)) or not all(
            isinstance(r, (tuple, list))
            and len(r) == 3
            and all(isinstance(t, str) for t in r)
            for r in readings
        ):
            refuse(
                "readings",
                'must be a tuple of (name, unit, method), for example (("voltage", "V", '
                f'"measure_voltage"),); got {readings!r}',
            )
        if len({r[0] for r in readings}) != len(readings):
            refuse(
                "readings", f"has a repeated name; got {tuple(map(tuple, readings))!r}"
            )
        for reading in readings:
            if reading[2] not in cls.methods:
                refuse(
                    "readings",
                    f"{reading[0]!r} is read with {reading[2]!r}, which is not one of "
                    f"the methods {list(cls.methods)}; write one of them",
                )

    @classmethod
    def _check_field_labels(cls, refuse) -> dict:
        """``field_labels`` checked like ``label``, names against the kind's own."""
        labels = cls.field_labels
        if not isinstance(labels, dict) or not all(isinstance(k, str) for k in labels):
            refuse(
                "field_labels",
                'must map names to texts, example {"voltage": "Drain voltage"}; '
                f"got {labels!r}",
            )
        known = [r[0] for r in cls.readings] + list(cls.limits)
        if cls.setting is not None:
            known.append(cls.setting[0])
        found = {}
        for key, text in labels.items():
            if key not in known:
                refuse(
                    "field_labels",
                    f"names {key!r}, which is not a reading, a limit or the setting "
                    f"of the kind {sorted(set(known))}; write one of them",
                )
            found[key] = check_text(
                text, f"kind {cls.__name__}: field_labels[{key!r}]", '"Voltage"'
            )
        return found

    @classmethod
    def describe(cls) -> dict:
        """The kind as plain data, or ``DeclarationError`` naming the kind and the field.

        The error starts with ``file.py:LINE:`` of the kind's ``class`` statement.

        Keys, in this order: ``name``, ``label``, ``field_labels``, ``methods``, ``limits``,
        ``limit_units``, ``default_limits``, ``readings``, ``setting``, ``level``, ``bound``, ``zero``,
        ``safe``, ``at_end``, ``whole_instrument``, ``by_methods``. Empty ones are
        left out, except ``name``, ``methods``, ``zero`` and ``at_end``. ``from_data``
        builds the kind back.

        Example:

            >>> from nanoapp_sdk import kinds
            >>> data = kinds.SourceMeter.describe()
            >>> data["setting"], data["level"], data["bound"], data["at_end"]
            (['voltage', 'V', 'set_voltage'], 'measure_voltage', 'max_voltage', ['zero', 'keep'])
            >>> kinds.from_data(data).describe() == data
            True
        """
        return cls.spec().to_data()

    @classmethod
    def spec(cls) -> KindSpec:
        """The kind as a ``KindSpec``, or ``DeclarationError`` as ``describe`` says."""
        try:
            return cls._spec()
        except DeclarationError as error:
            raise DeclarationError(f"{cls._where()}{error}") from None

    @classmethod
    def _spec(cls) -> KindSpec:
        name = cls.__name__

        def refuse(field, problem):
            raise DeclarationError(f"kind {name}: {field} {problem}")

        label = cls.label
        if label is not None:
            label = check_text(label, f"kind {name}: label", f'"{name}"')
        cls._check_shapes(refuse)
        field_labels = cls._check_field_labels(refuse)
        for field in ("level", "safe"):
            method = getattr(cls, field)
            if method is not None and method not in cls.methods:
                refuse(
                    field,
                    f"{method!r} is not one of the methods {list(cls.methods)}; "
                    f"write one of them",
                )
        if cls.bound is not None and cls.bound not in cls.limits:
            refuse(
                "bound",
                f"{cls.bound!r} is not one of the limits {list(cls.limits)}; "
                "write one of them",
            )
        if cls.setting is not None:
            if len(cls.setting) != 3 or not all(
                isinstance(t, str) for t in cls.setting
            ):
                refuse(
                    "setting",
                    'must be (name, unit, method), for example ("voltage", "V", '
                    f'"set_voltage"); got {cls.setting!r}',
                )
            if cls.setting[2] not in cls.methods:
                refuse(
                    "setting",
                    f"method {cls.setting[2]!r} is not one of the methods "
                    f"{list(cls.methods)}; write one of them",
                )
            if cls.level is None:
                raise DeclarationError(
                    f"kind {name} declares a setting but no level: add "
                    "level = '<method that reads it back>'"
                )
        else:
            for what, shaped in (
                (f"bound {cls.bound!r}", cls.bound is not None),
                ("limit 'max_step' (it shapes a walk)", "max_step" in cls.limits),
            ):
                if shaped:
                    raise DeclarationError(
                        f"kind {name}: {what} needs a setting, and the kind declares "
                        "no setting: add setting = (name, unit, method)"
                    )
        zero = cls.zero
        if (
            isinstance(zero, bool)
            or not isinstance(zero, (int, float))
            or not math.isfinite(zero)
        ):
            refuse("zero", f"must be a finite number; got {zero!r}")
        ends = cls.at_end
        if not isinstance(ends, (tuple, list)) or not ends:
            refuse("at_end", 'must list the values, for example ("zero", "keep")')
        if any(end not in ("zero", "keep") for end in ends):
            refuse("at_end", f'may only list "zero" and "keep"; got {tuple(ends)!r}')
        if len(set(ends)) != len(ends):
            refuse("at_end", f"has a repeated value; got {tuple(ends)!r}")

        for field in ("whole_instrument", "by_methods"):
            if not isinstance(getattr(cls, field), bool):
                refuse(field, f"must be True or False; got {getattr(cls, field)!r}")

        return KindSpec(
            name=name,
            label=label,
            field_labels=field_labels,
            methods=tuple(cls.methods),
            limits=tuple(cls.limits),
            limit_units=dict(cls.limit_units),
            default_limits={k: float(v) for k, v in cls.default_limits.items()},
            optional_limits=tuple(cls.optional_limits),
            readings=tuple(tuple(r) for r in cls.readings),
            setting=None if cls.setting is None else tuple(cls.setting),
            level=cls.level,
            bound=cls.bound,
            zero=float(zero),
            safe=cls.safe,
            at_end=tuple(ends),
            whole_instrument=cls.whole_instrument,
            by_methods=cls.by_methods,
        )


class SourceMeter(Kind):
    """One channel that sets a voltage and reads voltage and current.

    The experiment calls ``set_voltage(volts)``, ``measure_voltage()`` and
    ``measure_current()``. The driver writes these, and ``set_current_limit(amps)``, with
    ``channel`` first.

    Limits: ``max_voltage`` (largest voltage, either sign; beyond it ``LimitError`` and
    nothing is sent), ``max_step`` (largest single change; a larger one is walked in
    steps, the last of which lands exactly on the target) and ``step_delay`` (wait
    between two steps of a walk; none before the first or after the last). The walk
    starts from the last voltage set on this channel in this run. Before the first one,
    and after a set that raised, the driver is asked with ``measure_voltage``; if it
    cannot answer after a set that raised, the walk first sends the possible voltage
    nearest the target, or is refused when the possible ones are more than a step apart.
    Each step is a checkpoint.

    ``current_limit`` (largest current the instrument lets through, either sign; the instruments set
    it per channel, 1 uA when it does not) is not a refusal: the kind sends
    ``set_current_limit(amps)`` once per run per channel, on the first call that touches the
    channel and before any voltage. The driver checks it against its own instrument's range.

    ``max_edge`` (optional): ``jump(volts)`` is one command within it, else ``LimitError``, never a
    walk. ``check_level(volts)`` refuses a level the channel cannot give (the driver's own, else 200 V).

    Safe state: the channel walks back to 0 V, under the same limits.

    Example:

        >>> from nanoapp_sdk import experiment, kinds, testing
        >>> @experiment(name="Up", columns={"v": "V"})
        ... def up(run, out: kinds.SourceMeter):
        ...     out.set_voltage(2.0)
        >>> meter = testing.SimSourceMeter(noise=0)
        >>> result = testing.start(up, roles={"out": (meter, "a")}, limits={"max_step": 1.0}).wait()
        >>> meter.history
        [('a', 1.0), ('a', 2.0), ('a', 1.0), ('a', 0.0)]
    """

    methods = ("set_voltage", "measure_voltage", "measure_current", "set_current_limit")
    extra = ("jump", "check_level")
    limits = ("max_voltage", "max_step", "step_delay", "current_limit", "max_edge")
    limit_units = {
        "max_voltage": "V",
        "max_step": "V",
        "step_delay": "s",
        "current_limit": "A",
        "max_edge": "V",
    }
    default_limits = {"current_limit": 1e-6, "max_voltage": 200.0}
    optional_limits = ("max_edge",)
    field_labels = {
        "current_limit": {
            "en": "Current limit (compliance)",
            "it": "Limite di corrente (compliance)",
        },
        "max_edge": {"en": "Largest direct edge", "it": "Salto diretto massimo"},
    }
    readings = (
        ("voltage", "V", "measure_voltage"),
        ("current", "A", "measure_current"),
    )
    setting = ("voltage", "V", "set_voltage")
    level = "measure_voltage"
    bound = "max_voltage"
    label = {"en": "Source meter", "it": "Source meter"}
    at_end = ("zero", "keep")

    @classmethod
    def call(cls, link, method, *args):
        if method == "jump":
            return cls._jump(link, *args)
        if method == "check_level":
            return cls._check_level(link, *args)
        return super().call(link, method, *args)

    @classmethod
    def _level(cls, link, args):
        number = len(args) == 1 and isinstance(args[0], (int, float))
        if not number or isinstance(args[0], bool) or not math.isfinite(args[0]):
            raise TypeError(
                f"{link.name}: takes one finite voltage, in V; got {args!r}"
            )
        return float(args[0])

    @classmethod
    def _jump(cls, link, *args):
        """One ``set_voltage`` when the change is within ``max_edge``; never a walk."""
        volts = cls._level(link, args)
        edge, largest = link.limits.get("max_edge"), link.limits.get("max_voltage")
        if edge is None:
            raise LimitError(f"the {link.name} has no direct edges")
        if largest is not None and abs(volts) > largest:
            raise LimitError(f"{link.name}: {volts} V beyond limit {largest} V")
        cls._first_touch(link)
        level = link.state.get("voltage")
        if level is None or isinstance(level, tuple):  # never set, or in doubt
            level = cls._read_back(link)
        change = abs(volts - level)
        if change > edge * (1 + 1e-9):
            raise LimitError(f"a {change:g} V jump; the {link.name} allows {edge:g} V")
        link.state["voltage"] = level  # where it was, should this raise
        link.send("set_voltage", volts)

    @classmethod
    def _check_level(cls, link, *args):
        """Refuse a level the channel cannot give; the default sends nothing."""
        volts = cls._level(link, args)
        if link.has("check_level"):
            cls._first_touch(link)  # the driver judges with the channel's current limit
            return link.send("check_level", volts)
        largest = min(link.limits.get("max_voltage", 200.0), 200.0)
        if abs(volts) > largest:
            raise LimitError(f"{link.name}: {volts:g} V beyond {largest:g} V")

    @classmethod
    def _first_touch(cls, link):
        """Send ``set_current_limit`` once per run, before the first level or reading."""
        amps = link.limits.get("current_limit")
        if amps is not None and not link.state.get("current_limit_sent"):
            link.send("set_current_limit", amps)
            link.state["current_limit_sent"] = True


class TemperatureController(Kind):
    """One controller sets a temperature and reads it back.

    The experiment calls ``set_temperature(kelvin)`` and ``read_temperature()``, the
    sample's temperature; ``read_setpoint()`` is the temperature asked for. The driver
    writes the three with the ``channel`` first. ``read_setpoint`` asks the controller for
    the set point in force; with its control loop off there is none, and it answers the
    measured temperature.

    Limits: ``max_temperature`` (largest set point, in K; beyond it ``LimitError`` and
    nothing is sent) and ``max_rate`` (K/min; the set point is walked in steps of a
    sixtieth of it, one every second, the last landing on the target exactly). Each step
    is a checkpoint. A walk starts from the last set point in the run; before the first
    one, and after a set that raised, the driver is asked ``read_setpoint``: the
    sample's temperature may be far from it.

    Ending a run keeps the controller where it is: there is no safe state to walk to.

    Example:

        >>> from nanoapp_sdk import experiment, kinds, testing
        >>> @experiment(name="Cool", columns={"t": "K"})
        ... def cool(run, controller: kinds.TemperatureController):
        ...     controller.set_temperature(280.0)
        >>> cryostat = testing.SimCryostat(noise=0)
        >>> result = testing.start(cool, roles={"controller": (cryostat, "sample")}).wait()
        >>> cryostat.history
        [('sample', 280.0)]
    """

    methods = ("set_temperature", "read_temperature", "read_setpoint")
    limits = ("max_temperature", "max_rate")
    limit_units = {"max_temperature": "K", "max_rate": "K/min"}
    readings = (("temperature", "K", "read_temperature"),)
    setting = ("temperature", "K", "set_temperature")
    level = "read_setpoint"
    bound = "max_temperature"
    label = {"en": "Temperature controller", "it": "Controllore di temperatura"}
    at_end = ("keep",)


class Raw(Kind):
    """A whole instrument spoken to in its own command language.

    The experiment calls ``write(command)`` and ``query(command)``. Any driver that has
    these two methods can be bound. Nothing is checked: raw commands go around the
    limits. Each one is written to the run log as ``raw write: <command>`` or
    ``raw query: <command>``. There is no safe state.

    Example:

        >>> from nanoapp_sdk import experiment, kinds, testing
        >>> @experiment(name="Who", columns={"idn": ""})
        ... def who(run, inst: kinds.Raw):
        ...     run.emit(idn=inst.query("*IDN?"))
        >>> result = testing.start(who).wait()
        >>> result.points[0]["idn"].split(",")[:2]
        ['NanoApp', 'SimSourceMeter']
        >>> result.log
        ['raw query: *IDN?']
    """

    methods = ("write", "query")
    whole_instrument = True
    by_methods = True
    label = {"en": "Raw", "it": "Grezzo"}
    at_end = ("keep",)

    @classmethod
    def call(cls, link, method, *args):
        link.log(f"raw {method}: {args[0] if args else ''}")
        return link.send(method, *args)


def by_name(name: str) -> type[Kind]:
    """The kind class called ``name``: ``Kind`` itself is not one.

    Raises ``LookupError``, listing the known names, when no kind has that name, and
    when two kinds have it (driver classes are not kinds).

    Example:

        >>> from nanoapp_sdk import kinds
        >>> kinds.by_name("SourceMeter") is kinds.SourceMeter
        True
        >>> try:
        ...     kinds.by_name("Thermostat")
        ... except LookupError as error:
        ...     print("known:", "Raw" in str(error))
        known: True
    """
    found, todo = {}, [Kind]
    while todo:
        for sub in todo.pop(0).__subclasses__():
            if hasattr(sub, "__nanoapp__"):  # a driver class, not a kind
                continue
            if sub is not _FromData and _FromData not in sub.__bases__:
                found.setdefault(sub.__name__, []).append(
                    sub
                )  # else built by from_data
            todo.append(sub)
    if name not in found:
        raise LookupError(
            f"no kind named {name!r}; the kinds are: {', '.join(sorted(found))}"
        )
    same = found[name]
    if len(same) > 1:
        where = " and ".join(f"{k.__module__}.{k.__qualname__}" for k in same)
        raise LookupError(f"two kinds are called {name!r}: {where}; rename one of them")
    return same[0]


_KEYS = frozenset(
    "name label field_labels methods limits limit_units default_limits optional_limits readings setting level bound zero safe "
    "at_end whole_instrument by_methods".split()
)


class _FromData(Kind):
    """The private base of every kind built by ``from_data``; ``by_name`` skips them."""


def from_data(data: dict) -> type[Kind]:
    """Build a kind class from ``Kind.describe()`` output, or raise ``ValueError``.

    The class is named ``data["name"]`` and is not found by ``by_name``, so it never
    shadows a kind that is written as a class. The message names the field at fault.

    Example:

        >>> from nanoapp_sdk import kinds
        >>> built = kinds.from_data(kinds.Raw.describe())
        >>> built.__name__, built is kinds.Raw, built.methods
        ('Raw', False, ('write', 'query'))
        >>> kinds.from_data({"name": "Odd", "methods": "read"})
        Traceback (most recent call last):
          ...
        ValueError: kind data: methods must be a list of method names; got 'read'
    """

    def bad(field, problem, value):
        raise ValueError(f"kind data: {field} {problem}; got {value!r}")

    if not isinstance(data, dict):
        bad("name", "needs a dict with a name", data)
    unknown = sorted(set(data) - _KEYS, key=str)
    if unknown:
        raise ValueError(
            f"kind data: unknown keys {', '.join(map(repr, unknown))}; the keys are: "
            f"{', '.join(sorted(_KEYS))}"
        )
    name = data.get("name")
    if not isinstance(name, str) or not name.isidentifier():
        bad("name", "must be a class name, text", name)

    def names(field, default=()):
        value = data.get(field, default)
        if not isinstance(value, (list, tuple)) or not all(
            isinstance(item, str) for item in value
        ):
            bad(
                field,
                "must be a list of method names"
                if field == "methods"
                else "must be a list of names",
                value,
            )
        return tuple(value)

    space = {
        "methods": names("methods"),
        "limits": names("limits"),
        "optional_limits": names("optional_limits"),
    }
    units = data.get("limit_units", {})
    if (
        not isinstance(units, dict)
        or not all(isinstance(k, str) and isinstance(v, str) for k, v in units.items())
        or not set(units) <= set(space["limits"])
    ):
        bad("limit_units", "must map limit names to unit texts", units)
    space["limit_units"] = dict(units)
    defaults = data.get("default_limits", {})
    if not isinstance(defaults, dict) or not all(isinstance(k, str) for k in defaults):
        bad("default_limits", "must map limit names to numbers", defaults)
    space["default_limits"] = dict(defaults)
    readings = data.get("readings", [])
    if not isinstance(readings, (list, tuple)) or not all(
        isinstance(r, (list, tuple))
        and len(r) == 3
        and all(isinstance(t, str) for t in r)
        for r in readings
    ):
        bad("readings", "must be a list of [name, unit, method]", readings)
    space["readings"] = tuple(tuple(r) for r in readings)
    setting = data.get("setting")
    if setting is not None:
        if not isinstance(setting, (list, tuple)) or len(setting) != 3:
            bad("setting", "must be [name, unit, method]", setting)
        space["setting"] = tuple(setting)
    for field in ("level", "bound", "safe"):
        value = data.get(field)
        if value is not None and not isinstance(value, str):
            bad(field, "must be a name", value)
        space[field] = value
    zero = data.get("zero", 0.0)
    if (
        isinstance(zero, bool)
        or not isinstance(zero, (int, float))
        or not math.isfinite(zero)
    ):
        bad("zero", "must be a finite number", zero)
    space["zero"] = float(zero)
    ends = data.get("at_end", ["zero"])
    if (
        not isinstance(ends, (list, tuple))
        or not ends
        or any(end not in ("zero", "keep") for end in ends)
    ):
        bad("at_end", 'must list the values, "zero" or "keep"', ends)
    space["at_end"] = tuple(ends)
    if "label" in data:
        space["label"] = data["label"]
    if "field_labels" in data:
        space["field_labels"] = data["field_labels"]
    for field in ("whole_instrument", "by_methods"):
        value = data.get(field, False)
        if not isinstance(value, bool):
            bad(field, "must be true or false", value)
        space[field] = value
    space["__doc__"] = f"The kind {name}, built from data."
    built = type(name, (_FromData,), space)
    try:
        built.describe()
    except DeclarationError as error:
        raise ValueError(str(error)) from None
    return built
