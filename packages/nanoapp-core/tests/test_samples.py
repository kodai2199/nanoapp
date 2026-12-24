"""M8 4a: what a user's analyses remember, in samples.json beside the projects."""

import json
from pathlib import Path

import pytest

from nanoapp_core import record, samples


@pytest.fixture
def user(tmp_path: Path) -> Path:
    folder = tmp_path / "data" / "giulio"
    folder.mkdir(parents=True)
    return folder


UNITS = {
    "channel_length": "m",
    "channel_width": "m",
    "a": None,
    "b": "V",
    "f": None,
}


def test_nothing_is_remembered_before_anything_is_saved(user):
    assert samples.remembered(user, "chip 4", UNITS) == {}
    assert samples.last_mapping(user, "exp", "ana") == {}
    assert samples.last_used(user, "exp") == []
    assert not (user / "samples.json").exists()  # reading writes nothing


def test_sample_fields_round_trip_and_merge(user):
    samples.remember(
        user, "chip 4", {"channel_length": 2e-5, "channel_width": 1e-4}, UNITS
    )
    samples.remember(user, "chip 4", {"channel_length": 3e-5}, UNITS)
    samples.remember(user, "chip 5", {"channel_length": 1e-6}, UNITS)
    assert samples.remembered(user, "chip 4", UNITS) == {
        "channel_length": 3e-5,
        "channel_width": 1e-4,
    }
    assert samples.remembered(user, "chip 5", UNITS) == {"channel_length": 1e-6}
    assert samples.remembered(user, "chip 6", UNITS) == {}
    data = json.loads((user / "samples.json").read_text(encoding="utf-8"))
    assert data["samples"]["chip 4"]["channel_length [m]"] == 3e-5


def test_a_value_of_none_forgets_the_field(user):
    samples.remember(user, "chip 4", {"a": 1.0, "b": 2.0}, UNITS)
    samples.remember(user, "chip 4", {"a": None}, UNITS)
    assert samples.remembered(user, "chip 4", UNITS) == {"b": 2.0}
    samples.remember(user, "chip 4", {"b": None}, UNITS)
    assert samples.remembered(user, "chip 4", UNITS) == {}


def test_a_run_without_a_sample_remembers_nothing(user):
    samples.remember(user, "", {"a": 1.0}, UNITS)
    assert samples.remembered(user, "", UNITS) == {}
    assert not (user / "samples.json").exists()


def test_column_choices_are_kept_per_experiment_and_analysis(user):
    samples.remember_mapping(user, "exp1", "ana1", {"vg": "gate"})
    samples.remember_mapping(user, "exp1", "ana2", {"x": "y"})
    samples.remember_mapping(user, "exp2", "ana1", {"vg": "other"})
    assert samples.last_mapping(user, "exp1", "ana1") == {"vg": "gate"}
    assert samples.last_mapping(user, "exp2", "ana1") == {"vg": "other"}
    assert samples.last_mapping(user, "exp1", "none") == {}
    samples.remember_mapping(
        user, "exp1", "ana1", {"vg": "vg2"}
    )  # replaced, not merged
    assert samples.last_mapping(user, "exp1", "ana1") == {"vg": "vg2"}


def test_the_analyses_of_an_experiment_come_back_most_recent_first(user):
    for ref in ("a", "b", "c"):
        samples.remember_mapping(user, "exp", ref, {})
    samples.remember_mapping(user, "exp", "a", {})  # used again
    assert samples.last_used(user, "exp") == ["a", "c", "b"]
    assert list(samples.mappings(user, "exp")) == ["a", "c", "b"]


def test_the_write_is_atomic_and_leaves_no_temporary_file(user, monkeypatch):
    samples.remember(user, "s", {"f": 1.0}, UNITS)
    before = (user / "samples.json").read_bytes()

    def broken(source, target):
        raise OSError("disk full")

    monkeypatch.setattr(record.os, "replace", broken)
    with pytest.raises(OSError):
        samples.remember(user, "s", {"f": 2.0}, UNITS)
    monkeypatch.undo()
    assert (user / "samples.json").read_bytes() == before
    assert [p.name for p in user.iterdir()] == ["samples.json"]


def test_only_the_user_folder_is_touched_never_the_home(user, monkeypatch):
    def no_home():
        raise AssertionError("the home folder was asked for")

    monkeypatch.setattr(Path, "home", no_home)
    samples.remember(user, "s", {"f": 1.0}, UNITS)
    samples.remember_mapping(user, "e", "a", {"i": "c"})
    assert samples.remembered(user, "s", UNITS) == {"f": 1.0}


@pytest.mark.parametrize(
    "text", ["{not json", "[1, 2]", '{"format": 2, "samples": {}}']
)
def test_a_damaged_file_reads_as_empty_and_is_kept_aside_when_written_over(user, text):
    (user / "samples.json").write_text(text, encoding="utf-8")
    assert (
        samples.remembered(user, "s", UNITS) == {}
        and samples.last_used(user, "e") == []
    )
    samples.remember(user, "s", {"f": 1.0}, UNITS)
    assert samples.remembered(user, "s", UNITS) == {"f": 1.0}
    assert (user / "samples.json.damaged").read_text(encoding="utf-8") == text


def test_a_number_is_never_read_in_another_unit(user):
    samples.remember(user, "chip 4", {"length": 20.0}, {"length": "um"})
    assert samples.remembered(user, "chip 4", {"length": "m"}) == {}
    # two analyses that call it the same each find their own
    samples.remember(user, "chip 4", {"length": 3e-5}, {"length": "m"})
    assert samples.remembered(user, "chip 4", {"length": "um"}) == {"length": 20.0}
    assert samples.remembered(user, "chip 4", {"length": "m"}) == {"length": 3e-5}
