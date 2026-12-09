"""Column labels of a recorded run: its own, else the ones its plugin declares now.

A run recorded before columns had labels carries none; the plugin's manifest may have them
today (an author's label, or the readable name the SDK makes). A label in the record wins.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from typing import Any

from nanoapp_core import plugins as plugins_module
from nanoapp_core.settings import plugin_folders

from nanoapp._shipped import shipped_plugins
from nanoapp.bridges.context import AppContext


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
    folders = plugin_folders(
        context.folders.settings, context.app_root, shipped=shipped_plugins()
    )
    try:
        spec = plugins_module.resolve(
            plugins_module.find(folders), entry, str(found.get("kind") or "experiment")
        ).spec
    except plugins_module.PluginNotFound:
        return {}
    return {c.name: c.label for c in spec.columns if c.label}
