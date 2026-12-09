"""Find the plugins in some folders, from their manifests alone.

Nothing is imported or installed: a plugin is known by the ``[tool.nanoapp]`` table of its
``pyproject.toml`` and the generated part written there by ``python -m nanoapp_sdk sync``.
"""

import dataclasses
import hashlib
import sys
import threading
import tomllib
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from nanoapp_sdk import manifest

from nanoapp_core.declared import AnalysisDecl, analysis_decl, driver_decl, role_decls

__all__ = [
    "PluginEntry",
    "Plugin",
    "PluginNotFound",
    "current_system",
    "find",
    "resolve",
]

_SYSTEMS = {
    "linux": "linux",
    "win32": "windows",
    "cygwin": "windows",
    "darwin": "macos",
}
_KINDS = ("experiment", "driver", "analysis")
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
    kind: str
    name: str | Mapping[str, str]  # as written: a text, or one text per language
    declared: Mapping[str, object]

    @property
    def simulated(self) -> bool:
        """A driver that only pretends to be an instrument (absent from the manifest unless true)."""
        return bool(self.declared.get("simulated", False))

    @property
    def can_discover(self) -> bool:
        """A driver that can list the instruments it finds (absent from the manifest unless true)."""
        return bool(self.declared.get("discover", False))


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

    @property
    def analyses(self) -> tuple[AnalysisDecl, ...]:
        """The analyses the plugin offers, as their blocks declare them. They are
        entries of their own kind: never drivers, never experiments."""
        return tuple(
            analysis_decl(dict(entry.declared))
            for entry in self.entries
            if entry.kind == "analysis"
        )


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
    return sorted(found, key=lambda plugin: plugin.name)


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
        data = manifest.read(folder)
    except manifest.ManifestError as error:
        return Plugin(folder.name, "", folder, (), (), (), str(error), ())
    name = str(data["name"]) or folder.name
    version = str(data["version"])
    systems = tuple(data["systems"])
    requires = tuple(data["requires"])
    warnings = ()
    if system not in systems:
        warnings = (f"{name} is not declared for {system}; it may not work here",)

    def unusable(problem: str) -> Plugin:
        return Plugin(name, version, folder, (), systems, requires, problem, warnings)

    blocks = {b.get("entry"): b for b in data["declared"]}
    entries = []
    for ref in data["entries"]:
        block = blocks.get(ref)
        if block is None:
            return unusable(
                f"{folder / 'pyproject.toml'}: {ref} is not in the generated part. "
                + _SYNC.format(folder=folder)
            )
        kind, title = block.get("kind"), block.get("name")
        if kind not in _KINDS or not isinstance(title, (str, dict)):
            return unusable(
                f"{folder / 'pyproject.toml'}: the generated part of {ref} is damaged. "
                + _SYNC.format(folder=folder)
            )
        try:
            if kind == "driver":
                driver_decl(block)
            elif kind == "analysis":
                analysis_decl(block)
            else:
                role_decls(block)
        except ValueError as error:
            return unusable(
                f"{folder / 'pyproject.toml'}: the generated part of {ref} is damaged "
                f"({error}). " + _SYNC.format(folder=folder)
            )
        entries.append(PluginEntry(name, ref, kind, title, block))
    return Plugin(
        name, version, folder, tuple(entries), systems, requires, None, warnings
    )
