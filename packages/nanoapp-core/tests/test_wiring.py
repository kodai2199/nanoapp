"""The project's connections: which channel plays each role of each experiment."""

from __future__ import annotations

import pytest

from core_support.live import all_plugins
from nanoapp_core.instrument_files import InstrumentsError, Instrument
from nanoapp_core.datafolder import DataFolder
from nanoapp_core.settings import UserSettings
from nanoapp_core.wiring import (
    Candidate,
    Choice,
    choose,
    fitting,
    load_connections,
    remember,
    resolve,
    resolve_roles,
    take_older_roles_note,
)

A, B, C = Candidate("m:a", "gate"), Candidate("m:b", "Drain"), Candidate("m:c")
EXPERIMENT = "fet-sweeps:fet_sweeps:transfer_curve"


# the resolution order


def test_the_projects_saved_choice_comes_first():
    assert resolve("gate", [A, B, C], "m:c", "m:b") == Choice("m:c", "saved")


def test_without_a_saved_choice_the_one_channel_wired_to_the_role_name_wins():
    assert resolve("GATE", [A, B, C], None, "m:c") == Choice("m:a", "label")
    assert resolve("drain", [A, B, C], None, None) == Choice("m:b", "label")


def test_two_channels_wired_to_one_name_make_no_automatic_choice():
    twin = Candidate("m:d", "Gate")
    assert resolve("gate", [A, B, twin], None, None) == Choice()
    assert resolve("gate", [A, B, twin], None, "m:b") == Choice("m:b", "last")


def test_without_either_the_users_last_choice_is_taken_while_it_still_fits():
    assert resolve("probe", [A, B, C], None, "m:c") == Choice("m:c", "last")
    assert resolve("probe", [A, B], None, "m:c") == Choice()  # no longer there
    assert resolve("probe", [A, B, C], None, None) == Choice()


def test_a_saved_choice_that_no_longer_fits_falls_through():
    assert resolve("gate", [B, C], "m:a", None) == Choice()
    assert resolve("gate", [A, B], "m:z", None) == Choice("m:a", "label")


def test_a_channel_another_role_holds_is_not_offered_again():
    assert resolve("gate", [A, B], None, None, taken=["m:a"]) == Choice()


def test_roles_of_an_experiment_resolve_on_the_real_drivers():
    found = all_plugins()
    entry = next(
        e
        for p in found
        for e in p.entries
        if e.kind == "experiment" and f"{p.name}:{e.ref}" == EXPERIMENT
    )
    smu = Instrument(
        "smu1",
        "sim-source-meter",
        "SIM::1",
        {},
        {},
        wired_to={"a": "gate", "b": "other"},
    )
    chosen = resolve_roles(entry.spec.roles, {"smu1": smu}, found, {}, {})
    assert chosen["gate"] == Choice("smu1:a", "label")
    assert chosen["drain"] == Choice()  # no label, no choice saved, no last choice
    chosen = resolve_roles(
        entry.spec.roles, {"smu1": smu}, found, {"drain": "smu1:c"}, {"gate": "smu1:b"}
    )
    assert chosen["drain"] == Choice("smu1:c", "saved")
    assert chosen["gate"] == Choice(
        "smu1:a", "label"
    )  # the label beats the last choice
    assert [c.channel for c in fitting({"smu1": smu}, found, "SourceMeter")] == [
        "smu1:a",
        "smu1:b",
        "smu1:c",
    ]
    # each candidate carries the ways its kind may end
    assert {c.at_end for c in fitting({"smu1": smu}, found, "SourceMeter")} == {
        ("zero", "keep")
    }


# choosing saves in both places


def test_choosing_saves_in_the_project_and_in_the_users_settings(tmp_path):
    datafolder = DataFolder(tmp_path / "data")
    datafolder.create_user("Giulio")
    user = datafolder.user("Giulio")
    path = datafolder.connections_path(user, "FETs")
    choose(path, EXPERIMENT, "gate", "smu1:a")
    choose(path, EXPERIMENT, "sources", ["m:a", "m:b"])
    datafolder.save_settings(
        user, remember(user.settings, EXPERIMENT, "gate", "smu1:a")
    )
    assert load_connections(path) == {
        EXPERIMENT: {"gate": "smu1:a", "sources": ["m:a", "m:b"]}
    }
    assert datafolder.user("Giulio").settings.last_channels == {
        EXPERIMENT: {"gate": "smu1:a"}
    }
    choose(path, EXPERIMENT, "gate", None)  # cleared
    assert load_connections(path) == {EXPERIMENT: {"sources": ["m:a", "m:b"]}}


def test_a_new_project_starts_from_the_users_last_choice(tmp_path):
    settings = remember(UserSettings("Giulio"), EXPERIMENT, "probe", "m:b")
    last = settings.last_channels[EXPERIMENT]["probe"]
    assert resolve("probe", [A, B], None, last) == Choice("m:b", "last")


def test_a_connections_file_refusal_names_the_file(tmp_path):
    path = tmp_path / "connections.toml"
    for body in ("format = 2\n", "format = 1\n[experiments.x]\ngate = 1\n"):
        path.write_text(body, encoding="utf-8")
        with pytest.raises(InstrumentsError) as error:
            load_connections(path)
        assert str(path) in str(error.value)
    assert load_connections(tmp_path / "none.toml") == {}


# a project that still has its old bench.toml


def test_an_old_instruments_toml_gives_a_one_time_note_and_stays_untouched(tmp_path):
    project = tmp_path / "FETs"
    project.mkdir()
    old = project / "bench.toml"
    old.write_text('format = 2\n[roles.gate]\nchannel = "smu1:a"\n', encoding="utf-8")
    before = old.read_bytes()
    connections = project / "connections.toml"
    assert take_older_roles_note(project, connections, "bench.toml") is True
    assert take_older_roles_note(project, connections, "bench.toml") is False
    assert old.read_bytes() == before
    assert load_connections(connections) == {}  # opens normally, nothing chosen
    choose(connections, EXPERIMENT, "gate", "smu1:a")
    assert take_older_roles_note(project, connections, "bench.toml") is False
    assert old.read_bytes() == before


def test_a_project_without_an_old_instruments_toml_has_no_note(tmp_path):
    assert (
        take_older_roles_note(tmp_path, tmp_path / "connections.toml", "bench.toml")
        is False
    )
    assert not (tmp_path / "connections.toml").exists()
