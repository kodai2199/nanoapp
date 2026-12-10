"""Find the plugins in some folders, from their manifests alone.

Nothing is imported or installed: a plugin is known by the ``[tool.nanoapp]`` table of its
``pyproject.toml`` and the generated part written there by ``python -m nanoapp_sdk sync``.
"""

import dataclasses
import difflib
import hashlib
import sys
import threading
import tomllib
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from nanoapp_sdk.tooling import manifest
from nanoapp_sdk.tooling.manifest import (
    AnalysisSpec,
    DriverSpec,
    ExperimentSpec,
    RoleSpec,
)

__all__ = [
    "ExperimentSpec",  # the types the app reads an entry by: it imports the core only
    "RoleSpec",
    "PluginEntry",
    "Plugin",
    "PluginNotFound",
    "current_system",
    "find",
    "resolve",
    "suggested_refs",
]

_SYSTEMS = {
    "linux": "linux",
    "win32": "windows",
    "cygwin": "windows",
    "darwin": "macos",
}
# what `find` already read: (folder, system) -> ((mtime_ns, size, hash) of its pyproject.toml,
# the plugin or None when the folder is not one); a re-sync changes the file and so the stamp
_cache: dict[tuple[Path, str], tuple[tuple[int, int, bytes], Plugin | None]] = {}
_cache_lock = threading.Lock()
_SYNC = 'Run "python -m nanoapp_sdk sync" in {folder} to write the generated part.'


@dataclass(frozen=True)
class PluginEntry:
    """One experiment, driver or analysis a plugin offers, as its manifest declares it."""

    plugin: str
    ref: str
    spec: ExperimentSpec | DriverSpec | AnalysisSpec

    @property
    def kind(self) -> str:
        return self.spec.kind

    @property
    def name(self) -> str | Mapping[str, str]:
        """As written: text, or one text per language."""
        return self.spec.name

    @property
    def simulated(self) -> bool:
        """A driver that only pretends to be an instrument."""
        return isinstance(self.spec, DriverSpec) and self.spec.simulated

    @property
    def can_discover(self) -> bool:
        """A driver that lists the instruments it finds."""
        return isinstance(self.spec, DriverSpec) and self.spec.discover


@dataclass(frozen=True)
class Plugin:
    """A plugin folder. ``problem`` is a plain sentence when it cannot be used."""

    name: str
    version: str
    folder: Path
    entries: tuple[PluginEntry, ...]
    systems: tuple[str, ...]
    requires: tuple[Mapping[str, object], ...]
    problem: str | None
    warnings: tuple[str, ...]
    notes: tuple[str, ...] = ()  # what `find` found out about the suggested analyses

    @property
    def analyses(self) -> tuple[AnalysisSpec, ...]:
        """The analyses the plugin offers, as their blocks declare them. They are
        entries of their own kind: never drivers, never experiments."""
        return tuple(entry.spec for entry in self.entries if entry.kind == "analysis")


class PluginNotFound(LookupError):
    """A reference names no usable plugin or entry. The message says what exists."""


def current_system() -> str:
    """Return ``"linux"``, ``"windows"`` or ``"macos"``, from ``sys.platform``."""
    if sys.platform.startswith("linux"):
        return "linux"
    return _SYSTEMS.get(sys.platform, sys.platform)


def find(folders: Iterable[Path], system: str | None = None) -> list[Plugin]:
    """Return the plugins in the sub-folders of ``folders`` (or the folder, if a plugin), by name.

    A sub-folder is a plugin when its ``pyproject.toml`` has a ``[tool.nanoapp]`` table; a
    plugin that cannot be used is listed with its ``problem`` set. The plugin's code is
    never imported. What was read is kept until the folder's ``pyproject.toml`` changes (its
    mtime, size or a hash of its bytes), so calling this on every form parses nothing.
    """
    system = system or current_system()
    found: list[Plugin] = []
    seen: dict[str, Plugin] = {}
    for root in folders:
        root = Path(root).resolve()  # workers start in the plugin folder
        if not root.is_dir():
            continue
        # a folder given as itself a plugin (added from a folder, in place) is that plugin alone
        alone = [root] if _cached(root, system) is not None else None
        for folder in alone or sorted(root.iterdir(), key=lambda path: path.name):
            if folder.name.startswith(".") or not folder.is_dir():
                continue
            plugin = _cached(folder, system)
            if plugin is None:
                continue
            other = seen.get(plugin.name)
            if other is not None:
                plugin = dataclasses.replace(
                    plugin,
                    entries=(),
                    problem=(
                        f"{plugin.name} is already provided by {other.folder}; "
                        f"this folder is ignored"
                    ),
                )
            else:
                seen[plugin.name] = plugin
            found.append(plugin)
    return sorted(_checked(found), key=lambda plugin: plugin.name)


def suggested_refs(
    plugins: Sequence[Plugin], plugin: Plugin, entry: PluginEntry
) -> tuple[str, ...]:
    """The refs (``plugin:module:object``) of the analyses the experiment `entry` of `plugin`
    suggests that `plugins` offer, in the order it lists them; a suggestion none offers is left out."""
    offered = _offered(plugins)
    refs = (
        _resolved(offered, plugin.name, wanted)[0]
        for wanted in getattr(entry.spec, "analyses", ())
    )
    return tuple(ref for ref in refs if ref is not None)


