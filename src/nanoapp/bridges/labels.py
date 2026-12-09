"""The parameters an experiment or an analysis declares: what words them for people.

A run's record holds the names and values its parameters had, not their labels, so the screens that
show them (the run's card, the list, the comparison's legend) take the labels from the manifest of
the plugin that made the run, in the app's language. These read plugin folders: call them off the
window's thread.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from nanoapp_core import plugins as core_plugins
from nanoapp_core.settings import plugin_folders

from nanoapp._shipped import shipped_plugins
from nanoapp.bridges._text import in_language
from nanoapp.bridges.context import AppContext


def plugin_folders_of(context: AppContext) -> list[Path]:
    """The folders the plugins are looked for in."""
    return plugin_folders(
        context.folders.settings, context.app_root, shipped=shipped_plugins()
    )


def declared_parameters(
    made_by: Mapping[str, Any], folders: Sequence[Path]
) -> list[Mapping[str, Any]]:
    """The parameters the entry that made a run declares (its manifest's), or none when the
    plugin or the entry is gone."""
    kind = made_by.get("kind")
    if kind not in ("experiment", "analysis"):
        return []
    try:
        entry = core_plugins.resolve(
            core_plugins.find(folders),
            f"{made_by.get('plugin')}:{made_by.get('entry')}",
            str(kind),
        )
    except core_plugins.PluginNotFound:
        return []
    return list(entry.spec.parameters)


def parameter_labels(
    made_by: Mapping[str, Any], folders: Sequence[Path], language: str
) -> dict[str, str]:
    """`{parameter name: label in language}` of what `declared_parameters` finds."""
    return {
        str(item["name"]): in_language(item.get("label"), language)
        for item in declared_parameters(made_by, folders)
        if item.get("name") and in_language(item.get("label"), language)
    }
