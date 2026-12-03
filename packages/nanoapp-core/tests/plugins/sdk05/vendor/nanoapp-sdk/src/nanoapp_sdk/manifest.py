"""The manifest: ``[tool.nanoapp]`` in a plugin folder's ``pyproject.toml``.

Reading and checking values work on the text alone and never import the plugin.
Only ``declared_from_code``, ``sync``, ``check`` and ``check_plugin`` load its code.
"""

from __future__ import annotations

import copy
import importlib
import re
import sys
import tomllib
from pathlib import Path

from nanoapp_sdk.experiment import Plot

__all__ = [
    "BEGIN",
    "END",
    "ManifestError",
    "check",
    "check_plugin",
    "declared_from_code",
    "describe",
    "load",
    "read",
    "render",
    "sync",
]

BEGIN = '# >>> nanoapp: written by "python -m nanoapp_sdk sync". Do not edit.'
END = "# <<< nanoapp"
SYSTEMS = ("windows", "linux", "macos")

_KEYS = ("entries", "systems", "requires", "declared")
_REQUIRES_KEYS = ("name", "why", "url")
_ENTRY = re.compile(r"[^\W\d]\w*(\.[^\W\d]\w*)*:[^\W\d]\w*")
_ADVICE = (
    'Run "python -m nanoapp_sdk sync" to rewrite the generated part of pyproject.toml.'
)


class ManifestError(ValueError):
    """The manifest cannot be used. The message names the file and the key.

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
        ...     try:
        ...         manifest.read(folder)
        ...     except manifest.ManifestError:
        ...         print("no pyproject.toml in this folder")
        no pyproject.toml in this folder
    """


def read(folder) -> dict:
    """Return ``[tool.nanoapp]`` of ``folder/pyproject.toml`` as plain data, checked.

    The result has ``name`` and ``version`` (from ``[project]``), ``entries``, ``systems``
    (all three when left out), ``requires`` (a list of dicts with ``name`` and optionally
    ``why`` and ``url``) and ``declared`` (a list, empty before the first sync).
    In each experiment block of ``declared``, ``plots`` holds a list ``[x, y]`` for a
    plain pair and a dict ``{"x", "y", "log_x"?, "log_y"?}`` for a plot with options
    (only the true ones): read as written, so a manifest of SDK 0.4.0 has pairs only.

    ``ManifestError`` naming the key: no file, no ``[tool.nanoapp]``, ``entries`` missing,
    empty or not ``"module:object"`` text, an unknown system, a ``requires`` item without
    ``name``, any unknown or misspelt key (in ``[tool.nanoapp]`` or in a ``requires`` item).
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
        ...     data = manifest.read(folder)
        >>> data["name"], data["entries"]
        ('demo', ['demo_plugin:demo'])
    """
    path = _pyproject(folder)
    try:
        with open(path, "rb") as handle:
            data = tomllib.load(handle)
    except FileNotFoundError:
        raise ManifestError(f"{path}: the file does not exist") from None
    except OSError as error:
        raise ManifestError(f"{path}: cannot be read ({error})") from None
    except tomllib.TOMLDecodeError as error:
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


def describe(entry: str, obj) -> dict:
    """Return the ``declared`` block of one entry, from its ``__nanoapp__``.

    An experiment: ``entry``, ``kind``, ``name``, ``roles`` (``[{"name", "kind"}]``, the
    kind being the kind class's name), ``columns`` (``[{"name", "unit", "label"?}]``, the label only for a column that gave one), ``plots``
    (``[x, y]`` for a plain pair, ``{"x", "y", "log_x"?, "log_y"?}`` with only the true
    options for a ``Plot`` that has some), ``in_name`` (a list of parameter names, left out when empty),
    ``parameters``. A driver: ``entry``, ``kind``, ``name``, ``roles`` (a
    list of kind class names) and ``channels``, then ``simulated`` and ``discover`` (each
    ``true``, and left out when not: a driver that says neither keeps the block it
    always had). Keys in that order.

    Example:

        >>> from nanoapp_sdk import experiment, manifest
        >>> @experiment(name="Demo", columns={"x": "V"})
        ... def demo(run):
        ...     run.emit(x=1.0)
        >>> block = manifest.describe("demo_plugin:demo", demo)
        >>> list(block)
        ['entry', 'kind', 'name', 'roles', 'columns', 'plots', 'parameters']
        >>> block["columns"]
        [{'name': 'x', 'unit': 'V'}]
    """
    spec = obj.__nanoapp__
    if spec.kind == "experiment":
        block = {
            "entry": entry,
            "kind": "experiment",
            "name": spec.name,
            "roles": [{"name": n, "kind": kind.__name__} for n, kind in spec.roles],
            "columns": [_column(spec, n, unit) for n, unit in spec.columns.items()],
            "plots": [_plot(plot) for plot in spec.plots],
        }
        if spec.in_name:
            block["in_name"] = list(spec.in_name)
        block["parameters"] = [copy.deepcopy(dict(p)) for p in spec.parameters]
        return block
    block = {
        "entry": entry,
        "kind": "driver",
        "name": spec.name,
        "kinds": [kind.__name__ for kind in spec.kinds],
        "channels": [str(channel) for channel in spec.channels],
    }
    if spec.simulated:
        block["simulated"] = True
    if callable(getattr(spec.cls, "discover", None)):
        block["discover"] = True
    return block