def _offered(plugins: Iterable[Plugin]) -> dict[str, dict[str, str]]:
    """plugin name -> analysis name (the function's) -> ref ``plugin:module:object``."""
    return {
        plugin.name: {
            entry.ref.partition(":")[2]: f"{plugin.name}:{entry.ref}"
            for entry in plugin.entries
            if entry.kind == "analysis"
        }
        for plugin in plugins
        if plugin.problem is None
    }


def _resolved(
    offered: dict[str, dict[str, str]], own: str, wanted: str
) -> tuple[str | None, str | None]:
    """The ref the id `wanted` (``<plugin>:<name>``, or ``<name>`` in plugin `own`) names, or
    None and the sentence about what is missing."""
    owner, colon, name = wanted.rpartition(":")
    owner = owner if colon else own
    names = offered.get(owner)
    if names is None:
        return None, f"the plugin '{owner}' is not installed"
    if name in names:
        return names[name], None
    near = difflib.get_close_matches(name, names, n=1)
    hint = f"; the nearest is '{owner}:{near[0]}'" if near else ""
    return None, f"the plugin '{owner}' has no analysis '{name}'{hint}"


def _checked(found: list[Plugin]) -> list[Plugin]:
    """`found`, where a plugin whose experiment suggests an analysis no installed plugin
    offers has a note about it (the suggestion is skipped, the experiment still works)."""
    offered = _offered(found)
    checked = []
    for plugin in found:
        notes = tuple(
            f"the experiment {entry.ref} suggests the analysis '{wanted}': {why}; "
            "the suggestion is skipped"
            for entry in plugin.entries
            for wanted in getattr(entry.spec, "analyses", ())
            for _, why in [_resolved(offered, plugin.name, wanted)]
            if why is not None
        )
        checked.append(dataclasses.replace(plugin, notes=notes) if notes else plugin)
    return checked


def resolve(plugins: Sequence[Plugin], ref: str, kind: str) -> PluginEntry:
    """Return the entry ``ref`` names, or raise ``PluginNotFound`` saying why not.

    ``ref`` is a plugin name (it must have exactly one entry of ``kind``) or
    ``"<plugin name>:<module>:<object>"``.
    """
    name, _, entry_ref = ref.partition(":")
    plugin = next((p for p in plugins if p.name == name and p.problem is None), None)
    if plugin is None:
        broken = next((p for p in plugins if p.name == name), None)
        if broken is not None:
            raise PluginNotFound(f"The plugin {name} cannot be used: {broken.problem}")
        names = ", ".join(sorted({p.name for p in plugins})) or "none"
        raise PluginNotFound(
            f"There is no plugin named {name}. Plugins found: {names}."
        )
    matching = [
        entry
        for entry in plugin.entries
        if entry.kind == kind and (not entry_ref or entry.ref == entry_ref)
    ]
    if len(matching) == 1:
        return matching[0]
    if not matching:
        wanted = f" '{entry_ref}'" if entry_ref else ""
        have = ", ".join(f"{e.ref} ({e.kind})" for e in plugin.entries) or "none"
        raise PluginNotFound(
            f"The plugin {name} has no {kind} entry{wanted}. Its entries: {have}."
        )
    refs = ", ".join(entry.ref for entry in matching)
    raise PluginNotFound(
        f"The plugin {name} has several {kind} entries; name one as "
        f"{name}:<module>:<object>. They are: {refs}."
    )


def _cached(folder: Path, system: str) -> Plugin | None:
    """The plugin in ``folder`` (None: it is not one), read again only when its manifest file
    changed."""
    path = folder / "pyproject.toml"
    try:
        info = path.stat()
        # the hash sees a same-size rewrite within one mtime tick
        digest = hashlib.sha1(path.read_bytes(), usedforsecurity=False).digest()
    except OSError:
        return None
    stamp = (info.st_mtime_ns, info.st_size, digest)
    with _cache_lock:
        kept = _cache.get((folder, system))
    if kept is not None and kept[0] == stamp:
        return kept[1]
    plugin = _read(folder, system) if _is_plugin(folder) else None
    with _cache_lock:
        _cache[(folder, system)] = (stamp, plugin)
    return plugin


def _is_plugin(folder: Path) -> bool:
    path = folder / "pyproject.toml"
    try:
        text = path.read_bytes().decode("utf-8")
    except OSError, UnicodeDecodeError:
        return False
    try:
        tool = tomllib.loads(text).get("tool")
    except tomllib.TOMLDecodeError:
        # Cannot tell from the data; a mention of the table is enough to report it.
        return "tool.nanoapp" in text
    return isinstance(tool, dict) and "nanoapp" in tool


def _read(folder: Path, system: str) -> Plugin:
    try:
        found = manifest.Manifest.read(folder)
    except manifest.ManifestError as error:
        return Plugin(folder.name, "", folder, (), (), (), str(error), ())
    name = found.name or folder.name
    systems = found.systems
    warnings = ()
    if system not in systems:
        warnings = (f"{name} is not declared for {system}; it may not work here",)

    def unusable(problem: str) -> Plugin:
        return Plugin(
            name, found.version, folder, (), systems, found.requires, problem, warnings
        )

    entries = []
    for ref in found.entries:
        spec = found.spec(ref)
        if spec is None:
            return unusable(
                f"{folder / 'pyproject.toml'}: {ref} is not in the generated part. "
                + _SYNC.format(folder=folder)
            )
        entries.append(PluginEntry(name, ref, spec))
    return Plugin(
        name,
        found.version,
        folder,
        tuple(entries),
        systems,
        found.requires,
        None,
        warnings,
    )
