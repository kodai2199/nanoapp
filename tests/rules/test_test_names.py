"""A test file is named for what it proves, never for the change that wrote it (stage L).

`test_bench_screen_fixes.py` says when it was written, not what it holds; a later reader cannot tell
where a new test belongs. A word of the change (`fix`, `final`, `polish`, `tidy`, `review`, `unlocked`,
`new`, `more`, `extra`, `wave`, `v2`, a milestone `m64` or a group `g3`) in a test file's name fails here.
"""

from __future__ import annotations

import re
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
ROOTS = [
    REPO / "tests",
    *sorted((REPO / "packages").glob("*/tests")),
    *sorted((REPO / "plugins").glob("*/tests")),
]

CHANGE_WORDS = re.compile(
    r"^(fix|fixes|fix\d+[a-z]*|final|polish|tidy|unlocked|review|new|more|extra|wave|v\d+|m\d+|g\d+)$"
)


def change_words(name: str) -> list[str]:
    """The words of a test file's name that name a change, in order."""
    stem = name.removesuffix(".py").removeprefix("test_")
    return [word for word in stem.split("_") if CHANGE_WORDS.match(word)]


def test_a_word_of_the_change_in_a_name_is_found() -> None:
    assert change_words("test_bench_screen_fixes.py") == ["fixes"]
    assert change_words("test_bridges_bench_final.py") == ["final"]
    assert change_words("test_polish.py") == ["polish"]
    assert change_words("test_tidy_flow.py") == ["tidy"]
    assert change_words("test_dialogs_review_m64.py") == ["review", "m64"]
    assert change_words("test_fix78c_bench.py") == ["fix78c"]
    assert change_words("test_testing_new.py") == ["new"]
    assert change_words("test_once_more.py") == ["more"]
    assert change_words("test_experiment_page_unlocked.py") == ["unlocked"]


def test_a_name_for_what_is_proved_is_let_through() -> None:
    for name in (
        "test_bench_screen.py",
        "test_bridges_bench_driver_states.py",
        "test_runs_screen_scope_and_moves.py",
        "test_last_weeks_runs_flow.py",
        "test_fixtures_are_shared.py",
        "test_m.py",
        "conftest.py",
    ):
        assert change_words(name) == [], name


def test_no_test_file_is_named_after_a_change() -> None:
    named = {
        str(path.relative_to(REPO)): words
        for root in ROOTS
        for path in root.rglob("*.py")
        if ".venv" not in path.parts and (words := change_words(path.name))
    }
    assert not named, (
        f"name a test file for what it proves, not for the change: {named}"
    )