def _column(spec, name: str, unit: str) -> dict:
    """A column written: name and unit, then its label when it has one."""
    block = {"name": name, "unit": unit}
    if name in spec.column_labels:
        block["label"] = copy.deepcopy(spec.column_labels[name])
    return block


def _plot(plot) -> list | dict:
    """A plot as written: the pair ``[x, y]``, or a table of its true options."""
    if isinstance(plot, Plot):
        block = {"x": plot.x, "y": plot.y}
        if plot.log_x:
            block["log_x"] = True
        if plot.log_y:
            block["log_y"] = True
        return block
    return [plot[0], plot[1]]


def declared_from_code(folder) -> list:
    """Import every entry of the manifest and return their ``declared`` blocks.

    The folder is put first on ``sys.path`` for the import. ``ManifestError`` when a
    module cannot be imported, a name is not in it, or the object is neither an
    experiment nor a driver; the message names the entry.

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
        ...     blocks = manifest.declared_from_code(folder)
        >>> [(block["entry"], block["kind"]) for block in blocks]
        [('demo_plugin:demo', 'experiment')]
    """
    return [describe(entry, obj) for entry, obj in load(folder).items()]


def load(folder) -> dict:
    """Import every entry of the manifest and return ``{entry: object}``, in order.

    The import is fresh and leaves nothing behind: see ``declared_from_code``, which
    raises the same ``ManifestError``. Code the objects import later, while they run,
    no longer finds the plugin folder on ``sys.path``.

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
        ...     loaded = manifest.load(folder)
        >>> list(loaded)
        ['demo_plugin:demo']
        >>> loaded["demo_plugin:demo"].__nanoapp__.name
        'Demo'
    """
    path = _pyproject(folder)
    entries = read(folder)["entries"]
    root = Path(folder).resolve()
    saved_path = list(sys.path)
    saved_modules = dict(sys.modules)
    saved_bytecode = sys.dont_write_bytecode
    loaded_objects = {}
    try:
        sys.dont_write_bytecode = True  # a rewritten file must never meet a stale .pyc
        sys.path.insert(0, str(root))
        for entry in entries:
            module_name, _, name = entry.partition(":")
            top = module_name.split(".")[0]
            for loaded in list(sys.modules):
                if (
                    loaded == top
                    or loaded.startswith(top + ".")
                    or _inside(sys.modules[loaded], root)
                ):
                    del sys.modules[loaded]
            importlib.invalidate_caches()
            try:
                module = importlib.import_module(module_name)
            except Exception as error:
                raise ManifestError(
                    f"{path}: entry '{entry}' cannot be imported "
                    f"({type(error).__name__}: {error})"
                ) from None
            if not hasattr(module, name):
                raise ManifestError(
                    f"{path}: entry '{entry}': there is no '{name}' in '{module_name}'"
                )
            obj = getattr(module, name)
            kind = getattr(getattr(obj, "__nanoapp__", None), "kind", None)
            if kind not in ("experiment", "driver"):
                raise ManifestError(
                    f"{path}: entry '{entry}' is neither an @experiment nor a @driver"
                )
            loaded_objects[entry] = obj
    finally:
        sys.dont_write_bytecode = saved_bytecode
        sys.path[:] = saved_path
        for loaded in list(sys.modules):
            if loaded not in saved_modules and _inside(sys.modules[loaded], root):
                del sys.modules[loaded]
        for loaded, module in saved_modules.items():
            sys.modules[loaded] = module
    return loaded_objects


