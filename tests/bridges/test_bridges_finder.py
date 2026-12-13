"""The finder bridge: ranking, the empty query, commands, going to a result, speed."""

import statistics
import time
from pathlib import Path

import pytest
from nanoapp_core.settings import SETTINGS_FILE

from tests.bridges_support import act, collect, make_project, make_run, Set
from tests.bridges_support import make_user

pytest_plugins = ("tests.bridges_support",)

COMMANDS = [
    {"id": "help", "title": "Anna help"},
    {"id": "settings", "title": "Settings"},
    {"id": "new-user", "title": "New user"},
    {"id": "theme-dark", "title": "Theme: dark"},
]

# (user name, projects with the start time of the run each holds)
DATA = {
    "Anna Rossi": {
        "Annealing": "2026-01-01T10:00:00+02:00",
        "Samples": "2026-03-02T10:00:00+02:00",
        "Banna": "2026-03-01T10:00:00+02:00",
        "anna notes": "2026-02-01T10:00:00+02:00",
    },
    "Marco Annan": {
        "Anna": "2026-04-01T10:00:00+02:00",
        "annex": "2026-05-01T10:00:00+02:00",
    },
    "Hanna": {},
    "Élodie": {"Théâtre": "2026-06-01T10:00:00+02:00"},
    "Zoe": {},
}


def fill(bridges: Set, data: dict) -> dict[str, str]:
    """Make the users and projects of ``data`` on disk; returns the folder of each user's name."""
    folders = {}
    for name, projects in data.items():
        folder = make_user(bridges, name)
        folders[name] = folder
        for path, started in projects.items():
            make_run(bridges.context.data_folder.path / folder / path / "r1", started)
    return folders


@pytest.fixture
def found(bridges: Set) -> Set:
    fill(bridges, DATA)
    assert bridges.shell.chooseUser("Anna Rossi")
    bridges.finder.setCommands(COMMANDS)
    return bridges


def titles(bridges: Set, text: str) -> list[str]:
    return [f"{r['kind']}:{r['title']}" for r in bridges.finder.find(text)]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # exact, prefix, prefix of a word, substring; current user first, then recent;
        # a command after the users and projects of its level
        (
            "anna",
            [
                "project:Anna",
                "user:Anna Rossi",
                "project:anna notes",
                "command:Anna help",
                "user:Marco Annan",
                "project:Banna",
                "user:Hanna",
            ],
        ),
        ("ANNA", None),  # case: same as "anna"
        ("  anna ", None),
        ("AnNa", None),
        (
            "ann",
            [
                "user:Anna Rossi",
                "project:anna notes",
                "project:Annealing",
                "project:annex",
                "project:Anna",
                "command:Anna help",
                "user:Marco Annan",
                "project:Banna",
            ],
        ),
        ("elodie", ["user:Élodie"]),
        ("ÉLO", ["user:Élodie"]),
        ("élodie", ["user:Élodie"]),
        ("theatre", ["project:Théâtre"]),
        ("THÉÂTRE", ["project:Théâtre"]),
        ("rossi", ["user:Anna Rossi"]),
        ("zoe", ["user:Zoe"]),
        ("samples", ["project:Samples"]),
        ("samples/b", []),  # a project is one level: no path has a slash
        ("settings", ["command:Settings"]),
        ("new", ["command:New user"]),
        ("dark", ["command:Theme: dark"]),
        ("zzz", []),
        ("annaa", []),
    ],
)
def test_the_ranking(found: Set, text: str, expected: list[str] | None) -> None:
    if expected is None:
        expected = titles(found, "anna")
    assert titles(found, text) == expected


def test_at_most_eight_results(found: Set) -> None:
    assert len(found.finder.find("a")) == 8
    assert len(found.finder.find("")) == 8


def test_a_result_carries_what_go_needs(found: Set) -> None:
    by_kind = {r["kind"]: r for r in reversed(found.finder.find("anna"))}
    assert by_kind["user"] == {
        "kind": "user",
        "title": "Anna Rossi",
        "subtitle": "",
        "user": "Anna Rossi",
        "project": "",
        "command": "",
        "folder": "",
    }
    (banna,) = [r for r in found.finder.find("banna") if r["kind"] == "project"]
    assert banna["subtitle"] == "Anna Rossi"
    assert banna["user"] == "Anna Rossi" and banna["project"] == "Banna"
    (top,) = [r for r in found.finder.find("annealing")]
    assert top["subtitle"] == "Anna Rossi"  # no parent: just the user
    assert by_kind["command"]["command"] == "help"
    assert by_kind["command"]["user"] == by_kind["command"]["project"] == ""


