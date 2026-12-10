"""The live bench opening: the files, the seed, damaged files, roles, simulated off."""

import dataclasses
import importlib.util
import sys
from pathlib import Path

import pytest
from nanoapp_core import bench
from nanoapp_core.plugins import current_system
from nanoapp_core.errors import BenchRefused
from nanoapp_sdk.tooling.manifest import RoleSpec

HERE = Path(__file__).resolve().parent


def _load():
    if "live_support" not in sys.modules:
        spec = importlib.util.spec_from_file_location(
            "live_support", HERE / "live_support.py"
        )
        module = importlib.util.module_from_spec(spec)
        sys.modules["live_support"] = module
        spec.loader.exec_module(module)
    return sys.modules["live_support"]


support = _load()
make_rig = support.make_rig
token = support.token
instrument = support.instrument
project = support.project


def test_empty_files_give_an_empty_usable_bench(make_rig):
    # the roles come from the plugins' experiments: these two, whatever else is in `plugins/`
    chosen = [
        p for p in support.all_plugins() if p.name in ("scenarios", "transfer-curve")
    ]
    rig = make_rig(plugins_=chosen).open()
    view = rig.view()
    assert view.instruments == ()
    assert [r.name for r in view.roles] == ["gate", "drain", "inst", "stage"]
    assert all(r.channel is None and r.missing is None for r in view.roles)
    assert view.next == "add-instrument"
    assert not view.ready
    assert [r.code for r in view.waiting] == ["no-instrument", "no-channel"]
    assert view.problems == () and not view.search.searching
    assert view.zero.state == "idle" and view.zero.not_safe == ()
    assert rig.live.pids() == []
    assert not rig.instruments_path.exists() and not rig.bench_path.exists()


def test_the_roles_are_the_union_of_every_experiment_in_plugin_order(make_rig):
    rig = make_rig().open()
    gate = rig.role("gate")
    assert gate.kind == "SourceMeter"
    # in plugin order; "Pulses" (another plugin) also needs a source meter
    assert {"Pulses", "Sweep", "Transfer curve"} <= set(gate.needed_by)
    assert gate.needed_by.index("Sweep") < gate.needed_by.index("Transfer curve")
    assert rig.role("inst").kind == "Raw"
    assert rig.role("inst").needed_by == ("Asks",)
    stage = rig.role("stage")  # a role class the SDK does not know
    assert stage.kind == "Thermometer"
    assert stage.limits == () and stage.limits_state == "not-needed"
    assert stage.readings == () and stage.setting is None and stage.choices == ()
    assert [(c.name, c.unit, c.value) for c in gate.limits] == [
        ("max_voltage", "V", None),
        ("max_step", "V", None),
        ("step_delay", "s", None),
    ]
    assert gate.limits_state == "none"
    assert [(r.name, r.unit, r.value, r.at) for r in gate.readings] == [
        ("voltage", "V", None, None),
        ("current", "A", None, None),
    ]
    assert (gate.setting.name, gate.setting.unit) == ("voltage", "V")


