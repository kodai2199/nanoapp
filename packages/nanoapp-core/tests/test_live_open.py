"""The live instruments opening: the instruments file, a damaged one, roles, simulated off."""

import dataclasses
import time
from pathlib import Path

import pytest
from nanoapp_core import instrument_files
from nanoapp_sdk.problem import Problem
from nanoapp_sdk.spec import RoleSpec

from core_support import live as support
from core_support.live import bound, instrument, project


def test_empty_files_give_an_empty_usable_instruments(make_rig):
    # the roles come from the plugins' experiments: these two, whatever else is in `plugins/`
    chosen = [p for p in support.all_plugins() if p.name in ("scenarios", "fet-sweeps")]
    rig = make_rig(plugins_=chosen).open()
    view = rig.view()
    assert view.instruments == ()
    assert view.roles == ()
    assert view.next == "add-instrument"
    assert not view.ready
    assert [r.code for r in view.waiting] == ["no-instrument", "no-channel"]
    assert view.problems == () and not view.search.searching
    assert view.zero.state == "idle" and view.zero.not_safe == ()
    assert rig.live.pids() == []
    assert not rig.instruments_path.exists()


def test_the_roles_are_the_union_of_every_experiment_in_plugin_order(
    make_rig, tmp_path
):
    rig = make_rig(
        instruments=[instrument(tmp_path, "m1")],
        roles=project(gate="m1:a", inst="m1"),
    ).open()
    gate = rig.role("gate")
    assert gate.kind == "SourceMeter"
    # in plugin order; "Pulse check" (another plugin) also needs a source meter
    assert {"Pulse check", "Sweep", "Transfer curve"} <= set(gate.needed_by)
    assert gate.needed_by.index("Transfer curve") < gate.needed_by.index("Sweep")
    assert rig.role("inst").kind == "Raw"
    assert rig.role("inst").needed_by == ("Asks",)
    assert [(c.name, c.unit, c.value) for c in gate.limits] == [
        ("max_voltage", "V", None),
        ("max_step", "V", None),
        ("step_delay", "s", None),
        ("current_limit", "A", None),
        ("max_edge", "V", None),
    ]
    assert gate.limits_state == "none"
    assert {c.name: c.default for c in gate.limits} == {  # what the kind uses unset
        "max_voltage": 200.0,
        "max_step": None,
        "step_delay": None,
        "current_limit": 1e-6,
        "max_edge": None,
    }
    assert [(r.name, r.unit, r.value, r.at) for r in gate.readings] == [
        ("voltage", "V", None, None),
        ("current", "A", None, None),
    ]
    assert (gate.setting.name, gate.setting.unit) == ("voltage", "V")


def test_two_experiments_that_declare_different_kinds_for_a_role_are_a_problem(
    make_rig, tmp_path
):
    (scenarios,) = [p for p in support.all_plugins() if p.name == "scenarios"]
    entry = scenarios.entries[0]
    other = dataclasses.replace(
        entry,
        ref="odd",
        spec=dataclasses.replace(
            entry.spec,
            entry="odd",
            name="Odd",
            roles=(RoleSpec("gate", "Raw", ()),),
        ),
    )
    odd = dataclasses.replace(scenarios, name="zzz", entries=(other,))
    rig = make_rig(
        plugins_=[scenarios, odd],
        instruments=[instrument(tmp_path, "m1")],
        roles=project(gate="m1:a"),
    ).open()
    (problem,) = rig.view().problems
    assert problem.code == "role-kind-conflict"
    assert problem.facts["role"] == "gate"
    assert set(problem.facts["kinds"]) == {"SourceMeter", "Raw"}
    assert rig.role("gate").kind == "SourceMeter"  # the first one counts


def test_every_instrument_connects_by_itself_on_open_in_use_or_not(make_rig, tmp_path):
    rig = make_rig(
        instruments=[instrument(tmp_path, "m1"), instrument(tmp_path, "m2")],
        roles=project(gate="m1:a"),
    ).open()
    assert rig.instrument_view("m1").in_use and not rig.instrument_view("m2").in_use
    view = rig.connected("m1")
    rig.connected("m2")  # not in use, connected all the same
    assert len(rig.live.pids()) == 2
    assert support.filemeter.connects(tmp_path / "m2") == 1
    assert view.instruments[0].identity == "File source meter m1"
    assert view.instruments[0].driver_name == "File source meter"
    assert view.instruments[0].channels == ("a", "b")
    assert not view.instruments[0].simulated and view.instruments[0].problem is None


