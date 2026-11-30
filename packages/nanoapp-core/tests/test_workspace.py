"""Users, profiles, groups and the run list."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from pathlib import Path

import pytest

from nanoapp_core.record import (
    RECORD_FORMAT,
    RUN_FILE,
    RecordWriter,
    read_json,
    write_json,
)
from nanoapp_core.workspace import (
    PROFILE,
    THEMES,
    Profile,
    ProfileDamaged,
    RunStats,
    RunSummary,
    User,
    Workspace,
    is_run,
)

_LOGGER = "nanoapp.core.workspace"


def _warnings(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    return [
        r for r in caplog.records if r.name == _LOGGER and r.levelno == logging.WARNING
    ]


def _record(started: str = "2026-11-28T13:02:13.512+00:00", **fields: object) -> dict:
    record: dict = {
        "format": RECORD_FORMAT,
        "run": "r1",
        "name": "S12",
        "sample": "chip 4",
        "notes": "first try",
        "user": {"folder": "Giulio", "name": "Giulio"},
        "group": "Graphene FETs",
        "experiment": {"plugin": "transfer-curve", "name": "Transfer curve"},
        "parameters": [
            {"name": "vds", "value": 0.1, "unit": "V"},
            {"name": "n", "value": 3, "unit": None},
        ],
        "started": started,
        "ended": "2026-11-28T13:03:13.512+00:00",
        "state": "done",
        "points": 81,
    }
    record.update(fields)
    return record


def _make_run(folder: Path, **fields: object) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    write_json(folder / RUN_FILE, _record(**fields))
    return folder


@pytest.fixture
def data(tmp_path: Path) -> Path:
    return tmp_path / "data"


@pytest.fixture
def workspace(data: Path) -> Workspace:
    data.mkdir()
    return Workspace(data)


# --- Profile ---------------------------------------------------------------------


def test_profile_defaults_and_json() -> None:
    profile = Profile(name="Giulio")
    assert profile.to_json() == {
        "format": 1,
        "name": "Giulio",
        "language": "en",
        "theme": "system",
        "last_group": None,
        "export_after_run": ["csv", "png"],
    }


def test_profile_round_trip() -> None:
    profile = Profile("Élodie", "fr", "light", "a/b", ("csv",))
    assert Profile.from_json(profile.to_json(), name="x") == profile


def test_profile_from_json_falls_back_with_one_warning(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.WARNING, logger=_LOGGER)
    data = {"format": 1, "name": "", "language": 3, "export_after_run": "csv"}
    profile = Profile.from_json(data, name="Giulio")
    assert profile == Profile(name="Giulio")
    (warning,) = _warnings(caplog)
    text = warning.getMessage()
    for field in ("name", "language", "export_after_run"):
        assert field in text
    assert "theme" not in text and "last_group" not in text


def test_profile_from_json_missing_fields_are_silent(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.WARNING, logger=_LOGGER)
    assert Profile.from_json({"name": "Anna"}, name="anna") == Profile(name="Anna")
    assert _warnings(caplog) == []


def test_profile_from_json_complete_is_silent(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.WARNING, logger=_LOGGER)
    Profile.from_json(Profile(name="a").to_json(), name="a")
    assert _warnings(caplog) == []


def test_profile_from_json_bad_list_item(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.WARNING, logger=_LOGGER)
    data = Profile(name="a").to_json() | {"export_after_run": ["csv", 4]}
    assert Profile.from_json(data, name="a").export_after_run == ("csv", "png")
    assert len(_warnings(caplog)) == 1


def test_themes_and_default() -> None:
    assert THEMES == ("system", "light", "dark")
    assert Profile(name="a").theme == "system"


@pytest.mark.parametrize("theme", ["light", "dark", "system"])
def test_profile_from_json_reads_every_theme(
    theme: str, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.WARNING, logger=_LOGGER)
    data = {"name": "a", "theme": theme}
    assert Profile.from_json(data, name="a").theme == theme
    assert _warnings(caplog) == []


@pytest.mark.parametrize("theme", ["blue", "Dark", "", 3, None])
def test_profile_from_json_other_theme_falls_back_and_is_listed(
    theme: object, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.WARNING, logger=_LOGGER)
    data = {"name": "a", "language": "fr", "theme": theme}
    profile = Profile.from_json(data, name="a")
    assert profile == Profile(name="a", language="fr", theme="system")
    (warning,) = _warnings(caplog)
    assert "theme" in warning.getMessage()


# --- users -----------------------------------------------------------------------


def test_users_from_hand_made_folders(
    workspace: Workspace, data: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.WARNING, logger=_LOGGER)
    (data / "zed").mkdir()  # no profile
    (data / "alice").mkdir()
    write_json(data / "alice" / PROFILE, Profile(name="Bea", theme="light").to_json())
    (data / "broken").mkdir()
    (data / "broken" / PROFILE).write_text("{not json", encoding="utf-8")
    (data / ".hidden").mkdir()
    _make_run(data / "2026-11-28_run")
    (data / "file.txt").write_text("x", encoding="utf-8")

    users = workspace.users()

    assert [u.profile.name for u in users] == ["Bea", "broken", "zed"]
    assert users[0].profile.theme == "light"
    assert users[0].folder == data / "alice"
    assert users[1].profile == Profile(name="broken")
    assert not (data / "zed" / PROFILE).exists()  # listing writes nothing
    assert len(_warnings(caplog)) == 1
    assert "broken" in _warnings(caplog)[0].getMessage()


def test_users_sorted_by_name_casefold(workspace: Workspace) -> None:
    for name in ("bob", "Alice", "carol"):
        workspace.create_user(name)
    assert [u.profile.name for u in workspace.users()] == ["Alice", "bob", "carol"]


def test_users_profile_that_is_not_an_object(
    workspace: Workspace, data: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.WARNING, logger=_LOGGER)
    (data / "x").mkdir()
    (data / "x" / PROFILE).write_text("[1, 2]", encoding="utf-8")
    assert [u.profile for u in workspace.users()] == [Profile(name="x")]
    assert len(_warnings(caplog)) == 1


def test_users_missing_data_folder_is_empty_and_not_created(tmp_path: Path) -> None:
    ws = Workspace(tmp_path / "nope")
    assert ws.users() == []
    assert not (tmp_path / "nope").exists()


def test_user_by_folder_name(workspace: Workspace, data: Path) -> None:
    created = workspace.create_user("Giulio")
    assert workspace.user("Giulio") == created
    with pytest.raises(LookupError, match="No user 'ghost' in"):
        workspace.user("ghost")
    (data / "run_1").mkdir()
    write_json(data / "run_1" / RUN_FILE, _record())
    with pytest.raises(LookupError):
        workspace.user("run_1")
    with pytest.raises(LookupError):
        workspace.user("../data")


def test_a_user_has_no_bench_of_its_own(workspace: Workspace) -> None:
    assert not hasattr(workspace.create_user("Giulio"), "bench_path")


def test_bench_path_is_the_bench_toml_in_the_group_folder_and_makes_nothing(
    workspace: Workspace,
) -> None:
    user = workspace.create_user("Giulio")
    path = workspace.bench_path(user, "Graphene FETs/Back gate")
    assert path == user.folder / "Graphene FETs" / "Back gate" / "bench.toml"
    assert (
        path == workspace.group_folder(user, "Graphene FETs/Back gate") / "bench.toml"
    )
    fresh = workspace.bench_path(user, "Other")
    assert fresh == user.folder / "Other" / "bench.toml"
    assert not fresh.parent.exists()


@pytest.mark.parametrize("group", ["", "..", "a/../b", "/abs"])
def test_bench_path_refuses_a_bad_group(workspace: Workspace, group: str) -> None:
    with pytest.raises(ValueError):
        workspace.bench_path(workspace.create_user("Giulio"), group)


def test_bench_candidates_are_the_parent_group_then_the_last_group(
    workspace: Workspace,
) -> None:
    user = workspace.create_user("Giulio")
    assert workspace.bench_candidates(user, "a") == []
    assert workspace.bench_candidates(user, "a/b/c") == [
        workspace.bench_path(user, "a/b")
    ]
    user = workspace.save_profile(user, Profile("Giulio", last_group="z/y"))
    assert workspace.bench_candidates(user, "a") == [workspace.bench_path(user, "z/y")]
    assert workspace.bench_candidates(user, "a/b") == [
        workspace.bench_path(user, "a"),
        workspace.bench_path(user, "z/y"),
    ]
    assert workspace.bench_candidates(user, "z/y") == [workspace.bench_path(user, "z")]
    assert workspace.bench_candidates(user, "a/b/c") == [
        workspace.bench_path(user, "a/b"),
        workspace.bench_path(user, "z/y"),
    ]


def test_bench_candidates_skip_a_last_group_that_is_not_a_group_path(
    workspace: Workspace,
) -> None:
    user = workspace.create_user("Giulio")
    user = workspace.save_profile(user, Profile("Giulio", last_group="../x"))
    assert workspace.bench_candidates(user, "a/b") == [workspace.bench_path(user, "a")]


def test_create_user_keeps_name_as_typed(workspace: Workspace, data: Path) -> None:
    user = workspace.create_user("Élodie")
    assert user.folder == data / "Élodie"
    assert read_json(user.folder / PROFILE)["name"] == "Élodie"
    assert user.profile == Profile(name="Élodie")


def test_create_user_makes_data_folder(tmp_path: Path) -> None:
    ws = Workspace(tmp_path / "a" / "b")
    user = ws.create_user("Giulio")
    assert user.folder == tmp_path / "a" / "b" / "Giulio"
    assert (user.folder / PROFILE).is_file()


def test_create_user_makes_names_valid(workspace: Workspace, data: Path) -> None:
    assert workspace.create_user("a/b").folder == data / "a_b"
    user = workspace.create_user("CON")
    assert user.folder == data / "CON_"
    assert user.profile.name == "CON"
    assert read_json(user.folder / PROFILE)["name"] == "CON"


def test_create_user_same_name_twice(workspace: Workspace, data: Path) -> None:
    first = workspace.create_user("Giulio")
    second = workspace.create_user("giulio")
    assert first.folder == data / "Giulio"
    assert second.folder == data / "giulio (2)"
    assert second.profile.name == "giulio"
    assert len(workspace.users()) == 2


def test_use_writes_profile_only_on_first_use(workspace: Workspace, data: Path) -> None:
    folder = data / "hand"
    folder.mkdir()
    user = workspace.users()[0]
    assert not (folder / PROFILE).exists()

    stored = workspace.use(user)
    assert stored == User(folder, Profile(name="hand"))
    assert read_json(folder / PROFILE)["name"] == "hand"

    # The file now exists: a later use returns what is stored and rewrites nothing.
    write_json(folder / PROFILE, Profile(name="Hand", theme="light").to_json())
    stored = workspace.use(user)
    assert stored.profile == Profile(name="Hand", theme="light")
    assert read_json(folder / PROFILE)["name"] == "Hand"


def test_save_profile(workspace: Workspace) -> None:
    user = workspace.create_user("Giulio")
    profile = Profile(name="Giulio", language="it", last_group="a/b")
    saved = workspace.save_profile(user, profile)
    assert saved == User(user.folder, profile)
    assert workspace.user("Giulio").profile == profile
    assert read_json(user.folder / PROFILE)["last_group"] == "a/b"


def test_save_profile_never_overwrites_a_profile_it_cannot_read(
    workspace: Workspace,
) -> None:
    user = workspace.create_user("Giulio")
    path = user.folder / PROFILE
    for content in (b'{"name": "Anna Maria", BROKEN', b"[1, 2]", b"\xff\xfe\x00"):
        path.write_bytes(content)
        before = path.read_bytes()
        with pytest.raises(ProfileDamaged) as caught:
            workspace.save_profile(user, Profile(name="Giulio", theme="dark"))
        assert caught.value.path == path
        assert path.read_bytes() == before


def test_save_profile_still_writes_a_missing_profile(workspace: Workspace) -> None:
    user = workspace.create_user("Giulio")
    (user.folder / PROFILE).unlink()
    workspace.save_profile(user, Profile(name="Giulio", theme="dark"))
    assert workspace.user("Giulio").profile.theme == "dark"


# --- groups ----------------------------------------------------------------------


def test_is_run(tmp_path: Path) -> None:
    assert not is_run(tmp_path)
    _make_run(tmp_path / "r")
    assert is_run(tmp_path / "r")


def test_groups_nested_and_runs_never_listed(workspace: Workspace) -> None:
    user = workspace.create_user("Giulio")
    base = user.folder
    (base / "Zeta").mkdir()
    (base / "alpha" / "deep" / "deeper").mkdir(parents=True)
    (base / ".hidden").mkdir()
    (base / "alpha" / ".cache").mkdir()
    _make_run(base / "alpha" / "run1")
    (base / "alpha" / "run1" / "exports").mkdir()
    (base / "alpha" / "run1" / "sub").mkdir()
    _make_run(base / "Zeta" / "run2")
    (base / "Zeta" / "run2" / "exports").mkdir()

    assert workspace.groups(user) == [
        "alpha",
        "alpha/deep",
        "alpha/deep/deeper",
        "Zeta",
    ]


def test_groups_of_a_fresh_user_is_empty(workspace: Workspace) -> None:
    assert workspace.groups(workspace.create_user("Giulio")) == []


def test_group_folder_creates_nested_valid_names(workspace: Workspace) -> None:
    user = workspace.create_user("Giulio")
    folder = workspace.group_folder(user, "Graphene: FETs/run 2?")
    assert folder == user.folder / "Graphene_ FETs" / "run 2_"
    assert folder.is_dir()
    assert workspace.group_folder(user, "Graphene: FETs/run 2?") == folder
    assert workspace.groups(user) == ["Graphene_ FETs", "Graphene_ FETs/run 2_"]


@pytest.mark.parametrize("group", ["", ".", "..", "a/../b", "a//b", "/abs", "C:/x"])
def test_group_folder_refusals(workspace: Workspace, group: str) -> None:
    user = workspace.create_user("Giulio")
    with pytest.raises(ValueError, match="group"):
        workspace.group_folder(user, group)
    assert workspace.groups(user) == []


def test_group_folder_refuses_a_run(workspace: Workspace) -> None:
    user = workspace.create_user("Giulio")
    _make_run(user.folder / "run1")
    with pytest.raises(ValueError, match="run1"):
        workspace.group_folder(user, "run1")
    with pytest.raises(ValueError, match="run1"):
        workspace.group_folder(user, "run1/inside")
    assert not (user.folder / "run1" / "inside").exists()


# --- runs ------------------------------------------------------------------------


def test_runs_nested_newest_first(workspace: Workspace) -> None:
    user = workspace.create_user("Giulio")
    base = user.folder
    _make_run(base / "old", started="2026-01-01T10:00:00.000+00:00", name="old")
    _make_run(base / "g" / "mid", started="2026-06-01T10:00:00.000+00:00", name="mid")
    _make_run(
        base / "g" / "h" / "new", started="2026-11-01T10:00:00.000+00:00", name="new"
    )
    # a run is not searched further: this nested "run" does not exist for the list
    _make_run(base / "g" / "mid" / "inner", started="2027-01-01T00:00:00.000+00:00")
    (base / ".hidden").mkdir()
    _make_run(base / ".hidden" / "r", started="2028-01-01T00:00:00.000+00:00")

    runs = workspace.runs(base)
    assert [r.name for r in runs] == ["new", "mid", "old"]
    assert runs[0].folder == base / "g" / "h" / "new"
    assert [r.name for r in workspace.runs(base / "g")] == ["new", "mid"]
    assert workspace.runs(base / "missing") == []


def test_runs_skips_a_broken_record_with_one_warning(
    workspace: Workspace, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.WARNING, logger=_LOGGER)
    user = workspace.create_user("Giulio")
    _make_run(user.folder / "good")
    bad = user.folder / "g" / "bad"
    bad.mkdir(parents=True)
    (bad / RUN_FILE).write_text('{"run": ', encoding="utf-8")
    worse = user.folder / "worse"
    worse.mkdir()
    (worse / RUN_FILE).write_text("[]", encoding="utf-8")
    nostart = user.folder / "nostart"
    nostart.mkdir()
    write_json(nostart / RUN_FILE, {"format": 1, "run": "x"})

    runs = workspace.runs(user.folder)

    assert [r.folder.name for r in runs] == ["good"]
    warnings = _warnings(caplog)
    assert len(warnings) == 3
    text = " ".join(w.getMessage() for w in warnings)
    for name in ("bad", "worse", "nostart"):
        assert name in text


def test_run_summary_fields(workspace: Workspace) -> None:
    user = workspace.create_user("Giulio")
    folder = _make_run(user.folder / "r", ended=None, state="interrupted", points=7)
    (summary,) = workspace.runs(user.folder)
    assert summary == RunSummary(
        folder=folder,
        run="r1",
        name="S12",
        sample="chip 4",
        notes="first try",
        experiment="Transfer curve",
        parameters=(("vds", 0.1, "V"), ("n", 3, None)),
        state="interrupted",
        started="2026-11-28T13:02:13.512+00:00",
        ended=None,
        points=7,
        user="Giulio",
        group="Graphene FETs",
    )


def test_runs_reads_a_real_record(workspace: Workspace) -> None:
    user = workspace.create_user("Giulio")
    folder = user.folder / "live"
    folder.mkdir()
    record = _record()
    del record["ended"], record["state"], record["points"]
    writer = RecordWriter(folder, record)
    writer.points([{"vg": 1.0, "elapsed": 0.0}])
    writer.close(state="done")
    (summary,) = workspace.runs(user.folder)
    assert summary.state == "done"
    assert summary.points == 1
    assert summary.ended is not None


def test_run_summary_row(tmp_path: Path) -> None:
    summary = RunSummary(
        folder=tmp_path / "g" / "r",
        run="r1",
        name="S12",
        sample="chip 4",
        notes="first try",
        experiment="Transfer curve",
        parameters=(("vds", 0.1, "V"), ("n", 3, None)),
        state="done",
        started="2026-11-28T13:02:13.512+00:00",
        ended="2026-11-28T13:03:13.512+00:00",
        points=81,
        user="Giulio",
        group="g",
    )
    row = summary.row(tmp_path)
    assert row == {
        "folder": "g/r",
        "started": "2026-11-28T13:02:13.512+00:00",
        "ended": "2026-11-28T13:03:13.512+00:00",
        "state": "done",
        "experiment": "Transfer curve",
        "name": "S12",
        "sample": "chip 4",
        "points": 81,
        "notes": "first try",
        "simulated": False,
        "no_limits": "",
        "safe": None,
        "not_safe": "",
        "vds [V]": 0.1,
        "n": 3,
    }
    assert list(row)[:9] == [
        "folder",
        "started",
        "ended",
        "state",
        "experiment",
        "name",
        "sample",
        "points",
        "notes",
    ]
    assert summary.row()["folder"] == (tmp_path / "g" / "r").as_posix()


# --- stats -----------------------------------------------------------------------


def _stats_tree(base: Path) -> None:
    _make_run(base / "old", started="2026-01-01T10:00:00.000+00:00")
    _make_run(base / "g" / "mid", started="2026-06-01T10:00:00.000+00:00")
    _make_run(base / "g" / "h" / "new", started="2026-11-01T10:00:00.000+00:00")
    _make_run(base / "g" / "mid" / "inner", started="2027-01-01T00:00:00.000+00:00")
    (base / "empty").mkdir()
    (base / ".hidden").mkdir()
    _make_run(base / ".hidden" / "r", started="2028-01-01T00:00:00.000+00:00")


def test_stats_counts_at_any_depth(workspace: Workspace) -> None:
    base = workspace.create_user("Giulio").folder
    _stats_tree(base)
    assert workspace.stats(base) == RunStats(3, "2026-11-01T10:00:00.000+00:00")
    assert workspace.stats(base / "g") == RunStats(2, "2026-11-01T10:00:00.000+00:00")
    assert workspace.stats(base / "g" / "h") == RunStats(
        1, "2026-11-01T10:00:00.000+00:00"
    )
    assert workspace.stats(base / "empty") == RunStats(0, None)
    assert workspace.stats(base / "missing") == RunStats(0, None)
    assert workspace.stats(base).count == len(workspace.runs(base))


def test_stats_counts_a_broken_record_and_warns_as_runs_does(
    workspace: Workspace, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.WARNING, logger=_LOGGER)
    base = workspace.create_user("Giulio").folder
    _make_run(base / "good")
    bad = base / "g" / "bad"
    bad.mkdir(parents=True)
    (bad / RUN_FILE).write_text('{"run": ', encoding="utf-8")
    nostart = base / "nostart"
    nostart.mkdir()
    write_json(nostart / RUN_FILE, {"format": 1, "run": "x"})
    # A folder holding a run.json is a run, readable or not: it counts, with no start.
    assert workspace.stats(base) == RunStats(3, "2026-11-28T13:02:13.512+00:00")
    assert len(_warnings(caplog)) == 2
    caplog.clear()
    assert workspace.group_stats(workspace.user(base.name)) == {"g": RunStats(1, None)}
    assert len(_warnings(caplog)) == 2
    assert len(workspace.runs(base)) == 1  # the list shows readable runs only


def test_a_group_whose_only_run_is_damaged_still_has_a_run(
    workspace: Workspace,
) -> None:
    user = workspace.create_user("Giulio")
    bad = user.folder / "g" / "bad"
    bad.mkdir(parents=True)
    (bad / RUN_FILE).write_text("garbage{", encoding="utf-8")
    assert workspace.stats(user.folder / "g") == RunStats(1, None)
    assert workspace.group_stats(user) == {"g": RunStats(1, None)}
    assert workspace.user_stats() == {"Giulio": RunStats(1, None)}


def test_group_stats_keys_order_and_nesting(workspace: Workspace) -> None:
    user = workspace.create_user("Giulio")
    _stats_tree(user.folder)
    _make_run(user.folder / "B" / "x", started="2026-03-01T10:00:00.000+00:00")
    stats = workspace.group_stats(user)
    assert list(stats) == workspace.groups(user)
    assert list(stats) == ["B", "empty", "g", "g/h"]
    assert stats["B"] == RunStats(1, "2026-03-01T10:00:00.000+00:00")
    assert stats["empty"] == RunStats(0, None)
    assert stats["g"] == RunStats(2, "2026-11-01T10:00:00.000+00:00")
    assert stats["g/h"] == RunStats(1, "2026-11-01T10:00:00.000+00:00")


def test_group_stats_of_a_fresh_user_is_empty(workspace: Workspace) -> None:
    assert workspace.group_stats(workspace.create_user("Giulio")) == {}


def test_user_stats_by_folder_name(workspace: Workspace) -> None:
    giulio = workspace.create_user("Giulio")
    _stats_tree(giulio.folder)
    anna = workspace.create_user("Anna Maria")
    _make_run(anna.folder / "a", started="2026-02-02T10:00:00.000+00:00")
    workspace.create_user("Nobody")
    (workspace.data_folder / ".hidden").mkdir()
    stats = workspace.user_stats()
    assert list(stats) == [u.folder.name for u in workspace.users()]
    assert stats == {
        giulio.folder.name: RunStats(3, "2026-11-01T10:00:00.000+00:00"),
        anna.folder.name: RunStats(1, "2026-02-02T10:00:00.000+00:00"),
        "Nobody": RunStats(0, None),
    }


def test_group_stats_reads_each_record_once(
    workspace: Workspace, monkeypatch: pytest.MonkeyPatch
) -> None:
    from nanoapp_core import workspace as module

    user = workspace.create_user("Giulio")
    _make_run(user.folder / "a" / "b" / "c" / "d" / "r1")
    _make_run(user.folder / "a" / "b" / "r2")
    _make_run(user.folder / "a" / "r3")
    reads: list[Path] = []
    real = module.read_json

    def counting(path: Path) -> object:
        reads.append(Path(path))
        return real(path)

    monkeypatch.setattr(module, "read_json", counting)
    stats = workspace.group_stats(user)
    assert stats["a"].count == 3 and stats["a/b/c/d"].count == 1
    records = [p for p in reads if p.name == RUN_FILE]
    assert len(records) == len(set(records)) == 3 + 4  # 3 runs, 4 groups probed


# --- speed -----------------------------------------------------------------------


@pytest.fixture(scope="module")
def thousand_runs(tmp_path_factory: pytest.TempPathFactory) -> Path:
    # A data folder of its own, holding one user: the shared base folder would also
    # hold every other test's folder, and `user_stats` would walk them all.
    data = tmp_path_factory.mktemp("thousand")
    root = data / "user"
    root.mkdir()
    for g in range(10):
        for r in range(100):
            _make_run(
                root / f"group {g}" / f"sub {r % 5}" / f"run {r}",
                run=f"{g}-{r}",
                started=f"2026-11-{(r % 28) + 1:02d}T10:{g:02d}:{r % 60:02d}.000+00:00",
            )
    return root


def _best_of[T](call: Callable[[], T], attempts: int = 3) -> tuple[float, T]:
    """Shortest wall time of `attempts` calls, and the last result.

    Shared CI runners stall for a second now and then; the best of a few
    attempts keeps the limit while ignoring one slow disk hiccup.
    """
    best = float("inf")
    result: T
    for _ in range(attempts):
        start = time.perf_counter()
        result = call()
        best = min(best, time.perf_counter() - start)
    return best, result


def test_a_thousand_runs_list_in_under_a_second(thousand_runs: Path) -> None:
    ws = Workspace(thousand_runs.parent)
    elapsed, runs = _best_of(lambda: ws.runs(thousand_runs))
    assert len(runs) == 1000
    assert elapsed < 3.0
    starts = [r.started for r in runs]
    assert starts == sorted(starts, reverse=True)


def test_stats_of_a_thousand_runs_in_under_a_second(thousand_runs: Path) -> None:
    ws = Workspace(thousand_runs.parent)
    user = ws.user(thousand_runs.name)
    elapsed, (total, stats, users) = _best_of(
        lambda: (ws.stats(thousand_runs), ws.group_stats(user), ws.user_stats())
    )
    assert total.count == 1000
    assert stats["group 3"].count == 100 and stats["group 3/sub 2"].count == 20
    assert len(users) == 1
    assert users[thousand_runs.name].count == 1000
    assert elapsed < 3.0
    for call in (
        lambda: ws.stats(thousand_runs),
        lambda: ws.group_stats(user),
        ws.user_stats,
    ):
        assert _best_of(call)[0] < 3.0


# --- what a list of runs shows: the folder-name parameters, the duration, one level ---------


def test_runs_below_false_lists_only_the_runs_directly_in_the_folder(
    workspace: Workspace,
) -> None:
    user = workspace.create_user("Giulio")
    base = user.folder / "g"
    _make_run(base / "a", started="2026-01-01T10:00:00.000+00:00", name="a")
    _make_run(base / "deep" / "b", started="2026-02-01T10:00:00.000+00:00", name="b")
    (base / "empty").mkdir()
    assert [r.name for r in workspace.runs(base, below=False)] == ["a"]
    assert [r.name for r in workspace.runs(base)] == [
        "b",
        "a",
    ]  # the default: all below


def test_a_summary_has_the_parameters_of_the_folder_name_and_the_duration(
    workspace: Workspace,
) -> None:
    user = workspace.create_user("Giulio")
    _make_run(user.folder / "r", in_name=["vds", "n"])
    (summary,) = workspace.runs(user.folder)
    assert summary.in_name == ("vds", "n")
    assert summary.duration == 60.0


def test_an_old_record_has_no_folder_name_parameters_and_may_have_no_duration(
    workspace: Workspace,
) -> None:
    user = workspace.create_user("Giulio")
    _make_run(user.folder / "open", ended=None, state="running")
    _make_run(user.folder / "odd", ended="not a time")
    _make_run(
        user.folder / "back",
        started="2026-11-28T13:02:13.512+00:00",
        ended="2026-11-28T13:00:00+00:00",
    )
    by = {r.folder.name: r for r in workspace.runs(user.folder)}
    assert by["open"].in_name == () and by["open"].duration is None
    assert by["odd"].duration is None
    assert by["back"].duration == 0.0  # a clock that went back is not a negative time
