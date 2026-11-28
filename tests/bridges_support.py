"""Fixtures and helpers shared by the bridge tests (M4 spec, step 5).

Every test works on a temporary data folder; the root `conftest.py` has already pointed home
and the system folders at a temporary folder. The trash is always a fake: one that moves the
folder into a temporary folder, one that refuses. The real one is never called.
"""

from __future__ import annotations

import shutil
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from nanoapp.bridges import trash
from nanoapp.bridges.context import AppContext
from nanoapp.bridges.finder import Finder
from nanoapp.bridges.groups import Groups
from nanoapp.bridges.language import Language
from nanoapp.bridges.settings import Settings
from nanoapp.bridges.shell import Shell
from nanoapp.bridges.users import Users
from nanoapp_core.names import SystemFolders
from nanoapp_core.record import write_json


@dataclass
class Set:
    context: AppContext
    shell: Shell
    users: Users
    groups: Groups
    settings: Settings
    language: Language
    finder: Finder


def make_run(folder: Path, started: str = "2026-05-01T10:00:00+02:00") -> Path:
    """A run folder: just a ``run.json`` with a start time, as the core reads it."""
    folder.mkdir(parents=True, exist_ok=True)
    write_json(folder / "run.json", {"format": 1, "started": started, "state": "done"})
    return folder


def make_group(bridges: Set, path: str) -> str:
    """Make a group (and those above it) for the chosen user through the core, as a fixture."""
    workspace = bridges.context.workspace
    user = workspace.user(bridges.shell.user)
    made = workspace.group_folder(user, path)
    bridges.groups.refresh()
    return made.relative_to(user.folder).as_posix()


def collect(bridge: Any) -> list[tuple[str, str]]:
    """The ``(code, detail)`` pairs the bridge's ``failed`` signal emits from now on."""
    seen: list[tuple[str, str]] = []
    bridge.failed.connect(lambda code, detail: seen.append((code, detail)))
    return seen


@pytest.fixture
def folders(tmp_path: Path) -> SystemFolders:
    return SystemFolders(
        settings=tmp_path / "cfg", logs=tmp_path / "logs", documents=tmp_path / "docs"
    )


@pytest.fixture
def context(folders: SystemFolders) -> AppContext:
    return AppContext.load(folders)


@pytest.fixture
def make_set(qapp: Any, tmp_path: Path, folders: SystemFolders) -> Callable[..., Set]:
    """Build the six bridges on a context; the language's translator is removed at the end."""
    made: list[Set] = []

    def build(context: AppContext | None = None, i18n: Path | None = None) -> Set:
        context = context or AppContext.load(folders)
        shell = Shell(context)
        users = Users(context, shell)
        groups = Groups(context, shell)
        settings = Settings(context, shell, users)
        language = Language(context, shell, i18n or tmp_path / "no-i18n")
        finder = Finder(context, shell, users, groups)
        made.append(Set(context, shell, users, groups, settings, language, finder))
        return made[-1]

    yield build
    for one in made:
        one.language.setLanguage("en")


@pytest.fixture
def bridges(make_set: Callable[..., Set]) -> Set:
    return make_set()


@pytest.fixture
def trashed(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> list[Path]:
    """Replace the trash by one that moves the folder into ``tmp_path/trash``."""
    moved: list[Path] = []

    def fake(path: Path) -> tuple[bool, str]:
        target = tmp_path / "trash" / f"{len(moved)}-{path.name}"
        target.parent.mkdir(exist_ok=True)
        shutil.move(str(path), str(target))
        moved.append(target)
        return True, ""

    monkeypatch.setattr(trash, "move_to_trash", fake)
    return moved


@pytest.fixture
def refusing_trash(monkeypatch: pytest.MonkeyPatch) -> list[Path]:
    """Replace the trash by one that refuses; the list holds the paths it was asked for."""
    asked: list[Path] = []

    def refuse(path: Path) -> tuple[bool, str]:
        asked.append(path)
        return False, "no trash here"

    monkeypatch.setattr(trash, "move_to_trash", refuse)
    return asked


@pytest.fixture
def folder_opened(monkeypatch: pytest.MonkeyPatch) -> list[Path]:
    from nanoapp.bridges import settings

    asked: list[Path] = []
    monkeypatch.setattr(
        settings, "open_folder", lambda folder: asked.append(Path(folder))
    )
    return asked
