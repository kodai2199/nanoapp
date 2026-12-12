"""The bench's next step is per experiment: a role only one experiment needs does not hold the others."""

from typing import Any

from tools.fakes import bench as bench_fake
from nanoapp.bridges.bench.convert import convert


def two_experiments(channel: str | None = None, **extra: Any) -> Any:
    """gate and drain (the transfer curve's) bound and limited; monitor (the output curve's) as asked."""
    return bench_fake.view(
        roles=(
            bench_fake.role("gate", "smu1:a", needed_by=("Transfer curve",)),
            bench_fake.role("drain", "smu1:b", needed_by=("Transfer curve",)),
            bench_fake.role("monitor", channel, needed_by=("Output curve",), **extra),
        )
    )


def test_a_role_only_one_experiment_needs_does_not_hold_the_next_step() -> None:
    shown = convert(two_experiments(limits_state="none"), {}, {})
    assert shown["todo"] == {"code": "experiments", "name": ""}
    assert [s["done"] for s in shown["steps"]] == [True, True, True]
    only = {r["name"]: r["onlyFor"] for r in shown["roles"]}
    assert only == {"gate": [], "drain": [], "monitor": ["Output curve"]}


def test_a_role_all_experiments_need_still_holds_it() -> None:
    view = bench_fake.view(
        roles=(
            bench_fake.role("a", None, needed_by=("First", "Second")),
            bench_fake.role("b", "smu1:b", needed_by=("Second",)),
        ),
        ready=False,
    )
    shown = convert(view, {}, {})
    assert shown["todo"] == {"code": "choose-channel", "name": "a"}
    assert [s["done"] for s in shown["steps"]][1] is False
    assert [r["onlyFor"] for r in shown["roles"]] == [[], []]


def test_the_limits_step_looks_at_the_roles_of_the_ready_experiments_only() -> None:
    view = bench_fake.view(
        roles=(
            bench_fake.role("gate", "smu1:a", limits_state="none"),
            bench_fake.role("monitor", None, needed_by=("Output curve",)),
        ),
        ready=False,
    )
    assert convert(view, {}, {})["todo"] == {"code": "set-limits", "name": "gate"}


def test_binding_the_other_role_later_works_as_before() -> None:
    shown = convert(two_experiments(channel="smu1:c", limits_state="none"), {}, {})
    assert [r["onlyFor"] for r in shown["roles"]] == [[], [], []]
    assert shown["todo"] == {"code": "set-limits", "name": "monitor"}