def render(declared: list) -> str:
    """Return the generated part as TOML text, from ``BEGIN`` to ``END`` inclusive.

    One ``[[tool.nanoapp.declared]]`` table per entry; lists of tables are written one
    inline table per line, as on the spec page. Reading the text back with ``tomllib``
    gives ``declared`` again.

    Example:

        >>> import tomllib
        >>> from nanoapp_sdk import experiment, manifest
        >>> @experiment(name="Demo", columns={"x": "V"})
        ... def demo(run):
        ...     run.emit(x=1.0)
        >>> block = manifest.describe("demo_plugin:demo", demo)
        >>> text = manifest.render([block])
        >>> lines = text.splitlines()
        >>> lines[0] == manifest.BEGIN, lines[-1] == manifest.END
        (True, True)
        >>> tomllib.loads(text)["tool"]["nanoapp"]["declared"] == [block]
        True
    """
    lines = [BEGIN]
    for number, block in enumerate(declared):
        if number:
            lines.append("")
        lines.append("[[tool.nanoapp.declared]]")
        for key, value in block.items():
            if (
                isinstance(value, list)
                and value
                and all(isinstance(item, dict) for item in value)
            ):
                lines.append(f"{_key(key)} = [")
                lines.extend(f"  {_value(item)}," for item in value)
                lines.append("]")
            else:
                lines.append(f"{_key(key)} = {_value(value)}")
    lines.append(END)
    return "\n".join(lines) + "\n"


def sync(folder) -> bool:
    """Rewrite the generated part of ``pyproject.toml`` from the code.

    Everything outside the two marker lines is left byte for byte as it was. With no
    markers yet, the part is added at the end. Returns True if the file changed.
    ``ManifestError`` if only one marker is there, or a ``declared`` table is written
    outside the markers.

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
        ...     first = manifest.sync(folder)
        ...     second = manifest.sync(folder)
        >>> first, second
        (True, False)
    """
    path = _pyproject(folder)
    text = _text(path)
    span = _markers(path, text)
    code = declared_from_code(folder)
    eol = "\r\n" if "\r\n" in text else "\n"
    block = render(code).replace("\n", eol)
    if span is None:
        if text and not text.endswith("\n"):
            text += eol
        new = (text + eol if text else "") + block
    else:
        if read(folder)["declared"] == code:
            return False
        start, end = span
        new = text[:start] + block + text[end:]
    path.write_bytes(new.encode("utf-8"))
    return True


def check(folder) -> list:
    """Return what is wrong, as a list of plain sentences; empty when all is well.

    Changes nothing. Reports a mistake in the author's part, an entry that cannot be
    loaded, and every difference between the generated part and the code (naming the
    entry and what differs), ending with the advice to run ``python -m nanoapp_sdk sync``.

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
        ...     before = manifest.check(folder)
        ...     changed = manifest.sync(folder)
        ...     after = manifest.check(folder)
        >>> bool(before), after
        (True, [])
    """
    path = _pyproject(folder)
    try:
        data = read(folder)
        _markers(path, _text(path))
        code = declared_from_code(folder)
    except ManifestError as error:
        return [str(error)]

    written = data["declared"]
    if written == code:
        return []
    problems = []
    if not written:
        problems.append(f"{path}: the generated part is missing")
    by_entry = {block.get("entry"): block for block in written}
    for block in code:
        entry = block["entry"]
        if entry not in by_entry:
            if written:
                problems.append(f"{entry}: is not in the generated part")
            continue
        problems.extend(_differences(entry, by_entry[entry], block))
    in_code = {block["entry"] for block in code}
    for entry in by_entry:
        if entry not in in_code:
            problems.append(f"{entry}: is in the generated part but not in 'entries'")
    if not problems:
        problems.append("the entries of the generated part are in another order")
    problems.append(_ADVICE)
    return problems


def check_plugin(folder=None) -> None:
    """The one-line test every plugin carries: fail if ``check`` finds anything.

    ``folder`` defaults to the folder of the test file that calls it. Raises
    ``AssertionError`` listing the problems.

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
        ...     try:
        ...         manifest.check_plugin(folder)
        ...     except AssertionError:
        ...         print("the generated part is out of date")
        ...     changed = manifest.sync(folder)
        ...     manifest.check_plugin(folder)
        the generated part is out of date
    """
    if folder is None:
        folder = Path(sys._getframe(1).f_code.co_filename).parent
    problems = check(folder)
    if problems:
        raise AssertionError(
            "the plugin manifest has problems:\n- " + "\n- ".join(problems)
        )


def _pyproject(folder) -> Path:
    return Path(folder) / "pyproject.toml"


