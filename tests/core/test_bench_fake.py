"""The fake bench views are views the real core could produce.

The rules below come from `nanoapp_core.live` (`Viewing._build`, `_role_view`, `Walks.why_not_set`,
`_choices`). Every state in `STATES` is held to all of them, so a picture or a screen test is never
drawn from an impossible view (a Connect hint while the driver prepares, a live reading on a lost
instrument, a "not safe" channel the header does not mention, ...).
"""

from __future__ import annotations

from dataclasses import replace

import pytest
from nanoapp_core.live.views import BenchView, ZeroView
from nanoapp_sdk.problem import Problem

from tools.fakes import bench as bench_fake

WORKING = ("connected", "connecting", "preparing")


def _instrument_of(channel: str) -> str:
    return channel.partition(":")[0]


def broken_rules(view: BenchView) -> list[str]:
    """Every rule `view` breaks, in words; none when the core could say it."""
    found: list[str] = []
    states = {i.name: i.state for i in view.instruments}
    bound = [r for r in view.roles if r.channel is not None]
    used = {_instrument_of(r.channel) for r in bound if r.channel}
    waiting = list(view.waiting)

    def says(code: str, **facts: str) -> bool:
        return Problem(code, facts) in waiting

    # instruments
    for item in view.instruments:
        if item.in_use != (item.name in used):
            found.append(
                f"{item.name}: in_use {item.in_use} but used is {sorted(used)}"
            )
    for name in used:
        if name not in states:
            found.append(f"a role is bound to {name}, which is not on the bench")
    for reason in waiting:
        if reason.code in ("not-connected", "connecting"):
            if reason.facts["instrument"] not in used:
                found.append(f"{reason}: names an instrument no role uses")
    for name in used & set(states):
        state = states[name]
        if state in ("connecting", "preparing"):
            want = Problem("connecting", {"instrument": name})
        elif state != "connected":
            want = Problem("not-connected", {"instrument": name})
        else:
            want = None
        for code in ("connecting", "not-connected"):
            has = says(code, instrument=name)
            if has != (want is not None and want.code == code):
                found.append(f"{name} is {state}: waiting about {code} is {has}")

    # the bench as a whole
    if says("no-instrument") != (not view.instruments):
        found.append(
            "no-instrument must be waited for exactly when there is no instrument"
        )
    if says("no-channel") != (not bound):
        found.append("no-channel must be waited for exactly when no role is bound")
    if view.ready != (bool(bound) and not waiting):
        found.append(f"ready is {view.ready} but waiting is {waiting}")
    if not view.instruments:
        want_next = "add-instrument"
    elif not bound:
        want_next = "choose-channels"
    elif any(states.get(n) not in WORKING for n in used):
        want_next = "connect"
    else:
        want_next = ""
    if view.next != want_next:
        found.append(f"next is {view.next!r}, the first unmet need is {want_next!r}")

    # a list role below its minimum keeps the bench from being ready
    for block in view.lists:
        below = block.count < block.min
        if says("short", role=block.role) != below:
            found.append(f"{block.role}: waiting for short should be {below}")
    # roles
    for item in view.roles:
        live = item.channel is not None and states.get(
            _instrument_of(item.channel)
        ) == ("connected")
        if item.missing is not None:
            if item.channel is not None:
                found.append(f"{item.name}: missing but bound to {item.channel}")
            if not says("missing", role=item.name, instrument=item.missing[1]):
                found.append(f"{item.name}: missing {item.missing} but not waited for")
        elif any(
            r.code == "missing" and r.facts.get("role") == item.name for r in waiting
        ):
            found.append(f"{item.name}: waited for as missing, but it is not")
        if not live and any(r.value is not None for r in item.readings):
            found.append(f"{item.name}: readings on a channel that is not connected")
        if item.channel is None and item.output is not None:
            found.append(f"{item.name}: an output on no channel")
        if item.channel is not None:
            asked = item.limits_state == "none" and not item.accepted
            if says("no-limits", role=item.name) != asked:
                found.append(f"{item.name}: waiting for no-limits should be {asked}")
            incomplete = item.limits_state == "incomplete" and not item.accepted
            if says("limits-incomplete", role=item.name) != incomplete:
                found.append(
                    f"{item.name}: waiting for limits-incomplete should be {incomplete}"
                )
        elif any(
            r.code in ("no-limits", "limits-incomplete")
            and r.facts.get("role") == item.name
            for r in waiting
        ):
            found.append(f"{item.name}: waits for limits though it is bound to nothing")
        found += _why_rules(view, item, states)
        for choice in item.choices:
            if choice.instrument not in states:
                found.append(
                    f"{item.name}: a choice on {choice.instrument}, not on the bench"
                )
            holder = next((r.name for r in bound if r.channel == choice.value), None)
            if holder == item.name:
                holder = None
            if choice.taken_by != holder:
                found.append(
                    f"{item.name}: {choice.value} is held by {holder}, the choice says {choice.taken_by}"
                )
        if item.channel is not None and item.channel not in [
            c.value for c in item.choices
        ]:
            found.append(
                f"{item.name}: its channel {item.channel} is not among its choices"
            )

    # zero and the channels not known to be at zero
    safe_roles = {e.role for e in view.zero.not_safe}
    said = {r.facts["role"] for r in waiting if r.code == "not-safe"}
    if said != safe_roles:
        found.append(
            f"not-safe waiting {sorted(said)} but zero lists {sorted(safe_roles)}"
        )
    running = view.zero.state == "running"
    if says("zeroing") != running:
        found.append(f"zeroing waiting is {says('zeroing')}, zero is {view.zero.state}")
    if not running and view.zero.state != ("failed" if view.zero.not_safe else "idle"):
        found.append(
            f"zero is {view.zero.state} with {len(view.zero.not_safe)} not safe"
        )
    for entry in view.zero.not_safe:
        if entry.role not in {r.name for r in bound}:
            found.append(f"not safe {entry.role}: not a bound role")
    return found


