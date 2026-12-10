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

from nanoapp_core.environments import EnvironmentProblem
from nanoapp_core.languages import APP_LANGUAGES, DEFAULT_LANGUAGE

from nanoapp_sdk.tooling import manifest
from nanoapp_sdk.tooling.manifest import (
    AnalysisSpec,
    DriverSpec,
    ExperimentSpec,
    RoleSpec,
)

__all__ = [
    "Note",
    "ExperimentSpec",  # the types the app reads an entry by: it imports the core only
    "RoleSpec",
    "PluginEntry",
    "Plugin",
    "PluginNotFound",
    "Problem",
    "current_system",
    "find",
    "resolve",
    "suggested_refs",
    "wrong_system",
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


class Coded(str):
    """An English sentence plus what it is made of: a stable `code` and `facts`, so the app can
    say it in its own language. The sentence stays for the command line, the logs and anything
    that only reads text."""

    code: str
    facts: Mapping[str, object]

    def __new__(cls, text: str, code: str, **facts: object) -> Coded:
        coded = super().__new__(cls, text)
        coded.code = code
        coded.facts = facts
        return coded

    def __getnewargs_ex__(self):
        return (str(self), self.code), dict(self.facts)


class Note(Coded):
    """A note about a plugin: `code` is ``plugin-missing``, ``analysis-missing`` or ``language``.
    Not a warning: nothing is wrong with the plugin, a suggestion or a text just goes unused."""


class Problem(Coded):
    """Why a plugin cannot be used: `code` is ``manifest`` (`detail`: the manifest reader's own
    sentence), ``not-generated`` (`ref`, `file`, `folder`), ``duplicate`` (`name`, `other`: the
    folder that has the name already), ``wrong-system`` (`plugin`, `system`, `systems`) or
    ``environment`` (`plugin`, `cause`, `detail`: see `environment_problem`)."""


@dataclass(frozen=True)
class Plugin:
    """A plugin folder. ``problem`` is a `Problem` (a plain sentence with a code) when it cannot
    be used."""

    name: str
    version: str
    folder: Path
    entries: tuple[PluginEntry, ...]
    systems: tuple[str, ...]
    requires: tuple[Mapping[str, object], ...]
    problem: Problem | None
    warnings: tuple[str, ...]
    notes: tuple[Note, ...] = ()  # what `find` found out about the suggested analyses

    @property
    def analyses(self) -> tuple[AnalysisSpec, ...]:
        """The analyses the plugin offers, as their blocks declare them. They are
        entries of their own kind: never drivers, never experiments."""
        return tuple(entry.spec for entry in self.entries if entry.kind == "analysis")


class PluginNotFound(LookupError):
    """A reference names no usable plugin or entry. The message says what exists; `code` and
    `facts` say it for the app: ``plugin-unusable`` (`plugin`), ``no-plugin`` (`plugin`, `found`:
    the names), ``no-entry`` (`plugin`, `kind`, `entry`, `have`: the refs) or ``many-entries``
    (`plugin`, `kind`, `refs`)."""

    def __init__(self, message: str, code: str = "", **facts: object) -> None:
        super().__init__(message)
        self.code = code
        self.facts = facts


def environment_problem(error: EnvironmentProblem) -> Problem:
    """Why a plugin's environment cannot be built, with the cause and what uv said apart from our
    words (``environment``: `plugin`, `cause`, `detail`). `cause` is the error's, or ``build-timeout``
    when the build ran out of time; the sentence is the error's own English."""
    cause = "build-timeout" if error.timeout is not None else error.cause
    return Problem(
        str(error),
        "environment",
        plugin=error.plugin,
        cause=cause,
        detail=error.detail,
    )


def wrong_system(plugin: Plugin, system: str) -> Problem | None:
    """Why `plugin` is not for `system` (``wrong-system``: `plugin`, `system`, `systems`), or None."""
    if system in plugin.systems:
        return None
    works = ", ".join(plugin.systems) or "no system"
    return Problem(
        f"{plugin.name} is not for {system}; it is for {works}.",
        "wrong-system",
        plugin=plugin.name,
        system=system,
        systems=list(plugin.systems),
    )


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
                    problem=Problem(
                        f"{plugin.name} is already provided by {other.folder}; "
                        f"this folder is ignored",
                        "duplicate",
                        name=plugin.name,
                        other=str(other.folder),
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
        _resolved(offered, plugin.name, wanted)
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


def _split(own: str, wanted: str) -> tuple[str, str]:
    """The plugin and the function name an analysis id `wanted` in plugin `own` names."""
    owner, colon, name = wanted.rpartition(":")
    return (owner if colon else own), name


def _resolved(offered: dict[str, dict[str, str]], own: str, wanted: str) -> str | None:
    """The ref the id `wanted` (``<plugin>:<name>``, or ``<name>`` in plugin `own`) names, or
    None when no installed plugin offers it."""
    owner, name = _split(own, wanted)
    return offered.get(owner, {}).get(name)


def _checked(found: list[Plugin]) -> list[Plugin]:
    """`found`, where a plugin whose experiment suggests an analysis no installed plugin
    offers has a note about it (the suggestion is skipped, the experiment still works): one
    note per plugin that is not installed, and one per analysis an installed plugin lacks."""
    offered = _offered(found)
    checked = []
    for plugin in found:
        # what is missing -> (the analyses wanted of it, the experiments that suggest them)
        missing: dict[tuple[str, ...], tuple[list[str], list[str]]] = {}
        for entry in plugin.entries:
            for wanted in getattr(entry.spec, "analyses", ()):
                if _resolved(offered, plugin.name, wanted) is not None:
                    continue
                owner, name = _split(plugin.name, wanted)
                key = (owner,) if owner not in offered else (owner, name)
                names, experiments = missing.setdefault(key, ([], []))
                if name not in names:
                    names.append(name)
                if entry.ref not in experiments:
                    experiments.append(entry.ref)
        notes = tuple(
            _note(offered, key, names, experiments)
            for key, (names, experiments) in missing.items()
        )
        notes = (*plugin.notes, *notes)
        checked.append(dataclasses.replace(plugin, notes=notes) if notes else plugin)
    return checked


def _note(
    offered: dict[str, dict[str, str]],
    key: tuple[str, ...],
    names: list[str],
    experiments: list[str],
) -> Note:
    """The note for a missing plugin (`key` is its name) or a missing analysis (`key` is the
    plugin and the name), and the experiments that suggest it."""
    owner = key[0]
    where = f"(in {', '.join(experiments)})"
    if len(key) == 1:
        # a plugin that offers analyses and is spelled almost alike is the likely slip
        near = difflib.get_close_matches(
            owner, [name for name, found in offered.items() if found], n=1
        )
        hint = f"; the nearest is '{near[0]}'" if near else ""
        wanted = ", ".join(f"'{owner}:{name}'" for name in names)
        return Note(
            f"the plugin '{owner}' is not installed{hint}; skipped suggestions: "
            f"{wanted} {where}",
            "plugin-missing",
            plugin=owner,
            analyses=names,
            experiments=experiments,
            nearest=near[0] if near else "",
        )
    name = key[1]
    close = difflib.get_close_matches(name, offered[owner], n=1)
    hint = f"; the nearest is '{owner}:{close[0]}'" if close else ""
    return Note(
        f"the plugin '{owner}' has no analysis '{name}'{hint}; skipped suggestion: "
        f"'{owner}:{name}' {where}",
        "analysis-missing",
        plugin=owner,
        analysis=name,
        experiments=experiments,
        nearest=close[0] if close else "",
    )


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
            raise PluginNotFound(
                f"The plugin {name} cannot be used: {broken.problem}",
                "plugin-unusable",
                plugin=name,
            )
        known = sorted({p.name for p in plugins})
        raise PluginNotFound(
            f"There is no plugin named {name}. Plugins found: {', '.join(known) or 'none'}.",
            "no-plugin",
            plugin=name,
            found=known,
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
            f"The plugin {name} has no {kind} entry{wanted}. Its entries: {have}.",
            "no-entry",
            plugin=name,
            kind=kind,
            entry=entry_ref,
            have=[entry.ref for entry in plugin.entries],
        )
    refs = ", ".join(entry.ref for entry in matching)
    raise PluginNotFound(
        f"The plugin {name} has several {kind} entries; name one as "
        f"{name}:<module>:<object>. They are: {refs}.",
        "many-entries",
        plugin=name,
        kind=kind,
        refs=[entry.ref for entry in matching],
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
        return Plugin(
            folder.name,
            "",
            folder,
            (),
            (),
            (),
            Problem(str(error), "manifest", detail=str(error)),
            (),
        )
    name = found.name or folder.name
    systems = found.systems
    warnings = ()
    if system not in systems:
        warnings = (
            Coded(
                f"{name} is not declared for {system}; it may not work here",
                "not-declared",
                plugin=name,
                system=system,
            ),
        )

    def unusable(problem: Problem) -> Plugin:
        return Plugin(
            name, found.version, folder, (), systems, found.requires, problem, warnings
        )

    entries = []
    for ref in found.entries:
        spec = found.spec(ref)
        if spec is None:
            return unusable(
                Problem(
                    f"{folder / 'pyproject.toml'}: {ref} is not in the generated part. "
                    + _SYNC.format(folder=folder),
                    "not-generated",
                    ref=ref,
                    file=str(folder / "pyproject.toml"),
                    folder=str(folder),
                )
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
        _language_notes(name, entries),
    )


def _languages_of(data: object) -> set[str]:
    """The language codes the texts in `data` (a block, as the manifest holds it) are given in:
    a table with the default language and only texts is one text in several languages."""
    if isinstance(data, Mapping):
        if DEFAULT_LANGUAGE in data and all(isinstance(v, str) for v in data.values()):
            return set(data)
        return set().union(*map(_languages_of, data.values()))
    if isinstance(data, (list, tuple)):
        return set().union(*map(_languages_of, data))
    return set()


def _language_notes(name: str, entries: list[PluginEntry]) -> tuple[Note, ...]:
    """A note when the plugin has texts in a language the app has no translation for."""
    codes: set[str] = set()
    for entry in entries:
        codes |= _languages_of(entry.spec.to_data())
    unknown = sorted(codes - set(APP_LANGUAGES))
    if not unknown:
        return ()
    shown = ", ".join(f"'{code}'" for code in unknown)
    return (
        Note(
            f"the plugin '{name}' has texts in {shown}, but the app is in "
            f"{', '.join(APP_LANGUAGES)}; those texts are never shown",
            "language",
            plugin=name,
            languages=unknown,
            app=list(APP_LANGUAGES),
        ),
    )
