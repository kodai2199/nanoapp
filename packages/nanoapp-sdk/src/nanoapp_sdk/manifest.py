"""The manifest of a plugin as the core reads it: ``[tool.nanoapp]`` in its ``pyproject.toml``.

Reading and checking work on text alone and never load the plugin. The generated block
holds the specs of ``nanoapp_sdk.spec``; ``nanoapp_sdk.tooling.manifest`` writes it.
"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

from nanoapp_sdk.spec import ManifestError, Spec, spec_from_data

__all__ = ["Manifest"]

SYSTEMS = ("windows", "linux", "macos")

_KEYS = ("entries", "systems", "requires", "declared")
_REQUIRES_KEYS = ("name", "why", "url")
_ENTRY = re.compile(r"[^\W\d]\w*(\.[^\W\d]\w*)*:[^\W\d]\w*")
ADVICE = 'Run "uv run python -m nanoapp_sdk sync" to rewrite the generated part of pyproject.toml.'


@dataclass(frozen=True)
class Manifest:
    """A plugin's manifest as data: the author's part and one spec per entry.

    ``read`` takes a plugin folder, ``from_data`` what ``read`` of this module gives.
    Both refuse a damaged or out-of-date generated block with ``ManifestError``.
    ``spec(entry)`` is None for an entry the generated part does not hold yet.

    Example:

        >>> import pathlib, tempfile
        >>> from nanoapp_sdk import manifest
        >>> project = "\\n".join(
        ...     ["[project]", 'name = "demo"', 'version = "0.1.0"', "[tool.nanoapp]"]
        ...     + ['entries = ["demo_plugin:demo"]']
        ... )
        >>> with tempfile.TemporaryDirectory() as folder:
        ...     _ = (pathlib.Path(folder) / "pyproject.toml").write_text(project)
        ...     found = manifest.Manifest.read(folder)
        >>> found.name, found.entries, found.spec("demo_plugin:demo")
        ('demo', ('demo_plugin:demo',), None)
    """

    name: str
    version: str
    entries: tuple[str, ...]
    systems: tuple[str, ...]
    requires: tuple[dict, ...]
    specs: tuple[Spec, ...]

    def spec(self, entry: str) -> Spec | None:
        return next((s for s in self.specs if s.entry == entry), None)

    @classmethod
    def from_data(cls, data: dict) -> Manifest:
        specs = []
        for block in data["declared"]:
            try:
                specs.append(spec_from_data(block))
            except ManifestError as error:
                raise ManifestError(f"generated part {error}. {ADVICE}") from None
        return cls(
            name=str(data["name"]),
            version=str(data["version"]),
            entries=tuple(data["entries"]),
            systems=tuple(data["systems"]),
            requires=tuple(dict(item) for item in data["requires"]),
            specs=tuple(specs),
        )

    @classmethod
    def read(cls, folder) -> Manifest:
        """The manifest of ``folder/pyproject.toml``; the plugin's code is not imported."""
        data = read_table(folder)
        try:
            return cls.from_data(data)
        except ManifestError as error:
            raise ManifestError(f"{pyproject_path(folder)}: {error}") from None


