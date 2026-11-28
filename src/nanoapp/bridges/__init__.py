"""The bridges between the QML window and the core: the only Python the QML talks to.

They hold no visible text. A slot that fails emits ``failed(code, detail)`` and changes
nothing; the QML turns the code into a translated sentence.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PySide6.QtQml import qmlRegisterSingletonInstance

from nanoapp.bridges.context import AppContext
from nanoapp.bridges.groups import Groups
from nanoapp.bridges.language import Language
from nanoapp.bridges.settings import Settings
from nanoapp.bridges.shell import Shell
from nanoapp.bridges.users import Users

__all__ = ["AppContext", "Bridges", "register"]

URI = "NanoApp.Bridge"


@dataclass
class Bridges:
    """The five bridges, kept alive together."""

    shell: Shell
    users: Users
    groups: Groups
    settings: Settings
    language: Language


def register(context: AppContext, i18n_dir: Path, engine: Any = None) -> Bridges:
    """Build the bridges, wire them and register them for QML as ``NanoApp.Bridge`` 1.0 singletons."""
    shell = Shell(context)
    users = Users(context, shell)
    groups = Groups(context, shell)
    settings = Settings(context, shell, users)
    language = Language(context, shell, Path(i18n_dir))
    language.engine = engine
    made = Bridges(shell, users, groups, settings, language)
    for name, bridge in (
        ("Shell", shell),
        ("Users", users),
        ("Groups", groups),
        ("Settings", settings),
        ("Language", language),
    ):
        qmlRegisterSingletonInstance(type(bridge), URI, 1, 0, name, bridge)
    return made