def test_opening_starts_every_connect_and_waits_for_none(make_rig, tmp_path):
    """One instrument that never answers its connect holds back neither the open nor the others'."""
    (tmp_path / "m1").mkdir()
    support.filemeter.set_flags(tmp_path / "m1", hang=["connect"])
    rig = make_rig(
        instruments=[
            instrument(tmp_path, "m1", connect_timeout=30.0),
            instrument(tmp_path, "m2"),
            instrument(tmp_path, "m3"),
        ],
        roles=project(
            gate="m2:a"
        ),  # m1 and m3 are in no role: they connect all the same
    )
    began = time.monotonic()
    rig.open()
    assert time.monotonic() - began < 2.0
    rig.wait_until(
        lambda v: rig.instrument_view("m1").state == "connecting",
        what="the first connect",
    )
    rig.connected("m2")
    rig.connected("m3")
    assert rig.instrument_view("m1").state == "connecting"


def test_a_damaged_instruments_file_is_kept_and_the_instruments_starts_empty(
    make_rig, tmp_path
):
    path = tmp_path / "settings" / "instruments.toml"
    path.parent.mkdir()
    path.write_text("[instruments.m1\nbroken", encoding="utf-8")
    rig = make_rig(write=False).open()
    kept = tmp_path / "settings" / "instruments.toml.damaged"
    view = rig.view()
    assert view.instruments == () and view.next == "add-instrument"
    assert list(view.problems) == [Problem("damaged-instruments", {"moved": str(kept)})]
    assert kept.read_text(encoding="utf-8") == "[instruments.m1\nbroken"
    assert not path.exists()
    rig.live.connections.add_instrument(
        "m9", "file-source-meter", str(tmp_path / "m9")
    )  # usable
    assert "m9" in instrument_files.load_instruments(path)


def test_simulated_instruments_are_hidden_while_the_setting_is_off(make_rig, tmp_path):
    sim = instrument_files.Instrument("sim1", "sim-source-meter", "SIM::1", {}, {})
    rig_files = [instrument(tmp_path, "m1"), sim]
    rig = make_rig(instruments=rig_files, roles=project(gate="sim1:a", drain="m1:b"))
    before = rig.instruments_path.read_bytes()
    rig.open()
    view = rig.view()
    assert [i.name for i in view.instruments] == ["m1"]
    gate = rig.role("gate")
    assert gate.channel is None and gate.missing == ("simulated-off", "sim1")
    assert all(c.instrument != "sim1" for r in view.roles for c in r.choices)
    assert all(d.driver != "sim-source-meter" for d in view.drivers)
    rig.connected("m1")
    assert len(rig.live.pids()) == 1  # m1 only: the simulated one is never connected
    assert not any(i.driver == "sim-source-meter" for i in rig.view().instruments)
    rig.close()
    after = rig.instruments_path.read_bytes()
    assert before == after  # nothing lost, nothing changed


def test_simulated_instruments_show_with_a_tag_while_the_setting_is_on(
    make_rig, tmp_path
):
    sim = instrument_files.Instrument("sim1", "sim-source-meter", "SIM::1", {}, {})
    rig = make_rig(
        instruments=[sim], roles=project(gate="sim1:a"), simulated=True
    ).open()
    (shown,) = rig.view().instruments
    assert shown.simulated and shown.name == "sim1"
    assert rig.role("gate").channel == "sim1:a" and rig.role("gate").missing is None
    assert any(d.driver == "sim-source-meter" for d in rig.view().drivers)