def read_table(folder) -> dict:
    """Return ``[tool.nanoapp]`` of ``folder/pyproject.toml`` as plain data, checked.

    The result has ``name`` and ``version`` (from ``[project]``), ``entries``, ``systems``
    (all three when left out), ``requires`` (a list of dicts with ``name`` and optionally
    ``why`` and ``url``) and ``declared`` (a list, empty before the first sync).
    In each experiment block of ``declared``, ``plots`` holds a list ``[x, y]`` for a
    plain pair and a dict ``{"x", "y", "log_x"?, "log_y"?}`` for a plot with options
    (only the true ones): read as written.

    ``ManifestError`` naming the key: no file, no ``[tool.nanoapp]``, ``entries`` missing,
    empty or not ``"module:object"`` text, an unknown system, a ``requires`` item without
    ``name``, any unknown or misspelt key (in ``[tool.nanoapp]`` or in a ``requires`` item), a
    a generated block is not checked: ``Manifest.read`` does that.
    The plugin's code is not imported.

    Example:

        >>> import pathlib, tempfile
        >>> from nanoapp_sdk import manifest
        >>> code = '''
        ... from nanoapp_sdk import experiment
        ...
        ... @experiment(name="Demo", columns={"x": "V"})
        ... def demo(run):
        ...     run.emit(x=1.0)
        ... '''
        >>> project = '''
        ... [project]
        ... name = "demo"
        ... version = "0.1.0"
        ...
        ... [tool.nanoapp]
        ... entries = ["demo_plugin:demo"]
        ... '''
        >>> def make(folder):
        ...     _ = (pathlib.Path(folder) / "demo_plugin.py").write_text(code)
        ...     _ = (pathlib.Path(folder) / "pyproject.toml").write_text(project)

        >>> with tempfile.TemporaryDirectory() as folder:
        ...     make(folder)
        ...     data = manifest.read_table(folder)
        >>> data["name"], data["entries"]
        ('demo', ['demo_plugin:demo'])
    """
    path = pyproject_path(folder)
    try:
        data = tomllib.loads(path.read_bytes().decode("utf-8-sig"))
    except FileNotFoundError:
        raise ManifestError(f"{path}: the file does not exist") from None
    except OSError as error:
        raise ManifestError(f"{path}: cannot be read ({error})") from None
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as error:
        raise ManifestError(f"{path}: is not valid TOML ({error})") from None

    tool = data.get("tool")
    nano = tool.get("nanoapp") if isinstance(tool, dict) else None
    if not isinstance(nano, dict):
        raise ManifestError(f"{path}: the [tool.nanoapp] table is missing")
    for key in nano:
        if key not in _KEYS:
            raise ManifestError(
                f"{path}: unknown key '{key}' in [tool.nanoapp]; "
                f"the keys are {', '.join(_KEYS)}"
            )

    entries = nano.get("entries")
    if "entries" not in nano:
        raise ManifestError(f"{path}: 'entries' is missing in [tool.nanoapp]")
    if not isinstance(entries, list) or not entries:
        raise ManifestError(
            f"{path}: 'entries' must be a non-empty list such as [\"module:object\"]"
        )
    for entry in entries:
        if not isinstance(entry, str) or not _ENTRY.fullmatch(entry):
            raise ManifestError(
                f"{path}: entry {entry!r} in 'entries' must be text like "
                '"module:object"'
            )

    systems = nano.get("systems", list(SYSTEMS))
    if not isinstance(systems, list):
        raise ManifestError(f"{path}: 'systems' must be a list of {', '.join(SYSTEMS)}")
    for system in systems:
        if system not in SYSTEMS:
            raise ManifestError(
                f"{path}: unknown system {system!r} in 'systems'; "
                f"use {', '.join(SYSTEMS)}"
            )

    requires = nano.get("requires", [])
    if not isinstance(requires, list) or not all(isinstance(r, dict) for r in requires):
        raise ManifestError(f"{path}: 'requires' must be a list of tables")
    for item in requires:
        for key in item:
            if key not in _REQUIRES_KEYS:
                raise ManifestError(
                    f"{path}: unknown key '{key}' in a 'requires' item; "
                    f"the keys are {', '.join(_REQUIRES_KEYS)}"
                )
        if not isinstance(item.get("name"), str) or not item["name"].strip():
            raise ManifestError(f"{path}: a 'requires' item needs its 'name'")
        for key in ("why", "url"):
            if key in item and not isinstance(item[key], str):
                raise ManifestError(f"{path}: '{key}' of a 'requires' item is text")

    declared = nano.get("declared", [])
    if not isinstance(declared, list) or not all(isinstance(d, dict) for d in declared):
        raise ManifestError(f"{path}: 'declared' must be a list of tables")
    project = data.get("project")
    project = project if isinstance(project, dict) else {}
    return {
        "name": project.get("name", ""),
        "version": project.get("version", ""),
        "entries": list(entries),
        "systems": list(systems),
        "requires": [dict(item) for item in requires],
        "declared": declared,
    }


def pyproject_path(folder) -> Path:
    return Path(folder) / "pyproject.toml"
