"""One way to build a `PluginEntry` for a test: from a spec, or from the few fields a test
cares about (the rest is the model's default)."""

from collections.abc import Iterable, Mapping
from typing import Any

from nanoapp_core.plugins import PluginEntry
from nanoapp_sdk.tooling.manifest import ExperimentSpec, RoleSpec, Spec


def entry_of(spec: Spec, plugin: str = "p") -> PluginEntry:
    """The entry a plugin named `plugin` would hold for `spec`."""
    return PluginEntry(plugin, spec.entry, spec)


def experiment_entry(
    *parameters: Mapping[str, Any],
    roles: Iterable[RoleSpec] = (),
    entry: str = "m:x",
    plugin: str = "p",
    **fields: Any,
) -> PluginEntry:
    """An experiment entry with these parameter declarations, roles and `fields` of the spec."""
    spec = ExperimentSpec(
        entry,
        fields.pop("name", "X"),
        roles=tuple(roles),
        parameters=tuple(dict(p) for p in parameters),
        **fields,
    )
    return entry_of(spec, plugin)