def test_users_of_the_whole_folder_are_searched(found: Set) -> None:
    (row,) = [r for r in found.finder.find("theatre")]
    folder = next(
        u["folder"] for u in found.users.snapshot["users"] if u["name"] == "Élodie"
    )
    assert row["user"] == folder


def test_a_project_of_another_user_ranks_after_the_current_users(found: Set) -> None:
    # "ann": the current user's oldest project is before another user's newest
    order = titles(found, "ann")
    assert order.index("project:Annealing") < order.index("project:annex")


def test_a_command_is_after_a_project_with_the_same_name(found: Set) -> None:
    found.finder.setCommands([{"id": "x", "title": "Anna"}])
    assert titles(found, "anna")[:2] == ["project:Anna", "command:Anna"]


def test_the_empty_query(found: Set) -> None:
    assert titles(found, "") == [
        "project:Samples",  # the most recent: a project counts the runs below it
        "project:Banna",
        "project:anna notes",
        "project:Annealing",
        "user:Hanna",
        "user:Marco Annan",
        "user:Zoe",
        "user:Élodie",
    ]
    assert not any(r["kind"] == "command" for r in found.finder.find(""))


def test_the_empty_query_without_a_user_lists_users(found: Set) -> None:
    found.shell.leaveUser()
    assert titles(found, " ") == [
        "user:Anna Rossi",
        "user:Hanna",
        "user:Marco Annan",
        "user:Zoe",
        "user:Élodie",
    ]


def test_nothing_without_users(bridges: Set) -> None:
    assert bridges.finder.find("") == [] and bridges.finder.find("x") == []


def test_commands_are_matched_by_their_translated_titles(found: Set) -> None:
    found.finder.setCommands([{"id": "settings", "title": "Impostazioni"}])
    assert titles(found, "impost") == ["command:Impostazioni"]
    assert titles(found, "settings") == []
    found.finder.setCommands([])
    assert titles(found, "impost") == []


def test_bad_commands_fail_and_change_nothing(found: Set) -> None:
    failures = collect(found.finder)
    found.finder.setCommands([{"id": "a", "title": "Alpha"}, {"id": "b"}])
    found.finder.setCommands(["x"])
    assert [code for code, _ in failures] == ["invalid-value", "invalid-value"]
    assert titles(found, "settings") == ["command:Settings"]


def test_go_to_a_user(found: Set) -> None:
    result = next(r for r in found.finder.find("zoe"))
    assert found.finder.go(result)
    assert found.shell.user == "Zoe"


def test_go_to_a_project_of_another_user_chooses_the_user_first(found: Set) -> None:
    result = next(r for r in found.finder.find("annex"))
    assert found.finder.go(result)
    assert found.shell.user == "Marco Annan" and found.shell.project == "annex"
    assert found.shell.lastProject == "annex"


def test_go_to_a_project_of_the_current_user(found: Set) -> None:
    result = next(r for r in found.finder.find("banna"))
    assert found.finder.go(result)
    assert found.shell.user == "Anna Rossi" and found.shell.project == "Banna"


def test_go_to_a_command_is_false_and_changes_nothing(found: Set) -> None:
    failures = collect(found.finder)
    result = next(r for r in found.finder.find("settings"))
    assert not found.finder.go(result)
    assert not failures and found.shell.user == "Anna Rossi"


def test_go_to_a_stale_result_is_not_found(found: Set) -> None:
    import shutil

    data = found.context.data_folder.path
    user_row = next(r for r in found.finder.find("zoe"))
    project_row = next(r for r in found.finder.find("annex"))
    own_row = next(r for r in found.finder.find("banna"))
    shutil.rmtree(data / "Zoe")
    shutil.rmtree(data / "Marco Annan" / "annex")
    shutil.rmtree(data / "Anna Rossi" / "Banna")
    failures = collect(found.finder)
    for row in (user_row, project_row, own_row):
        assert not found.finder.go(row)
    assert [code for code, _ in failures] == ["not-found"] * 3
    assert found.shell.user == "Anna Rossi" and found.shell.project == ""
    # a project of a user that is gone, and nonsense
    assert not found.finder.go({"kind": "project", "user": "Zoe", "project": "x"})
    assert not found.finder.go({"kind": "other"})
    assert [code for code, _ in failures][3:] == ["not-found", "invalid-value"]


