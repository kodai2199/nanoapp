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
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from nanoapp_core import copies
from nanoapp_core.environments import EnvironmentProblem
from nanoapp_core.languages import APP_LANGUAGES, DEFAULT_LANGUAGE
from nanoapp_core.errors import ProblemError
from nanoapp_core.store import resolved
from nanoapp_sdk.problem import Problem

from nanoapp_sdk.spec import (
    ManifestError,
    AnalysisSpec,
    DriverSpec,
    ExperimentSpec,
    ParamSpec,
    RoleSpec,
    When,
)
from nanoapp_sdk.manifest import Manifest
from nanoapp_sdk.values import file_limit_kb

__all__ = [
    "ExperimentSpec",  # the types the app reads an entry by: it imports the core only
    "ParamSpec",
    "file_limit_kb",
    "RoleSpec",
    "When",
    "PluginEntry",
    "Plugin",
    "PluginNotFound",
    "current_system",
    "at",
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
_SYNC = (
    'Run "uv run python -m nanoapp_sdk sync" in {folder} to write the generated part.'
)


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
    """A plugin folder. ``problem`` says why it cannot be used, when it cannot: ``manifest``
    (`detail`: the manifest reader's own sentence), ``not-generated`` (`ref`, `file`, `folder`),
    ``duplicate`` (`name`, `other`: the folder that has the name already), ``wrong-system``
    (`plugin`, `system`, `systems`) or ``environment`` (`plugin`, `cause`, `detail`: see
    `environment_problem`). ``notes`` are not warnings: nothing is wrong with the plugin, a
    suggestion or a text just goes unused (``plugin-missing``, ``analysis-missing``,
    ``language``). Of an author's plugin `folder` is the copy and `home` the author's folder,
    `code` the copy's hash."""

    name: str
    version: str
    folder: Path
    entries: tuple[PluginEntry, ...]
    systems: tuple[str, ...]
    requires: tuple[Mapping[str, object], ...]
    problem: Problem | None
    warnings: tuple[Problem, ...]
    notes: tuple[
        Problem, ...
    ] = ()  # what `find` found out about the suggested analyses
    home: Path | None = None
    code: str = ""

    @property
    def analyses(self) -> tuple[AnalysisSpec, ...]:
        """The analyses the plugin offers, as their blocks declare them. They are
        entries of their own kind: never drivers, never experiments."""
        return tuple(entry.spec for entry in self.entries if entry.kind == "analysis")


class PluginNotFound(ProblemError, LookupError):
    """A reference names no usable plugin or entry. The message says what exists; `problem`
    says it for the app: ``plugin-unusable`` (`plugin`), ``no-plugin`` (`plugin`, `found`:
    the names), ``no-entry`` (`plugin`, `kind`, `entry`, `have`: the refs) or ``many-entries``
    (`plugin`, `kind`, `refs`)."""


def environment_problem(error: EnvironmentProblem) -> Problem:
    """Why a plugin's environment cannot be built, with the cause and what uv said apart from our
    words (``environment``: `plugin`, `cause`, `detail`). `cause` is the error's, or ``build-timeout``
    when the build ran out of time, ``no-connection`` or ``network-timeout`` when uv's words name the network; the sentence is the error's own English."""
    cause = (
        "build-timeout" if error.timeout is not None else error.network or error.cause
    )
    return Problem(
        "environment", {"plugin": error.plugin, "cause": cause, "detail": error.detail}
    )


def environment_gone(plugin: str) -> Problem:
    """Why a loaded plugin whose environment is gone cannot run: the app builds it at a start."""
    facts = {"plugin": plugin, "cause": "not-prepared", "detail": ""}
    return Problem("environment", facts)


def wrong_system(plugin: Plugin, system: str) -> Problem | None:
    """Why `plugin` is not for `system` (``wrong-system``: `plugin`, `system`, `systems`), or None."""
    if system in plugin.systems:
        return None
    return Problem(
        "wrong-system",
        {"plugin": plugin.name, "system": system, "systems": list(plugin.systems)},
    )


def current_system() -> str:
    """Return ``"linux"``, ``"windows"`` or ``"macos"``, from ``sys.platform``."""
    if sys.platform.startswith("linux"):
        return "linux"
    return _SYSTEMS.get(sys.platform, sys.platform)


def find(
    folders: Iterable[Path],
    system: str | None = None,
    hidden: Collection[Path] = (),
) -> list[Plugin]:
    """Return the plugins in the sub-folders of ``folders`` (or the folder, if a plugin), by name.

    A sub-folder is a plugin when its ``pyproject.toml`` has a ``[tool.nanoapp]`` table; a
    plugin that cannot be used is listed with its ``problem`` set. The plugin's code is
    never imported. What was read is kept until the folder's ``pyproject.toml`` changes (its
    mtime, size or a hash of its bytes), so calling this on every form parses nothing.
    A plugin of a folder in `hidden` holds no name: it hides none, and is no duplicate.
    """
    system = system or current_system()
    listed: dict[Path, Plugin] = {}  # by home: a link and its target are one
    for root in folders:
        root = Path(root).resolve()  # workers start in the plugin folder
        # a folder given as itself a plugin (added from a folder, in place) is that plugin
        # alone, also when it is away and runs from its copy
        alone = [root] if _used(root, system) is not None else None
        if alone is None and not root.is_dir():
            continue
        try:
            inside = alone or sorted(root.iterdir(), key=lambda path: path.name)
        except OSError as error:  # said as a plugin of its own; the other folders go on
            why = Problem("plugins-folder", {"folder": str(root), "detail": str(error)})
            listed[root] = Plugin(root.name, "", root, (), (), (), why, ())
            continue
        for folder in inside:
            if not alone and (folder.name.startswith(".") or not folder.is_dir()):
                continue
            plugin = _used(folder, system)
            if plugin is not None:
                listed.setdefault(plugin.home or resolved(folder), plugin)
    # a loaded plugin stays when no folder given leads to it any more
    for home in copies.loaded():
        if home not in listed and (plugin := _used(home, system)):
            listed[home] = plugin
    # who holds a name: a plugin that is not copied (it came with the app, Git, a checkout),
    # then the author's one loaded or asked first, then the first listed
    holders: dict[str, Path] = {}
    for home, plugin in listed.items():
        if plugin.home is None and home not in hidden:
            holders.setdefault(plugin.name, home)
    for home in copies.claimed():
        if home in listed and home not in hidden:
            holders.setdefault(listed[home].name, home)
    found: list[Plugin] = []
    for home, plugin in listed.items():
        other = home if home in hidden else holders.setdefault(plugin.name, home)
        if other != home:
            facts = {"name": plugin.name, "other": str(other)}
            plugin = dataclasses.replace(
                plugin, entries=(), problem=Problem("duplicate", facts)
            )
        found.append(plugin)
    return sorted(_checked(found), key=lambda plugin: plugin.name)


def at(copy: Path) -> Plugin:
    """The plugin of the copy in `copy`: nothing is looked for in any folder."""
    copy = resolved(copy)
    gone = Problem("plugin-reading", {"plugin": copy.name})
    return _cached(copy, current_system()) or Plugin(
        copy.name, "", copy, (), (), (), gone, ()
    )


def find_experiment(
    folders: Iterable[Path], ref: str
) -> tuple[Plugin, PluginEntry] | None:
    """`(plugin, entry)` of the experiment `plugin:ref`, or None."""
    for plugin in find(folders):
        if plugin.problem is not None:
            continue
        for entry in plugin.entries:
            if entry.kind == "experiment" and f"{plugin.name}:{entry.ref}" == ref:
                return plugin, entry
    return None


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
) -> Problem:
    """The note for a missing plugin (`key` is its name) or a missing analysis (`key` is the
    plugin and the name), and the experiments that suggest it."""
    owner = key[0]
    if len(key) == 1:
        # a plugin that offers analyses and is spelled almost alike is the likely slip
        near = difflib.get_close_matches(
            owner, [name for name, found in offered.items() if found], n=1
        )
        return Problem(
            "plugin-missing",
            {
                "plugin": owner,
                "refs": [f"{owner}:{name}" for name in names],
                "experiments": experiments,
                "nearest": near[0] if near else "",
            },
        )
    name = key[1]
    close = difflib.get_close_matches(name, offered[owner], n=1)
    return Problem(
        "analysis-missing",
        {
            "plugin": owner,
            "analysis": name,
            "refs": [f"{owner}:{name}"],
            "experiments": experiments,
            "nearest": close[0] if close else "",
        },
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
                Problem(
                    "plugin-unusable",
                    {"plugin": name, "cause": broken.problem.to_json()},
                )
            )
        known = sorted({p.name for p in plugins})
        raise PluginNotFound(Problem("no-plugin", {"plugin": name, "found": known}))
    matching = [
        entry
        for entry in plugin.entries
        if entry.kind == kind and (not entry_ref or entry.ref == entry_ref)
    ]
    if len(matching) == 1:
        return matching[0]
    if not matching:
        raise PluginNotFound(
            Problem(
                "no-entry",
                {
                    "plugin": name,
                    "kind": kind,
                    "entry": entry_ref,
                    "have": [entry.ref for entry in plugin.entries],
                },
            )
        )
    raise PluginNotFound(
        Problem(
            "many-entries",
            {"plugin": name, "kind": kind, "refs": [entry.ref for entry in matching]},
        )
    )


