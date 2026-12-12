"""The Run bridge's bench key holds every role fact the core's check reads, so a bench change
that can alter the check is never taken for a reading and skipped."""

from types import SimpleNamespace

from nanoapp_core import experiments
from nanoapp_sdk.tooling.manifest import RoleSpec
from tests.harness.entries import experiment_entry
from nanoapp.bridges.run.check import _CHECKED_ROLE_KEYS

# Each attribute the core's check may read from a role, and the keys of the bridge's role map
# (`bridges.bench.convert`) that carry it. A new attribute read by the check fails the test
# until it is added here and to `_CHECKED_ROLE_KEYS`.
CARRIED_BY = {
    "name": ("name",),
    "role": ("role",),
    "index": ("index",),
    "kept": ("kept",),
    "kind_methods": (
        "channel",
    ),  # the methods of the bound driver's kind: bound with the channel
    "keep_only": ("keepOnly",),
    "kind": ("kind",),
    "channel": ("channel",),
    "choices": ("choices",),
    "missing": ("missingCode", "missingInstrument"),
    "limits_state": ("limitsState",),
    "accepted": ("accepted",),
    "output": ("output", "away"),
    "zero": ("zero",),
    "walk": ("walking",),
}


class Watched:
    """A role that records every attribute the check reads from it."""

    def __init__(self, seen: set[str], **facts: object) -> None:
        self.__dict__["_seen"] = seen
        self.__dict__["_facts"] = facts

    def __getattr__(self, name: str) -> object:
        self._seen.add(name)
        return self._facts[name]


def role(seen: set[str], **changes: object) -> Watched:
    facts: dict[str, object] = {
        "name": "gate",
        "role": "gate",
        "index": None,
        "kept": None,
        "kind_methods": None,
        "keep_only": False,
        "kind": "SourceMeter",
        "channel": "smu1:a",
        "choices": (SimpleNamespace(value="smu1:a", instrument="smu1"),),
        "missing": None,
        "limits_state": "set",
        "accepted": False,
        "output": 0.0,
        "zero": 0.0,
        "walk": None,
    }
    facts.update(changes)
    return Watched(seen, **facts)


def read_by_the_check() -> set[str]:
    """The role attributes the core's check reads, over every way through it."""
    seen: set[str] = set()
    entry = experiment_entry(roles=[RoleSpec("gate", "SourceMeter", ())], plugin="plug")
    for changes in (
        {},
        {"missing": ("gone", "smu1")},
        {"limits_state": "incomplete"},
        {"limits_state": "none"},
        {"accepted": True, "output": 0.5},
        {"kind": "Other"},
        {"channel": None},
        {"channel": "smu9:a", "walk": object()},
    ):
        watched = role(seen, **changes)
        view = SimpleNamespace(
            lent=False,
            paused=False,
            zero=SimpleNamespace(not_safe=(), state="idle"),
            roles=(watched,),
            instruments=(SimpleNamespace(name="smu1", state="connected"),),
        )
        experiments.blockers(entry, view)
    return seen


def test_the_bench_key_holds_every_role_fact_the_core_check_reads() -> None:
    read = read_by_the_check()
    unknown = read - set(CARRIED_BY)
    assert not unknown, (
        f"the check reads role facts the bridge's key does not carry: {unknown}"
    )
    carried = {key for name in read for key in CARRIED_BY[name]}
    assert carried <= set(_CHECKED_ROLE_KEYS), carried - set(_CHECKED_ROLE_KEYS)