def _inside(module, root: Path) -> bool:
    """True if the module's file (or one of its package folders) lies inside ``root``."""
    try:
        places = [getattr(module, "__file__", None), *getattr(module, "__path__", ())]
        for place in places:
            if place:
                resolved = Path(place).resolve()
                if (
                    resolved.is_relative_to(root)
                    and "site-packages" not in resolved.parts
                ):
                    return True
        return False
    except Exception:
        return False


def _text(path: Path) -> str:
    try:
        return path.read_bytes().decode("utf-8")
    except FileNotFoundError:
        raise ManifestError(f"{path}: the file does not exist") from None
    except (OSError, UnicodeDecodeError) as error:
        raise ManifestError(f"{path}: cannot be read as UTF-8 ({error})") from None


def _markers(path: Path, text: str):
    """Return ``(start, end)`` offsets of the generated part, or None if there is none.

    The span runs from the start of the BEGIN line to the end of the END line, its line
    break included. ``ManifestError`` for a lone marker or a ``declared`` outside.
    """
    begins, ends = [], []
    offset = 0
    for line in _lines(text):
        content = line.strip()
        if content == BEGIN:
            begins.append(offset)
        elif content == END:
            ends.append(offset + len(line))
        offset += len(line)
    if len(begins) != len(ends) or len(begins) > 1 or (begins and begins[0] > ends[0]):
        raise ManifestError(
            f"{path}: the nanoapp markers are damaged; there must be exactly one "
            f"'{BEGIN}' line followed by one '{END}' line, or none"
        )
    span = (begins[0], ends[0]) if begins else None
    outside = text if span is None else text[: span[0]] + text[span[1] :]
    try:
        data = tomllib.loads(outside)
    except tomllib.TOMLDecodeError as error:
        raise ManifestError(f"{path}: is not valid TOML ({error})") from None
    nano = data.get("tool", {}).get("nanoapp", {})
    if isinstance(nano, dict) and "declared" in nano:
        raise ManifestError(
            f"{path}: 'declared' is written outside the nanoapp markers; "
            "delete it and run python -m nanoapp_sdk sync"
        )
    return span


def _lines(text: str) -> list:
    """Split at ``\\n`` only, keeping the line breaks (``splitlines`` splits on more)."""
    parts = text.split("\n")
    lines = [part + "\n" for part in parts[:-1]]
    if parts[-1]:
        lines.append(parts[-1])
    return lines


def _differences(entry: str, old: dict, new: dict) -> list:
    problems = []
    for key in dict.fromkeys([*old, *new]):
        if old.get(key) == new.get(key):
            continue
        if key != "parameters":
            problems.append(f"{entry}: {key} differs")
            continue
        before = {p.get("name"): p for p in old.get(key, [])}
        after = {p.get("name"): p for p in new.get(key, [])}
        for name in dict.fromkeys([*before, *after]):
            if name not in after:
                problems.append(f"{entry}: parameter '{name}' is no longer in the code")
            elif name not in before:
                problems.append(f"{entry}: parameter '{name}' is new in the code")
            elif before[name] != after[name]:
                what = [
                    f"{field}: {before[name].get(field)!r} written, "
                    f"{after[name].get(field)!r} in the code"
                    for field in dict.fromkeys([*before[name], *after[name]])
                    if before[name].get(field) != after[name].get(field)
                ]
                problems.append(
                    f"{entry}: parameter '{name}' differs ({'; '.join(what)})"
                )
        if list(before) != list(after) and set(before) == set(after):
            problems.append(f"{entry}: the parameters are in another order")
    return problems


_ESCAPES = {'"': '\\"', "\\": "\\\\", "\b": "\\b", "\t": "\\t", "\n": "\\n"}
_ESCAPES.update({"\f": "\\f", "\r": "\\r"})


def _string(text: str) -> str:
    out = []
    for char in text:
        if char in _ESCAPES:
            out.append(_ESCAPES[char])
        elif ord(char) < 0x20 or ord(char) == 0x7F:
            out.append(f"\\u{ord(char):04x}")
        else:
            out.append(char)
    return '"' + "".join(out) + '"'


def _key(key: str) -> str:
    return key if re.fullmatch(r"[A-Za-z0-9_-]+", key) else _string(key)


def _value(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        text = repr(value)
        return text if any(c in text for c in ".en") else text + ".0"
    if isinstance(value, str):
        return _string(value)
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(_value(item) for item in value) + "]"
    if isinstance(value, dict):
        if not value:
            return "{}"
        pairs = ", ".join(f"{_key(k)} = {_value(v)}" for k, v in value.items())
        return "{ " + pairs + " }"
    raise TypeError(f"cannot write {value!r} as TOML")