def _used(folder: Path, system: str) -> Plugin | None:
    """The plugin of `folder` as it is used: an author's one through its copy."""
    found = copies.shown(folder)
    if found is None:
        return _cached(folder, system)
    if found.copy is not None:
        return _cached(found.copy.folder, system) or at(found.copy.folder)
    plain = _cached(folder, system)
    return plain and dataclasses.replace(
        plain,
        entries=(),
        problem=found.problem,
        warnings=(),
        notes=(),
        home=resolved(folder),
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
        # a byte that is not UTF-8 is a mistake to report, not the end of the plugin
        text = path.read_bytes().decode("utf-8-sig", errors="replace")
    except OSError:
        return False
    try:
        tool = tomllib.loads(text).get("tool")
    except tomllib.TOMLDecodeError:
        # Cannot tell from the data; a mention of the table is enough to report it.
        return "tool.nanoapp" in text
    return isinstance(tool, dict) and "nanoapp" in tool


def _read(folder: Path, system: str) -> Plugin:
    copy = copies.copy_of(folder)
    plugin = _read_manifest(folder, system, copy.home if copy else folder)
    if copy is None:
        return plugin
    return dataclasses.replace(plugin, home=copy.home, code=copy.code)


def _read_manifest(folder: Path, system: str, home: Path) -> Plugin:
    """`home` is the folder the problems name: the one the author knows."""
    try:
        found = Manifest.read(folder)
    except (ManifestError, UnicodeDecodeError) as error:
        return Plugin(
            folder.name,
            "",
            folder,
            (),
            (),
            (),
            Problem("manifest", {"detail": str(error)}),
            (),
        )
    name = found.name or folder.name
    systems = found.systems
    warnings = ()
    if system not in systems:
        warnings = (Problem("not-declared", {"plugin": name, "system": system}),)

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
                    "not-generated",
                    {
                        "ref": ref,
                        "file": str(home / "pyproject.toml"),
                        "folder": str(home),
                    },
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


def _language_notes(name: str, entries: list[PluginEntry]) -> tuple[Problem, ...]:
    """A note when the plugin has texts in a language the app has no translation for."""
    codes: set[str] = set()
    for entry in entries:
        codes |= _languages_of(entry.spec.to_data())
    unknown = sorted(codes - set(APP_LANGUAGES))
    if not unknown:
        return ()
    return (
        Problem(
            "language",
            {"plugin": name, "languages": unknown, "app": list(APP_LANGUAGES)},
        ),
    )