def test_a_project_naming_an_instrument_this_pc_lacks_says_so_and_loses_nothing(
    make_rig, tmp_path
):
    rig = make_rig(
        instruments=[instrument(tmp_path, "m1")],
        roles=project(gate="smu9:a", drain="m1:a"),
    ).open()
    gate = rig.role("gate")
    assert gate.channel is None and gate.missing == ("not-on-this-pc", "smu9")
    assert bound(rig, "gate") == "smu9:a"
    rig.live.channels.set_limit(
        "drain", "max_voltage", "5"
    )  # saving other things keeps it
    assert bound(rig, "gate") == "smu9:a"
    rig.bind("gate", "m1:b")  # only choosing again replaces it
    assert bound(rig, "gate") == "m1:b"
    assert rig.role("gate").missing is None


def test_a_role_in_the_file_no_experiment_asks_for_is_kept_and_not_shown(
    make_rig, tmp_path
):
    rig = make_rig(
        instruments=[instrument(tmp_path, "m1")],
        roles=project(gate="m1:a", extra=("m1:b", {"max_voltage": 3.0})),
    ).open()
    assert "extra" not in [r.name for r in rig.view().roles]
    rig.live.channels.set_limit("gate", "max_voltage", "4")
    assert bound(rig, "extra") == "m1:b"
    assert rig.live.channels.limits_of("m1:b") == {"max_voltage": 3.0}


def test_a_driver_not_installed_is_a_problem_on_its_instrument(make_rig, tmp_path):
    ghost = instrument_files.Instrument("old", "vendor-driver", "GPIB0::1", {}, {})
    rig = make_rig(instruments=[ghost], roles=project(gate="old:a")).open()
    shown = rig.instrument_view("old")
    assert shown.problem.code == "no-plugin"
    assert shown.problem.facts["plugin"] == "vendor-driver"
    assert shown.driver_name == "vendor-driver" and shown.channels == ()
    view = rig.wait_until(
        lambda v: v.instruments[0].state == "not reachable", what="the failed connect"
    )
    assert view.instruments[0].reason


def _meters(view):
    """What the search found from the simulated source meter driver."""
    return [f for f in view.search.found if f.driver == "sim-source-meter"]


def test_search_finds_the_simulated_meters_only_when_they_are_on(make_rig):
    off = make_rig().open()
    off.live.connections.search()
    view = off.wait_until(lambda v: not v.search.searching and v.search.searched)
    assert view.search.found == ()
    assert [s.driver for s in view.search.searched] == ["file-source-meter"]
    assert view.search.searched[0].outcome == "cannot-search"
    on = make_rig(tmp_path=off.tmp_path / "on", simulated=True).open()
    on.live.connections.search()
    assert on.view().search.searching
    view = on.wait_until(
        lambda v: not v.search.searching and len(_meters(v)) == 1,
        what="the search to find the meter",
    )
    assert [f.address for f in _meters(view)] == ["SIM::1"]
    assert all(f.simulated for f in view.search.found)
    count = len(view.search.found)  # the simulated lock-in answers too
    on.live.connections.search()  # again: a new search, the old results are replaced
    on.wait_until(lambda v: not v.search.searching and len(v.search.found) == count)


def _entry(path, name):
    """The text of one instrument's entry in instruments.toml."""
    lines, inside = [], False
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if line.startswith("["):
            inside = line == f"[instruments.{name}]"
        if inside:
            lines.append(line)
    return "\n".join(lines).strip()


def _hidden_instruments(tmp_path):
    sim = instrument_files.Instrument("sim1", "sim-source-meter", "SIM::1", {}, {})
    return dict(
        instruments=[
            instrument(tmp_path, "m1"),
            instrument(tmp_path, "m2"),
            instrument(tmp_path, "m3"),
            sim,
        ],
        roles=project(
            gate=("sim1:a", {"max_voltage": 3.0}),
            drain=("m1:a", {"max_voltage": 5.0}),
            extra=("m2:a", {"max_voltage": 4.0}),
        ),
    )