def _why_rules(view: BenchView, item, states: dict[str, str]) -> list[str]:
    """`can_set` as `Walks.why_not_set` gives it, and a reason exactly when it is False."""
    if item.setting is None:
        blocked = True
    elif item.channel is None:
        blocked = True  # not bound
    elif view.zero.state == "running":
        blocked = True  # busy
    elif states.get(_instrument_of(item.channel)) != "connected":
        blocked = True  # its instrument is not connected
    else:
        blocked = item.limits_state in ("none", "incomplete") and not item.accepted
    found = []
    if item.can_set == blocked:
        found.append(
            f"{item.name}: can_set is {item.can_set}, the core says {not blocked}"
        )
    if bool(item.cannot_set_why) != (not item.can_set):
        found.append(
            f"{item.name}: can_set {item.can_set} with the reason {item.cannot_set_why!r}"
        )
    return found


@pytest.mark.parametrize("state", list(bench_fake.STATES))
def test_every_fake_state_is_a_view_the_core_could_produce(state: str) -> None:
    view = bench_fake.STATES[state]()
    assert broken_rules(view) == []


def test_the_rules_do_catch_what_the_review_found() -> None:
    """The checker has teeth: each impossible view it was written for is refused."""
    preparing = bench_fake.preparing_view()
    cases = {
        "next connect while preparing": replace(preparing, next="connect"),
        "ready with something to wait for": replace(
            bench_fake.warning_view(), ready=True
        ),
        "a wait on an instrument nobody uses": replace(
            bench_fake.view(),
            waiting=(Problem("not-connected", {"instrument": "smu2"}),),
            ready=False,
        ),
        "live readings on a lost instrument": replace(
            bench_fake.not_safe_view(),
            roles=(
                bench_fake.role(
                    "gate", "smu1:a", can_set=False, cannot_set_why="not-connected"
                ),
                bench_fake.role(
                    "drain", "smu1:b", can_set=False, cannot_set_why="not-connected"
                ),
            ),
        ),
        "not safe with the idle zero": replace(
            bench_fake.not_safe_view(), zero=ZeroView("idle")
        ),
        "no wait for the missing instrument": replace(
            bench_fake.missing_view(), waiting=()
        ),
        "a channel the core would not allow to be set": replace(
            bench_fake.attention_view(),
            roles=(replace(bench_fake.attention_view().roles[0], can_set=True),)
            + bench_fake.attention_view().roles[1:],
        ),
    }
    for what, view in cases.items():
        assert broken_rules(view), what


def test_the_ready_bench_breaks_no_rule() -> None:
    assert broken_rules(bench_fake.view()) == []


def test_a_zero_that_fails_leaves_a_view_the_core_could_produce() -> None:
    """`StillLive` adds what zero could not do to a bench that was fine, and to a lost one."""
    for state in ("ready", "stuck"):
        live = bench_fake.StillLive(bench_fake.STATES[state]())
        live.zero_not_safe = bench_fake.stuck_notes()
        live.zeroing.zero()
        view = live.view()
        assert view.zero.state == "failed"
        assert {e.role for e in view.zero.not_safe} == {"gate", "drain"}
        assert broken_rules(view) == [], state
