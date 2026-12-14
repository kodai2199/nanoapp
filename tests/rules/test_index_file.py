"""The plugin index file at the repository root passes its schema, and the CI check answers (M8.1 R11)."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from nanoapp_core import index

REPO = Path(__file__).resolve().parents[2]
INDEX = REPO / "plugins-index.toml"


def _script():
    spec = importlib.util.spec_from_file_location(
        "check_index", REPO / "scripts" / "check_index.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


check_index = _script()

GOOD = """version = 1
[[plugin]]
id = "a"
name = {en = "A", it = "A"}
description = {en = "An a.", it = "Una a."}
git = "https://github.com/lab/a"
first_party = false
min_app = "0.2.0"
"""


def test_the_file_in_the_repository_passes_its_schema() -> None:
    assert check_index.main(["--file", str(INDEX), "--base", ""]) == 0


def test_the_file_lists_every_first_party_plugin_as_built_in() -> None:
    listed = {e.id: e for e in index.parse(INDEX.read_text(encoding="utf-8"))}
    folders = {p.parent.name for p in (REPO / "plugins").glob("*/pyproject.toml")}
    assert set(listed) == folders
    assert all(e.first_party for e in listed.values())


def test_a_file_that_breaks_the_schema_fails_with_the_reason(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    bad = tmp_path / "plugins-index.toml"
    bad.write_text(GOOD.replace("https://", "http://"), encoding="utf-8")
    assert check_index.main(["--file", str(bad), "--base", ""]) == 1
    assert "https" in capsys.readouterr().err


def test_the_addresses_are_asked_only_when_the_file_differs_from_master() -> None:
    asked: list[str] = []

    def tags(url: str) -> bool:
        asked.append(url)
        return True

    assert check_index.check(GOOD, GOOD, tags) == []
    assert asked == []
    assert check_index.check(GOOD, None, tags) == []
    assert check_index.check(GOOD, GOOD + "\n", tags) == []
    assert asked == ["https://github.com/lab/a"] * 2


def test_an_address_that_answers_no_tags_fails() -> None:
    errors = check_index.check(GOOD, "", lambda url: False)
    assert len(errors) == 1 and "https://github.com/lab/a" in errors[0]