def test_the_index_follows_the_bridges_and_refresh(found: Set) -> None:
    assert titles(found, "newproject") == []
    make_project(found, "newproject")
    assert titles(found, "newproject") == ["project:newproject"]
    make_user(found, "Newcomer")
    assert titles(found, "newcomer") == ["user:Newcomer"]
    (found.context.data_folder.path / "Zoe" / "by hand").mkdir()
    assert titles(found, "by hand") == []  # outside the app: until refresh
    found.finder.refresh()
    assert titles(found, "by hand") == ["project:by hand"]


def test_a_changed_data_folder_is_searched_instead(found: Set, tmp_path: Path) -> None:
    assert act(found.settings, "setDataFolder", path=str(tmp_path / "other"))["ok"]
    assert titles(found, "anna") == ["command:Anna help"]
    assert titles(found, "") == []
    folder = make_user(found, "Fresh")
    assert titles(found, "fre") == ["user:Fresh"] and folder


def test_the_search_is_fast_on_a_large_folder(bridges: Set) -> None:
    data = bridges.context.data_folder.path
    for number in range(50):
        folder = data / f"user {number:02d}"
        folder.mkdir(parents=True)
        (folder / SETTINGS_FILE).write_text(
            f'{{"format": 2, "name": "User {number:02d}"}}', encoding="utf-8"
        )
        for project in range(40):
            path = folder / f"project {project % 8} sub {project}"
            if project % 5 == 0:
                make_run(path / "r1", f"2026-0{1 + project % 9}-01T10:00:00+02:00")
            else:
                path.mkdir(parents=True)
    bridges.users.refresh()
    bridges.shell.chooseUser("user 07")
    bridges.finder.setCommands(COMMANDS)
    assert len(bridges.finder.find("sub 3")) == 8  # builds the index
    spent = []
    for text in ("sub", "user 4", "project 2", "", "s", "zzz", "sub 39"):
        # CPU time, not wall time: the bound is the work's cost, and a busy machine that
        # deschedules the process must not count as the work being slow.
        start = time.process_time()
        bridges.finder.find(text)
        spent.append(time.process_time() - start)
    assert statistics.median(spent) < 0.05, spent


@pytest.mark.parametrize(
    ("name", "query"),
    [
        ("Søren", "soren"),
        ("Łukasz", "lukasz"),
        ("Đorđe", "dorde"),
        ("Æther", "aether"),
        ("Œuvre", "oeuvre"),
        ("Straße", "strasse"),
        ("Iğdır ısı", "isi"),
        ("Þór", "thor"),
        ("SØREN", "SØREN"),
        ("søren", "SOREN"),
    ],
)
def test_letters_that_do_not_decompose_are_folded(
    bridges: Set, name: str, query: str
) -> None:
    make_user(bridges, name)
    assert [r["title"] for r in bridges.finder.find(query)] == [name]


def test_the_index_is_rebuilt_when_it_is_old(
    found: Set, monkeypatch: pytest.MonkeyPatch
) -> None:
    from nanoapp.bridges import finder as finder_module

    now = [1000.0]
    monkeypatch.setattr(finder_module.time, "monotonic", lambda: now[0])
    found.finder.refresh()
    assert titles(found, "by hand") == []
    (found.context.data_folder.path / "Zoe" / "by hand").mkdir()
    now[0] += 1.9
    found.finder.find("")
    assert titles(found, "by hand") == []  # still young
    now[0] += 0.2
    found.finder.find("")  # the empty query, when opened, rebuilds an old index
    assert titles(found, "by hand") == ["project:by hand"]
    (found.context.data_folder.path / "Zoe" / "by hand 2").mkdir()
    found.finder.refresh()
    assert titles(found, "by hand 2") == ["project:by hand 2"]