def test_two_experiments_that_declare_different_kinds_for_a_role_are_a_problem(
    make_rig,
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
    rig = make_rig(plugins_=[scenarios, odd]).open()
    (problem,) = rig.view().problems
    assert problem.code == "role-kind-conflict"
    assert problem.detail[0] == "gate" and set(problem.detail[1:]) == {
        "SourceMeter",
        "Raw",
    }
    assert rig.role("gate").kind == "SourceMeter"  # the first one counts


def test_instruments_in_use_connect_by_themselves_and_others_do_not(make_rig, tmp_path):
    rig = make_rig(
        instruments=[instrument(tmp_path, "m1"), instrument(tmp_path, "m2")],
        roles=project(gate="m1:a"),
    ).open()
    assert rig.instrument_view("m1").in_use and not rig.instrument_view("m2").in_use
    view = rig.connected("m1")
    assert rig.instrument_view("m2").state == "not connected"
    assert len(rig.live.pids()) == 1
    assert support.filemeter.connects(tmp_path / "m2") == 0
    assert view.instruments[0].identity == "File source meter m1"
    assert view.instruments[0].driver_name == "File source meter"
    assert view.instruments[0].channels == ("a", "b")
    assert not view.instruments[0].simulated and view.instruments[0].problem is None


def test_a_project_bound_to_nothing_connects_nothing(make_rig, tmp_path):
    rig = make_rig(instruments=[instrument(tmp_path, "m1")], roles=project()).open()
    assert rig.view().next == "choose-channels"
    assert rig.live.pids() == []


def test_a_new_project_is_seeded_from_the_first_good_candidate(make_rig, tmp_path):
    seeds = tmp_path / "seeds"
    bench.save_project(seeds / "parent.toml", project(gate="m1:a"))
    (seeds / "broken.toml").write_text("not [toml", encoding="utf-8")
    rig = make_rig(
        instruments=[instrument(tmp_path, "m1")],
        roles=None,
        seed=[seeds / "none.toml", seeds / "broken.toml", seeds / "parent.toml"],
    ).open()
    assert rig.role("gate").channel == "m1:a"
    assert bench.load_project(rig.bench_path).roles["gate"].channel == "m1:a"


def test_an_existing_bench_is_never_seeded_over(make_rig, tmp_path):
    seeds = tmp_path / "seeds"
    bench.save_project(seeds / "parent.toml", project(gate="m1:a"))
    rig = make_rig(
        instruments=[instrument(tmp_path, "m1")],
        roles=project(drain="m1:b"),
        seed=[seeds / "parent.toml"],
    ).open()
    assert rig.role("gate").channel is None and rig.role("drain").channel == "m1:b"


def test_a_damaged_instruments_file_is_kept_and_the_bench_starts_empty(
    make_rig, tmp_path
):
    path = tmp_path / "settings" / "instruments.toml"
    path.parent.mkdir()
    path.write_text("[instruments.m1\nbroken", encoding="utf-8")
    rig = make_rig(write=False).open()
    kept = tmp_path / "settings" / "instruments.toml.damaged"
    view = rig.view()
    assert view.instruments == () and view.next == "add-instrument"
    assert [(p.code, p.detail) for p in view.problems] == [
        ("damaged-instruments", (str(kept),))
    ]
    assert kept.read_text(encoding="utf-8") == "[instruments.m1\nbroken"
    assert not path.exists()
    rig.live.add_instrument("m9", "file-source-meter", str(tmp_path / "m9"))  # usable
    assert "m9" in bench.load_instruments(path)


def test_an_instruments_file_the_bench_refuses_is_kept_too(make_rig, tmp_path):
    path = tmp_path / "settings" / "instruments.toml"
    path.parent.mkdir()
    text = 'format = 1\n[instruments."bad name!"]\nplugin = "x"\naddress = "y"\n'
    path.write_text(text, encoding="utf-8")
    rig = make_rig(write=False).open()
    kept = Path(str(path) + ".damaged")
    assert rig.view().problems[0].code == "damaged-instruments"
    assert kept.read_text(encoding="utf-8") == text


def test_a_damaged_bench_file_is_kept_and_the_project_starts_empty(make_rig, tmp_path):
    path = tmp_path / "project" / "bench.toml"
    path.parent.mkdir()
    path.write_bytes(b"\xff\xfe not text")
    rig = make_rig(
        instruments=[instrument(tmp_path, "m1")], write=True, roles=None
    ).open()
    view = rig.view()
    kept = tmp_path / "project" / "bench.toml.damaged"
    assert [(p.code, p.detail) for p in view.problems] == [
        ("damaged-bench", (str(kept),))
    ]
    assert kept.read_bytes() == b"\xff\xfe not text"
    assert all(r.channel is None for r in view.roles)
    rig.live.bind("gate", "m1:a")
    assert bench.load_project(path).roles["gate"].channel == "m1:a"


def test_a_second_open_is_refused_and_a_closed_bench_refuses_actions(make_rig):
    rig = make_rig().open()
    with pytest.raises(RuntimeError):
        rig.live.open()
    assert rig.close() == ()
    with pytest.raises(BenchRefused) as caught:
        rig.live.zero()
    assert caught.value.code == "closed"


def test_simulated_instruments_are_hidden_while_the_setting_is_off(make_rig, tmp_path):
    sim = bench.Instrument("sim1", "sim-source-meter", "SIM::1", {}, {})
    rig_files = [instrument(tmp_path, "m1"), sim]
    rig = make_rig(instruments=rig_files, roles=project(gate="sim1:a", drain="m1:b"))
    before = (
        rig.instruments_path.read_bytes(),
        rig.bench_path.read_bytes(),
    )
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
    after = (rig.instruments_path.read_bytes(), rig.bench_path.read_bytes())
    assert before == after  # nothing lost, nothing changed


def test_simulated_instruments_show_with_a_tag_while_the_setting_is_on(
    make_rig, tmp_path
):
    sim = bench.Instrument("sim1", "sim-source-meter", "SIM::1", {}, {})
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
    assert bench.load_project(rig.bench_path).roles["gate"].channel == "smu9:a"
    rig.live.set_limit("drain", "max_voltage", "5")  # saving other things keeps it
    assert bench.load_project(rig.bench_path).roles["gate"].channel == "smu9:a"
    rig.live.bind("gate", "m1:b")  # only choosing again replaces it
    assert bench.load_project(rig.bench_path).roles["gate"].channel == "m1:b"
    assert rig.role("gate").missing is None


def test_a_role_in_the_file_no_experiment_asks_for_is_kept_and_not_shown(
    make_rig, tmp_path
):
    rig = make_rig(
        instruments=[instrument(tmp_path, "m1")],
        roles=project(gate="m1:a", extra=("m1:b", {"max_voltage": 3.0})),
    ).open()
    assert "extra" not in [r.name for r in rig.view().roles]
    rig.live.set_limit("gate", "max_voltage", "4")
    saved = bench.load_project(rig.bench_path).roles
    assert saved["extra"].channel == "m1:b" and saved["extra"].limits == {
        "max_voltage": 3.0
    }


def test_a_driver_not_installed_is_a_problem_on_its_instrument(make_rig, tmp_path):
    ghost = bench.Instrument("old", "vendor-driver", "GPIB0::1", {}, {})
    rig = make_rig(instruments=[ghost], roles=project(gate="old:a")).open()
    shown = rig.instrument_view("old")
    assert shown.problem and "vendor-driver" in shown.problem
    assert shown.driver_name == "vendor-driver" and shown.channels == ()
    view = rig.wait_until(
        lambda v: v.instruments[0].state == "not reachable", what="the failed connect"
    )
    assert view.instruments[0].reason


def test_a_plugin_not_for_this_system_is_a_problem_on_its_instrument(
    make_rig, tmp_path
):
    plugins = [
        dataclasses.replace(
            p, systems=("windows",) if p.name == "file-source-meter" else p.systems
        )
        for p in support.all_plugins()
    ]
    if current_system() == "windows":
        pytest.skip("this test is for the other systems")
    rig = make_rig(instruments=[instrument(tmp_path, "m1")], plugins_=plugins).open()
    assert "not for" in rig.instrument_view("m1").problem


def _meters(view):
    """What the search found from the simulated source meter driver."""
    return [f for f in view.search.found if f.driver == "sim-source-meter"]


def test_search_finds_the_simulated_meters_only_when_they_are_on(make_rig):
    off = make_rig().open()
    off.live.search()
    view = off.wait_until(lambda v: not v.search.searching and v.search.searched)
    assert view.search.found == ()
    assert [s.driver for s in view.search.searched] == ["file-source-meter"]
    assert view.search.searched[0].outcome == "cannot-search"
    on = make_rig(tmp_path=off.tmp_path / "on", simulated=True).open()
    on.live.search()
    assert on.view().search.searching
    view = on.wait_until(
        lambda v: not v.search.searching and len(_meters(v)) == 2,
        what="the search to find both meters",
    )
    assert sorted(f.address for f in _meters(view)) == ["SIM::1", "SIM::2"]
    assert all(f.simulated for f in view.search.found)
    count = len(view.search.found)  # the simulated lock-in answers too
    on.live.search()  # again: a new search, the old results are replaced
    on.wait_until(lambda v: not v.search.searching and len(v.search.found) == count)


def test_cancel_search_ends_it(make_rig):
    rig = make_rig(simulated=True).open()
    rig.live.search()
    rig.live.cancel_search()
    rig.wait_until(lambda v: not v.search.searching, what="the search to end")


def _entry(path, name):
    """The text of one instrument's entry in instruments.toml."""
    lines, inside = [], False
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if line.startswith("["):
            inside = line == f"[instruments.{name}]"
        if inside:
            lines.append(line)
    return "\n".join(lines).strip()


def _hidden_bench(tmp_path):
    sim = bench.Instrument("sim1", "sim-source-meter", "SIM::1", {}, {})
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
        lambda rig, tmp: rig.live.add_instrument(
            "m4", "file-source-meter", str(tmp / "m4")
        ),
        (),
    ),
    "rename": (lambda rig, tmp: rig.live.rename_instrument("m3", "m3x"), ()),
    "address": (
        lambda rig, tmp: rig.live.set_address("m3", str(tmp / "elsewhere")),
        (),
    ),
    "remove": (lambda rig, tmp: rig.live.remove_instrument("m3"), ()),
    "limit": (
        lambda rig, tmp: rig.live.set_limit("drain", "max_voltage", "7"),
        ("drain",),
    ),
    "bind": (lambda rig, tmp: rig.live.bind("drain", "m2:b"), ("drain",)),
    "bind-hidden-away": (lambda rig, tmp: rig.live.bind("gate", "m1:b"), ("gate",)),
    "bind-hidden-none": (lambda rig, tmp: rig.live.bind("gate", None), ("gate",)),
}


