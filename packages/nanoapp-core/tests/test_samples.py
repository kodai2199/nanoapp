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


def test_nothing_is_remembered_before_anything_is_saved(user):
    assert samples.remembered(user, "chip 4") == {}
    assert samples.last_mapping(user, "exp", "ana") == {}
    assert samples.last_used(user, "exp") == []
    assert not (user / "samples.json").exists()  # reading writes nothing


def test_sample_fields_round_trip_and_merge(user):
    samples.remember(user, "chip 4", {"channel_length": 2e-5, "channel_width": 1e-4})
    samples.remember(user, "chip 4", {"channel_length": 3e-5})
    samples.remember(user, "chip 5", {"channel_length": 1e-6})
    assert samples.remembered(user, "chip 4") == {
        "channel_length": 3e-5,
        "channel_width": 1e-4,
    }
    assert samples.remembered(user, "chip 5") == {"channel_length": 1e-6}
    assert samples.remembered(user, "chip 6") == {}
    data = json.loads((user / "samples.json").read_text(encoding="utf-8"))
    assert data["samples"]["chip 4"]["channel_length"] == 3e-5


def test_a_value_of_none_forgets_the_field(user):
    samples.remember(user, "chip 4", {"a": 1.0, "b": 2.0})
    samples.remember(user, "chip 4", {"a": None})
    assert samples.remembered(user, "chip 4") == {"b": 2.0}
    samples.remember(user, "chip 4", {"b": None})
    assert samples.remembered(user, "chip 4") == {}


def test_a_run_without_a_sample_remembers_nothing(user):
    samples.remember(user, "", {"a": 1.0})
    assert samples.remembered(user, "") == {}
    assert not (user / "samples.json").exists()


def test_remembering_what_is_already_kept_does_not_write(user, monkeypatch):
    samples.remember(user, "chip 4", {"a": 1.0})
    monkeypatch.setattr(samples, "write_json", lambda *a: pytest.fail("written"))
    samples.remember(user, "chip 4", {"a": 1.0})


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


def test_sample_fields_and_column_choices_live_in_one_file_under_separate_keys(user):
    samples.remember(user, "s", {"f": 1.0})
    samples.remember_mapping(user, "e", "a", {"i": "c"})
    data = json.loads((user / "samples.json").read_text(encoding="utf-8"))
    assert set(data) == {"format", "samples", "mappings"}
    assert samples.remembered(user, "s") == {"f": 1.0}
    assert samples.last_mapping(user, "e", "a") == {"i": "c"}


def test_the_write_is_atomic_and_leaves_no_temporary_file(user, monkeypatch):
    samples.remember(user, "s", {"f": 1.0})
    before = (user / "samples.json").read_bytes()

    def broken(source, target):
        raise OSError("disk full")

    monkeypatch.setattr(record.os, "replace", broken)
    with pytest.raises(OSError):
        samples.remember(user, "s", {"f": 2.0})
    monkeypatch.undo()
    assert (user / "samples.json").read_bytes() == before
    assert [p.name for p in user.iterdir()] == ["samples.json"]


def test_a_damaged_file_reads_as_empty_and_is_kept_aside_when_written_over(user):
    (user / "samples.json").write_text("{not json", encoding="utf-8")
    assert samples.remembered(user, "s") == {}
    samples.remember(user, "s", {"f": 1.0})
    assert samples.remembered(user, "s") == {"f": 1.0}
    assert (user / "samples.json.damaged").read_text(encoding="utf-8") == "{not json"


def test_a_file_that_is_not_an_object_is_damaged_too(user):
    (user / "samples.json").write_text("[1, 2]", encoding="utf-8")
    assert samples.last_used(user, "e") == []
    samples.remember_mapping(user, "e", "a", {"i": "c"})
    assert (user / "samples.json.damaged").exists()


def test_only_the_user_folder_is_touched_never_the_home(user, monkeypatch):
    def no_home():
        raise AssertionError("the home folder was asked for")

    monkeypatch.setattr(Path, "home", no_home)
    samples.remember(user, "s", {"f": 1.0})
    samples.remember_mapping(user, "e", "a", {"i": "c"})
    assert samples.remembered(user, "s") == {"f": 1.0}


def test_an_earlier_damaged_copy_is_never_overwritten(user):
    path = user / "samples.json"
    for n, text in enumerate(["{first", "{second", "[3]"]):
        path.write_text(text, encoding="utf-8")
        samples.remember(user, "s", {"f": float(n)})
    kept = {p.name: p.read_text(encoding="utf-8") for p in user.glob("*.damaged*")}
    assert kept == {
        "samples.json.damaged": "{first",
        "samples.json.damaged.1": "{second",
        "samples.json.damaged.2": "[3]",
    }
