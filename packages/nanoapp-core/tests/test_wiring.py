"""The project's connections: which channel plays each role of each experiment."""

from __future__ import annotations

import subprocess
import sys
import threading

import pytest

from core_support.live import all_plugins
from nanoapp_core import wiring
from nanoapp_core.instrument_files import InstrumentsError, Instrument
from nanoapp_core.datafolder import DataFolder
from nanoapp_core.settings import UserSettings
from nanoapp_core.plugins import RoleSpec
from nanoapp_core.wiring import (
    Candidate,
    Choice,
    fitting,
    load_connections,
    remember,
    resolve,
    resolve_picks,
    save,
    saved_lists,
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

    def candidates(kind):
        return fitting({"smu1": smu}, found, kind)

    chosen = resolve_picks(entry.spec.roles, candidates, str, {}, {})
    assert chosen["gate"] == Choice("smu1:a", "label")
    assert chosen["drain"] == Choice()  # no label, no choice saved, no last choice
    chosen = resolve_picks(
        entry.spec.roles, candidates, str, {"drain": "smu1:c"}, {"gate": "smu1:b"}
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
    save(path, "other:exp", {"probe": "m:c"})
    save(path, EXPERIMENT, {"gate": "smu1:a", "sources": ["m:a", "m:b"]})
    datafolder.save_settings(
        user, remember(user.settings, EXPERIMENT, {"gate": "smu1:a"})
    )
    assert load_connections(path) == {
        "other:exp": {"probe": "m:c"},
        EXPERIMENT: {"gate": "smu1:a", "sources": ["m:a", "m:b"]},
    }
    assert datafolder.user("Giulio").settings.last_channels == {
        EXPERIMENT: {"gate": "smu1:a"}
    }
    # the whole table is replaced, and a role left empty is written so
    save(path, EXPERIMENT, {"gate": "", "sources": []})
    assert load_connections(path)[EXPERIMENT] == {"gate": "", "sources": []}
    assert load_connections(path)["other:exp"] == {"probe": "m:c"}


def test_two_saves_at_once_lose_neither_table(tmp_path, monkeypatch):
    """Two apps confirming at the same moment: the second reads what the first wrote."""
    path = tmp_path / "connections.toml"
    write, writing, second_done = (
        wiring._write_text,
        threading.Event(),
        threading.Event(),
    )

    def slow(target, text):
        if not writing.is_set():
            writing.set()
            second_done.wait(0.1)  # without a lock the other saves in here
        write(target, text)

    monkeypatch.setattr(wiring, "_write_text", slow)
    first = threading.Thread(target=save, args=(path, "one:exp", {"gate": "m:a"}))
    first.start()
    assert writing.wait(5)
    save(path, "two:exp", {"gate": "m:b"})
    second_done.set()
    first.join(5)
    assert load_connections(path) == {
        "one:exp": {"gate": "m:a"},
        "two:exp": {"gate": "m:b"},
    }


def test_a_role_saved_empty_takes_no_label_or_last_choice():
    roles = (RoleSpec("gate", "SourceMeter"),)
    saved, last = {"gate": ""}, {"gate": "m:b"}
    found = resolve_picks(roles, lambda kind: [A, B], lambda text: text, saved, last)
    assert found == {"gate": Choice(None, "saved")}


def test_a_file_that_cannot_be_looked_at_is_not_written_over(tmp_path, monkeypatch):
    path = tmp_path / "connections.toml"
    save(path, EXPERIMENT, {"gate": "m:a"})

    def denied(self, **kwargs):
        raise PermissionError(13, "Permission denied", str(self))

    monkeypatch.setattr(type(path), "stat", denied)
    monkeypatch.setattr(type(path), "read_bytes", denied)
    with pytest.raises(InstrumentsError):
        save(path, EXPERIMENT, {"gate": "m:b"})


def test_a_new_project_starts_from_the_users_last_choice(tmp_path):
    settings = remember(UserSettings("Giulio"), EXPERIMENT, {"probe": "m:b"})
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
    path.write_text("format = 1\nolder_roles_noted = true\n", encoding="utf-8")
    assert load_connections(path) == {}


GATE_DRAIN = [RoleSpec("gate", "SourceMeter"), RoleSpec("drain", "SourceMeter")]


@pytest.mark.parametrize("last", [{"gate": "m:a"}, {}])  # by last used, by label
def test_a_saved_channel_is_not_suggested_to_an_earlier_role(last):
    fits = [Candidate("m:a", "gate"), Candidate("m:b")]
    chosen = resolve_picks(
        GATE_DRAIN, lambda kind: fits, str, {"drain": "m:a"}, dict(last)
    )
    assert chosen == {"gate": Choice(), "drain": Choice("m:a", "saved")}


def test_two_roles_saved_on_one_channel_keep_the_first():
    saved = {"gate": "m:a", "drain": "m:a"}
    chosen = resolve_picks(GATE_DRAIN, lambda kind: [A, B], str, saved, {})
    assert chosen["gate"] == Choice("m:a", "saved")
    assert chosen["drain"] == Choice("m:b", "label")


def test_a_saved_lists_channel_is_not_suggested_and_goes_by_its_current_name():
    roles = [*GATE_DRAIN, RoleSpec("aux", "SourceMeter", shape="list")]

    def current(text):
        return text.replace("old:", "m:")

    saved = {"aux": ["old:a"]}
    assert saved_lists(roles, current, saved) == {"aux": ["m:a"]}
    chosen = resolve_picks(roles, lambda kind: [A, C], current, saved, {"gate": "m:a"})
    assert chosen["gate"] == Choice()


@pytest.mark.parametrize(
    ("saved", "channel"), [([], None), ([""], None), (["m:b"], "m:b")]
)
def test_a_list_on_a_single_role_is_read_as_the_one_text_would_be(saved, channel):
    """One rule for `""`, `[]` and a one-item list, in the app and the command line."""
    roles = [RoleSpec("gate", "smu")]
    found = resolve_picks(
        roles, lambda kind: [A, B], str, {"gate": saved}, {"gate": "m:a"}
    )
    assert (found["gate"].channel, found["gate"].how) == (channel, "saved")


@pytest.mark.parametrize("order", [1, -1])
def test_a_table_naming_an_instrument_and_one_of_its_channels_is_refused(order):
    """A whole instrument for one role and its channel for another is one channel used twice,
    as the app and `--pick` have it."""
    smu = Instrument("smu1", "sim-source-meter", "SIM::1", {}, {})
    roles = [RoleSpec("gate", "SourceMeter"), RoleSpec("probe", "Raw")][::order]
    table = {"gate": "smu1:a", "probe": "smu1"}
    with pytest.raises(ValueError, match="already") as caught:
        made_on = {"smu1": [smu.driver, smu.address]}
        wiring.from_table(roles, {"smu1": smu}, all_plugins(), table, made_on=made_on)
    assert f"'{roles[1].name}'" in str(caught.value)
    assert f"--pick {roles[1].name}=" in str(caught.value)


@pytest.mark.parametrize("module", ["wiring", "formcheck"])
def test_the_module_can_be_the_first_one_imported(module):
    subprocess.run([sys.executable, "-c", f"import nanoapp_core.{module}"], check=True)


@pytest.mark.parametrize(
    "damaged", ['confirmed_on = "no"\n', '[confirmed_on."p:x"]\nsmu1 = "no"\n']
)
def test_a_damaged_record_confirms_nothing_and_is_written_anew(tmp_path, damaged):
    path = tmp_path / "connections.toml"
    path.write_text("format = 1\n" + damaged, "utf-8")
    assert wiring.load_made_on(path) == {}
    wiring.save(
        path, "p:x", {"gate": "smu1:a"}, {"smu1": Instrument("smu1", "d", "a", {}, {})}
    )
    assert wiring.load_made_on(path) == {"p:x": {"smu1": ["d", "a"]}}


def test_the_record_speaks_of_the_names_it_vouches_for(tmp_path):
    """Saved under an old name, its record is kept under that text, and what a request carries
    under the text of its own channels."""
    smu = Instrument("smu1", "sim:smu", "SIM::1", {}, {}, aliases=("rack",))
    now, path = {"smu1": smu}, tmp_path / "connections.toml"
    save(path, "a:b", {"gate": "rack:a"}, now)
    made_on = wiring.load_made_on(path)["a:b"]
    assert made_on == {"rack": ["sim:smu", "SIM::1"]}
    assert wiring.vouched(["smu1:a", "smu9:a"], made_on, now) == {
        "smu1": ("sim:smu", "SIM::1")
    }