@pytest.mark.parametrize("write", WRITES)
def test_a_write_while_simulated_ones_are_hidden_keeps_their_entries_and_bindings(
    make_rig, tmp_path, write
):
    rig = make_rig(**_hidden_bench(tmp_path))
    entry = _entry(rig.instruments_path, "sim1")
    assert entry.startswith("[instruments.sim1]") and "SIM::1" in entry
    roles_before = bench.load_project(rig.bench_path).roles
    rig.open()
    # the precondition: the simulated instrument really is hidden in the view
    assert "sim1" not in [i.name for i in rig.view().instruments]
    assert rig.role("gate").missing == ("simulated-off", "sim1")
    act, touched = WRITES[write]
    act(rig, tmp_path)
    assert _entry(rig.instruments_path, "sim1") == entry
    assert (
        bench.load_instruments(rig.instruments_path)["sim1"].driver
        == "sim-source-meter"
    )
    roles_after = bench.load_project(rig.bench_path).roles
    assert set(roles_after) == set(roles_before)
    for name, role in roles_before.items():
        if name not in touched:
            assert roles_after[name] == role, name
    if write == "bind-hidden-none":
        assert roles_after["gate"].channel is None
    if write == "bind-hidden-away":
        assert roles_after["gate"].channel == "m1:b"
    assert _entry(rig.instruments_path, "sim1") == entry


def test_a_hidden_binding_can_go_to_a_visible_channel_and_back_to_none(
    make_rig, tmp_path
):
    rig = make_rig(**_hidden_bench(tmp_path)).open()
    entry = _entry(rig.instruments_path, "sim1")
    rig.live.bind("gate", "m1:b")
    rig.live.bind("gate", None)
    assert bench.load_project(rig.bench_path).roles["gate"].channel is None
    assert _entry(rig.instruments_path, "sim1") == entry
    assert bench.load_project(rig.bench_path).roles["extra"].channel == "m2:a"
