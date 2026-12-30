"""The connections bridge: the open experiment's roles, the channels that fit each, the choice
and where it came from, and what is bound at a pick and saved at Confirm. Fake instruments and control."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from nanoapp_core import wiring
from nanoapp_core.errors import Refused
from nanoapp_core.plugins import ExperimentSpec
from nanoapp_core.wiring import Candidate
from tools.fakes import run as run_fake

from tests.bridges_support import until
from tests.run_support import RunSet, open_project

pytest_plugins = ("tests.bridges_support", "tests.run_support")

LOCKIN = run_fake.LOCKIN
FITS = {
    "LockIn": [Candidate("sr830:ref", "lockin"), Candidate("sr830:other")],
    "DCSource": [
        Candidate("smu1:a", "sources"),
        Candidate("sr830:aux1"),
        Candidate("smu1:b", "Sources"),
    ],
    "Voltmeter": [Candidate("dmm:v")],
}


def open_wired(
    rs: RunSet,
    fits: dict[str, list[Candidate]] | None = None,
    before: Callable[[], None] | None = None,
    spec: ExperimentSpec | None = None,
) -> Any:
    """A project whose instruments have `fits`, with the lock-in sweep open on its form."""

    def setup(control: Any) -> None:
        control.offer_list = [run_fake.lockin_offer()]
        control.specs[LOCKIN] = spec or run_fake.lockin_spec()

    rs.controls.setup = setup
    marked = rs.live.setup

    def with_fits(live: Any) -> None:
        marked(live)
        live.fits.update(FITS if fits is None else fits)

    rs.live.setup = with_fits
    open_project(rs)
    if before is not None:
        before()
    rs.experiments.open(LOCKIN)
    until(lambda: rs.connections.experiment == LOCKIN, what="the connections")
    return rs.live.live


def choose(rs: RunSet, role: str, *channels: str) -> None:
    """A pick of `role` confirmed: what `save` and `keep` do with the table."""
    held = {r["name"]: r["choice"] for r in rs.connections.roles}
    table = {n: [c for c in v.split(", ") if c] for n, v in held.items()}
    table[role] = [c for c in channels if c]
    rs.connections.save(table)
    rs.connections.keep(table)


def stored(rs: RunSet) -> dict:
    path = rs.base.context.data_folder.connections_path(
        rs.shell.current_user(), rs.shell.project
    )
    return wiring.load_connections(path).get(LOCKIN, {})


def roles(rs: RunSet) -> dict[str, dict[str, Any]]:
    return {r["name"]: r for r in rs.connections.roles}


def bound(live: Any) -> dict[str, Any]:
    """The roles the last `bind_scope` call asked the instruments to hold."""
    scope, held, _decls = live.called("bind_scope")[-1]
    assert scope == LOCKIN
    return held


def test_the_roles_come_with_the_channels_that_fit_and_a_choice_by_label(
    run_set: RunSet,
) -> None:
    live = open_wired(run_set)
    found = roles(run_set)
    assert list(found) == ["lockin", "sources", "meter"]
    lockin = found["lockin"]
    assert (lockin["kind"], lockin["kindLabel"], lockin["shape"]) == (
        "LockIn",
        "LockIn",
        "one",
    )
    assert lockin["label"] == "Lock-in"
    assert (lockin["choice"], lockin["how"]) == ("sr830:ref", "label")
    assert [(c["channel"], c["label"]) for c in lockin["candidates"]] == [
        ("sr830:ref", "lockin"),
        ("sr830:other", ""),
    ]
    assert found["sources"]["shape"] == "list" and found["sources"]["choice"] == ""
    assert (found["meter"]["choice"], found["meter"]["how"]) == ("", "")
    assert bound(live) == {"lockin": "sr830:ref", "sources": [], "meter": None}


def test_a_candidate_carries_the_limits_of_its_instrument_and_channel(
    run_set: RunSet,
) -> None:
    open_wired(run_set)
    run_set.instruments.instruments = [
        {
            "name": "sr830",
            "limits": {"": {"max_voltage": 10.0}, "ref": {"max_step": 1.0}},
        }
    ]
    run_set.connections._show()
    ref, other = roles(run_set)["lockin"]["candidates"]
    assert ref["limits"] == {"max_voltage": 10.0, "max_step": 1.0}
    assert other["limits"] == {"max_voltage": 10.0}


def test_a_pick_is_bound_and_shown_and_only_a_confirm_saves_it(
    run_set: RunSet,
) -> None:
    live = open_wired(run_set)
    run_set.connections.hold({"lockin": ["sr830:other"]})
    lockin = roles(run_set)["lockin"]
    assert (lockin["choice"], lockin["how"]) == ("sr830:other", "")
    assert bound(live)["lockin"] == "sr830:other"
    assert stored(run_set) == {}
    choose(run_set, "lockin", "sr830:other")
    assert roles(run_set)["lockin"]["how"] == "saved"
    # the whole table, a role left empty too
    assert stored(run_set) == {
        "lockin": "sr830:other",
        "sources": [],
        "meter": "",
    }
    last = run_set.shell.current_user().settings.last_channels
    assert last[LOCKIN]["lockin"] == "sr830:other"


def test_a_saved_choice_wins_when_the_experiment_opens_again(run_set: RunSet) -> None:
    open_wired(run_set)
    choose(run_set, "lockin", "sr830:other")
    run_set.connections.close()
    run_set.connections.open(LOCKIN)
    assert (roles(run_set)["lockin"]["choice"], roles(run_set)["lockin"]["how"]) == (
        "sr830:other",
        "saved",
    )


def test_a_list_role_takes_channels_in_the_order_chosen(run_set: RunSet) -> None:
    live = open_wired(run_set)
    choose(run_set, "sources", "smu1:b", "sr830:aux1")
    assert roles(run_set)["sources"]["choice"] == "smu1:b, sr830:aux1"
    assert bound(live)["sources"] == ["smu1:b", "sr830:aux1"]
    assert stored(run_set)["sources"] == ["smu1:b", "sr830:aux1"]


def test_choosing_nothing_clears_the_choice_and_leaves_the_last_one(
    run_set: RunSet,
) -> None:
    live = open_wired(run_set)
    choose(run_set, "lockin", "sr830:other")
    choose(run_set, "lockin", "")
    assert roles(run_set)["lockin"]["choice"] == ""
    assert bound(live)["lockin"] is None
    last = run_set.shell.current_user().settings.last_channels
    assert last[LOCKIN]["lockin"] == "sr830:other"


def test_the_rows_offer_the_chosen_channel_first_then_the_others(
    run_set: RunSet,
) -> None:
    open_wired(run_set)
    choose(run_set, "lockin", "sr830:other")
    rows = [r for r in run_set.connections.rows() if r["role"] == "lockin"]
    assert [r["channel"] for r in rows] == ["sr830:other", "sr830:ref"]
    assert rows[0] == {
        "name": "lockin",
        "role": "lockin",
        "channel": "sr830:other",
        "kindLabel": "LockIn",
        "chosen": True,
        "atEnds": [],
        "keepOnly": False,
    }
    places = [r["name"] for r in run_set.connections.rows() if r["role"] == "sources"]
    assert places == ["sources[0]", "sources[1]", "sources[2]"]


def test_a_refusal_of_the_instruments_is_told(run_set: RunSet) -> None:
    live = open_wired(run_set)
    problems: list[str] = []
    run_set.connections.refusedProblem.connect(
        lambda action, problem: problems.append(problem["code"])
    )
    live.refuse["bind_scope"] = Refused(run_fake.Problem("busy", {"name": "x"}))
    run_set.connections.hold({"lockin": ["sr830:other"]})
    assert problems == ["busy"]


def test_closing_lets_go_of_what_the_page_bound(run_set: RunSet) -> None:
    live = open_wired(run_set)
    run_set.connections.close()
    assert live.called("unbind_scope") == [(LOCKIN,)]


def test_the_form_closing_closes_the_connections(run_set: RunSet) -> None:
    open_wired(run_set)
    run_set.run.experimentChanged.emit()  # same experiment: nothing changes
    assert run_set.connections.experiment == LOCKIN
    run_set.shell.leaveProject()
    until(lambda: run_set.connections.experiment == "", what="the page closed")


def test_a_chosen_list_is_what_the_form_starts_with_when_the_experiment_opens_again(
    run_set: RunSet,
) -> None:
    open_wired(run_set)
    assert run_set.run.picks["sources"] == []  # a list starts empty until one is saved
    choose(run_set, "sources", "smu1:b", "sr830:aux1")
    run_set.connections.close()
    run_set.connections.open(LOCKIN)
    until(
        lambda: (
            [p["channel"] for p in run_set.run.picks["sources"]]
            == ["smu1:b", "sr830:aux1"]
        ),
        what="the saved list",
    )


TWO = [Candidate("smu1:a"), Candidate("smu1:b")]


def two_roles(*shapes: tuple[str, str]) -> ExperimentSpec:
    """Roles of one kind, `(name, shape)`, in this order."""
    return ExperimentSpec.from_data(
        {
            "entry": "lockin_sweep:lockin_sweep",
            "kind": "experiment",
            "name": {"en": "Two", "it": "Due"},
            "roles": [
                {
                    "name": name,
                    "kind": "DCSource",
                    "methods": ["set_level"],
                    "shape": shape,
                    "label": {"en": name, "it": name},
                }
                for name, shape in shapes
            ],
            "parameters": [],
        }
    )


def picked(rs: RunSet) -> dict[str, list[str]]:
    return {n: [p["channel"] for p in v] for n, v in rs.run.picks.items()}


def test_the_form_never_guesses_a_free_channel(run_set: RunSet) -> None:
    spec = two_roles(("gate", "one"), ("drain", "one"))
    open_wired(run_set, {"DCSource": TWO}, spec=spec)
    assert picked(run_set) == {"gate": [], "drain": []}
    assert not run_set.run.confirmed and not run_set.run.confirmable


def test_a_saved_channel_that_is_gone_is_not_replaced_by_another(
    run_set: RunSet,
) -> None:
    spec = two_roles(("gate", "one"))
    open_wired(run_set, {"DCSource": TWO}, save(run_set, "gate", "gone:a"), spec)
    assert picked(run_set) == {"gate": []}


def save(rs: RunSet, role: str, channel: str | list[str]) -> Callable[[], None]:
    """Write `channel` in the project's connections, as `open_wired`'s `before`."""

    def write() -> None:
        shell, data = rs.base.shell, rs.base.context.data_folder
        path = data.connections_path(shell.current_user(), shell.project)
        wiring.save(path, LOCKIN, {role: channel})

    return write


@pytest.mark.parametrize(
    "second, saved", [(("drain", "one"), "smu1:a"), (("aux", "list"), ["smu1:a"])]
)
def test_the_form_does_not_suggest_a_channel_saved_for_a_later_role(
    run_set: RunSet, second: tuple[str, str], saved: str | list[str]
) -> None:
    spec = two_roles(("gate", "one"), second)
    open_wired(run_set, {"DCSource": TWO}, save(run_set, second[0], saved), spec)
    assert picked(run_set) == {"gate": [], second[0]: ["smu1:a"]}


def test_a_saved_list_goes_by_its_instruments_current_name(run_set: RunSet) -> None:
    spec = two_roles(("aux", "list"))
    marked = run_set.live.setup
    names = {"old": "smu1"}

    def renaming(live: Any) -> None:
        marked(live)
        live.channels.channel_key = lambda text: ":".join(
            names.get(part, part) for part in text.split(":")
        )

    run_set.live.setup = renaming
    before = save(run_set, "aux", ["old:a"])
    open_wired(run_set, {"DCSource": TWO}, before, spec)
    assert roles(run_set)["aux"]["choice"] == "smu1:a"
    assert picked(run_set) == {"aux": ["smu1:a"]}
    names["smu1"] = "rack"  # renamed with the page open
    run_set.connections.relabel()
    assert roles(run_set)["aux"]["choice"] == "rack:a"


def test_a_channel_of_a_keep_only_kind_offers_no_way_to_end(run_set: RunSet) -> None:
    """An input (a voltmeter) has no output to put back: its kind's at_end reaches the form."""
    open_wired(
        run_set,
        {
            **FITS,
            "Voltmeter": [Candidate("dmm:v", "", ("keep",))],
            "DCSource": [Candidate("smu1:a", "sources", ("zero", "keep"))],
        },
    )
    [row] = [r for r in run_set.connections.rows() if r["role"] == "meter"]
    assert (row["atEnds"], row["keepOnly"]) == (["keep"], True)
    ends = {r["name"]: r["atEnds"] for r in run_set.run.experiment["roles"]}
    assert ends["meter"] == ["keep"] and ends["sources"] == ["zero", "keep"]


def test_the_real_lock_in_offer_names_their_kinds_in_both_languages() -> None:
    """The add button words the kind: a kind with no label per language shows its name."""
    offer = run_fake.real_lockin_offer()
    for _, kind in offer.roles:
        assert set(offer.kind_labels[kind]) == {"en", "it"}, kind