WRITES = {
    "add": (
        lambda rig, tmp: rig.live.connections.add_instrument(
            "m4", "file-source-meter", str(tmp / "m4")
        ),
        (),
    ),
    "rename": (
        lambda rig, tmp: rig.live.connections.rename_instrument("m3", "m3x"),
        (),
    ),
    "address": (
        lambda rig, tmp: rig.live.connections.set_address("m3", str(tmp / "elsewhere")),
        (),
    ),
    "remove": (lambda rig, tmp: rig.live.connections.remove_instrument("m3"), ()),
    "limit": (
        lambda rig, tmp: rig.live.channels.set_limit("drain", "max_voltage", "7"),
        ("drain",),
    ),
    "bind": (lambda rig, tmp: rig.bind("drain", "m2:b"), ("drain",)),
    "bind-hidden-away": (
        lambda rig, tmp: rig.bind("gate", "m1:b"),
        ("gate",),
    ),
    "bind-hidden-none": (
        lambda rig, tmp: rig.bind("gate", None),
        ("gate",),
    ),
}


@pytest.mark.parametrize("write", WRITES)
def test_a_write_while_simulated_ones_are_hidden_keeps_their_entries_and_bindings(
    make_rig, tmp_path, write
):
    rig = make_rig(**_hidden_instruments(tmp_path))
    entry = _entry(rig.instruments_path, "sim1")
    assert entry.startswith("[instruments.sim1]") and "SIM::1" in entry
    rig.open()
    roles_before = dict(rig.live.channels.scopes.get("", {}))
    # the precondition: the simulated instrument really is hidden in the view
    assert "sim1" not in [i.name for i in rig.view().instruments]
    assert rig.role("gate").missing == ("simulated-off", "sim1")
    act, touched = WRITES[write]
    act(rig, tmp_path)
    assert _entry(rig.instruments_path, "sim1") == entry
    assert (
        instrument_files.load_instruments(rig.instruments_path)["sim1"].driver
        == "sim-source-meter"
    )
    roles_after = dict(rig.live.channels.scopes.get("", {}))
    if write == "bind-hidden-none":  # a role bound to nothing is not held at all
        assert set(roles_after) == set(roles_before) - {"gate"}
    else:
        assert set(roles_after) == set(roles_before)
    for name, role in roles_before.items():
        if name not in touched:
            assert roles_after[name] == role, name
    if write == "bind-hidden-away":
        assert roles_after["gate"].channel == "m1:b"
    assert _entry(rig.instruments_path, "sim1") == entry


def test_a_hidden_binding_can_go_to_a_visible_channel_and_back_to_none(
    make_rig, tmp_path
):
    rig = make_rig(**_hidden_instruments(tmp_path)).open()
    entry = _entry(rig.instruments_path, "sim1")
    rig.bind("gate", "m1:b")
    rig.bind("gate", None)
    assert bound(rig, "gate") is None
    assert _entry(rig.instruments_path, "sim1") == entry
    assert bound(rig, "extra") == "m2:a"


def test_the_facts_of_a_channel_are_its_model_limits_and_switches(make_rig, tmp_path):
    pinned = instrument(tmp_path, "m1", switches={"a": {"spare": True}})
    rig = make_rig(
        instruments=[pinned, instrument(tmp_path, "m2")],
        roles=project(gate="m1:a"),
    ).open()
    facts = rig.live.channels.facts_of
    label = {"en": "A test switch", "it": "A test switch"}
    assert facts("m1:a") == {
        "limits": {},
        "model": "File source meter",
        "label": "m1 · a",
        "switches": {"spare": {"label": label, "on": True}},
    }
    assert facts("m1:b")["switches"]["spare"]["on"] is False  # the driver's default
    assert facts("M2:a")["switches"]["spare"]["on"] is False  # written in any case
    assert facts("m1")["switches"] == {}  # a whole instrument has none
    none = {"limits": {}, "model": None, "label": None, "switches": {}}
    assert facts("nowhere:a") == none and facts(None) == none
    assert facts("M2:a")["label"] == "m2 · a"  # the file's name, as the card writes it
    assert str(tmp_path) not in repr(facts("m1:a"))  # never an address or path


def test_the_facts_of_a_driver_not_installed_name_no_model(make_rig, tmp_path):
    ghost = instrument_files.Instrument("old", "vendor-driver", "GPIB0::1", {}, {})
    rig = make_rig(instruments=[ghost], roles=project(gate="old:a")).open()
    assert rig.live.channels.facts_of("old:a") == {
        "limits": {},
        "model": None,
        "label": "old · a",
        "switches": {},
    }
