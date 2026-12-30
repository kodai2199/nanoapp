"""Whatever confirm, queue, rename, remove and add do to the names, a waiting run that may start
drives the address that was confirmed. Every sequence of them, over three names."""

from __future__ import annotations

from nanoapp_core import wiring
from nanoapp_core.instrument_files import Instrument, renamed

NAMES = ("rack", "smu1", "smu2")
DEPTH = 6  # confirm, rename, queue, remove, rename or add: the longest known way round


def _name_of(channel: str, instruments: dict) -> str | None:
    """As `LiveInstruments.channel_key` reads a channel: by name, else by alias."""
    written = channel.partition(":")[0]
    for name, item in instruments.items():
        if written in (name, *item.aliases):
            return name
    return None


def _taken(text: str, instruments: dict, besides: str | None = None) -> bool:
    return any(
        text in (name, *item.aliases)
        for name, item in instruments.items()
        if name != besides
    )


def _steps(state):
    instruments, saved, queued = state
    for name, item in instruments.items():
        rest = {n: i for n, i in instruments.items() if n != name}
        yield "remove", (rest, saved, queued)
        for text in NAMES:
            if text != name and not _taken(text, instruments, besides=name):
                yield "rename", ({**rest, text: renamed(item, text)}, saved, queued)
    used = {i.address for i in instruments.values()}
    for name in NAMES:
        if not _taken(name, instruments):
            address = next(a for a in ("A", "B", "C", "D") if a not in used)
            item = Instrument(name, "meter", address, {}, {})
            yield "add", ({**instruments, name: item}, saved, queued)
    for gate in instruments:  # Confirm: gate and drain on one instrument or two
        for drain in instruments:
            channels = (f"{gate}:a", f"{drain}:b")
            record = {n: ("meter", instruments[n].address) for n in (gate, drain)}
            yield "confirm", (instruments, (channels, record), queued)
    if saved:
        channels = tuple(
            f"{_name_of(c, instruments)}:{c.partition(':')[2]}" for c in saved[0]
        )
        if not wiring.replaced(channels, saved[1], instruments) and all(
            _name_of(c, instruments) for c in saved[0]
        ):
            made_on = wiring.vouched(channels, saved[1], instruments)
            addresses = tuple(
                instruments[_name_of(c, instruments)].address for c in channels
            )
            yield "queue", (instruments, saved, (channels, made_on, addresses, True))


def _key(state):
    instruments, saved, queued = state
    return repr(
        (
            sorted((n, i.address, i.aliases) for n, i in instruments.items()),
            saved,
            queued,
        )
    )


def test_a_waiting_run_drives_only_the_address_confirmed():
    start = {
        n: Instrument(n, "meter", a, {}, {}) for n, a in zip(("rack", "smu2"), "AB")
    }
    level = [(start, None, None)]
    seen = {_key(level[0])}
    driven = honest = 0
    for _ in range(DEPTH):
        following = []
        for state in level:
            for op, (instruments, saved, queued) in _steps(state):
                if queued and op in ("remove", "add"):
                    queued = (*queued[:3], False)  # no longer only renames
                if queued:
                    channels, made_on, addresses, only_renamed = queued
                    stale = wiring.at_turn(channels, made_on, instruments)
                    there = [_name_of(c, instruments) for c in channels]
                    if not stale and all(there):
                        now = tuple(instruments[n].address for n in there)
                        assert now == addresses, (instruments, channels, made_on)
                        driven += 1
                    if only_renamed:  # an honest rename never holds the run
                        assert not stale and all(there), (instruments, queued, stale)
                        honest += 1
                new = (instruments, saved, queued)
                if (key := _key(new)) not in seen:
                    seen.add(key)
                    following.append(new)
        level = following
    assert driven and honest
