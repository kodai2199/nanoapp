"""What words a recorded run for people: its columns' labels and its parameters' labels.

A run's record holds the names and values its parameters had, not their labels, so the screens
that show them (the run's card, the list, the comparison's legend) take the labels from the
manifest of the plugin that made the run, in the app's language. A run recorded before columns had
labels carries none; the plugin's manifest may have them today (an author's label, or the readable
name the SDK makes). A label in the record wins. The plugin lookups read plugin folders: call them
off the window's thread.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

from nanoapp_core import plugins as plugins_module
from nanoapp_core.settings import plugin_folders

from nanoapp._shipped import shipped_plugins
from nanoapp.bridges._text import in_language
from nanoapp.bridges.context import AppContext


def plugin_folders_of(context: AppContext) -> list[Path]:
    """The folders plugins are looked for in."""
    return plugin_folders(
        context.folders.settings, context.app_root, shipped=shipped_plugins()
    )


def column_labels(
    columns: Iterable[Any], current: Callable[[], Mapping[str, object]]
) -> dict[str, object]:
    """Column name -> label for the recorded `columns` (a list of `{"name", "label"?}`): the
    record's own, else what `current()` gives. `current` is asked only when a column has none."""
    labels: dict[str, object] = {}
    missing = False
    for column in columns:
        if not isinstance(column, Mapping) or "name" not in column:
            continue
        if column.get("label"):
            labels[str(column["name"])] = column["label"]
        else:
            missing = True
    if missing:
        labels = {**current(), **labels}
    return labels


def manifest_labels(
    context: AppContext, record: Mapping[str, Any]
) -> dict[str, object]:
    """The column labels the plugin entry that made `record` declares now; `{}` when the plugin
    or the entry is not installed any more, or says none."""
    found = record.get("made_by")
    if not isinstance(found, Mapping):
        return {}
    plugin, entry = found.get("plugin"), found.get("entry")
    if not isinstance(plugin, str) or not isinstance(entry, str):
        return {}
    try:
        spec = plugins_module.resolve(
            plugins_module.find(plugin_folders_of(context)),
            entry,
            str(found.get("kind") or "experiment"),
        ).spec
    except plugins_module.PluginNotFound:
        return {}
    return {c.name: c.label for c in spec.columns if c.label}


def declared_parameters(
    made_by: Mapping[str, Any], folders: Sequence[Path]
) -> list[Mapping[str, Any]]:
    """The parameters the entry that made a run declares (its manifest's), or none when the
    plugin or the entry is gone."""
    kind = made_by.get("kind")
    if kind not in ("experiment", "analysis"):
        return []
    try:
        entry = plugins_module.resolve(
            plugins_module.find(folders),
            f"{made_by.get('plugin')}:{made_by.get('entry')}",
            str(kind),
        )
    except plugins_module.PluginNotFound:
        return []
    return list(entry.spec.parameters)


def parameter_labels(
    made_by: Mapping[str, Any], folders: Sequence[Path], language: str
) -> dict[str, str]:
    """`{parameter name: label in language}` for what `declared_parameters` finds."""
    return {
        str(item["name"]): in_language(item.get("label"), language)
        for item in declared_parameters(made_by, folders)
        if item.get("name") and in_language(item.get("label"), language)
    }
