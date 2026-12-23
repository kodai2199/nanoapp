"""The manifest: ``[tool.nanoapp]`` in a plugin folder's ``pyproject.toml``.

Reading and checking values work on the text alone and never import the plugin.
Only ``declared_from_code``, ``sync``, ``check`` and ``check_plugin`` load its code.
"""

from __future__ import annotations

import difflib
import importlib
import re
import sys
import tomllib
import traceback
from dataclasses import replace
from pathlib import Path

from nanoapp_sdk._text import plain
from nanoapp_sdk.declare._signature import declared_kind
from nanoapp_sdk.manifest import ADVICE, Manifest, pyproject_path, read_table
from nanoapp_sdk.spec import ManifestError
from nanoapp_sdk.tooling import strings

__all__ = [
    "BEGIN",
    "END",
    "block_of",
    "check",
    "check_plugin",
    "declared_from_code",
    "load",
    "render",
    "sync",
    "warnings",
]

BEGIN = '# >>> nanoapp: written by "python -m nanoapp_sdk sync". Do not edit.'
END = "# <<< nanoapp"
_THEN_SYNC = " and run python -m nanoapp_sdk sync"
MAX_FIELDS = 8  # fields one heading holds before ``check`` says to split it


class _EntryMissing(ManifestError):
    """The module or the object an entry names is not in the plugin."""

    def __init__(self, path: Path, entry: str):
        # the generated part repeats each entry: only the author's lines count
        number, generated = 0, False
        for at, line in enumerate(_lines(_text(path)), 1):
            generated = line.strip() != END and (generated or line.strip() == BEGIN)
            if not generated and (f'"{entry}"' in line or f"'{entry}'" in line):
                number = at
                break
        self.line, self.entry = number or 1, entry
        super().__init__(
            f"{path.name}, line {self.line}: “{entry}” is not in the plugin. "
            "If you renamed it, write the new name there."
        )


def _demo_plugin(folder) -> None:
    """Write a one-experiment plugin into `folder`, for the examples in these docstrings."""
    root = Path(folder)
    (root / "demo_plugin.py").write_text(
        "from nanoapp_sdk import experiment\n\n"
        '@experiment(name="Demo", columns={"x": "V"})\n'
        "def demo(run):\n"
        "    run.emit(x=1.0)\n"
    )
    (root / "pyproject.toml").write_text(
        '[project]\nname = "demo"\nversion = "0.1.0"\n\n'
        '[tool.nanoapp]\nentries = ["demo_plugin:demo"]\n'
    )


def block_of(entry: str, obj) -> dict:
    """The block that declares one entry, from its ``__nanoapp__``: ``spec.to_data()``
    (see ``nanoapp_sdk.spec``) under the entry's own name.

    Example:

        >>> from nanoapp_sdk import experiment
        >>> from nanoapp_sdk.tooling import manifest
        >>> @experiment(name="Demo", columns={"x": "V"})
        ... def demo(run):
        ...     run.emit(x=1.0)
        >>> block = manifest.block_of("demo_plugin:demo", demo)
        >>> list(block)
        ['entry', 'kind', 'format', 'name', 'roles', 'columns', 'plots', 'parameters']
        >>> block["columns"]
        [{'name': 'x', 'unit': 'V', 'label': 'X'}]
    """
    return replace(obj.__nanoapp__.spec, entry=entry).to_data()


def declared_from_code(folder, loading=None) -> list:
    """Import every entry of the manifest and return their ``declared`` blocks.

    The folder is put first on ``sys.path`` for the import. ``ManifestError`` when a
    module cannot be imported, a name is not in it, or the object is neither an
    experiment nor a driver; the message names the entry. The plugin's ``strings.toml``, when
    it has one, is merged into the blocks (see ``nanoapp_sdk.tooling.strings``).

    Example:

        >>> import tempfile
        >>> from nanoapp_sdk.tooling import manifest
        >>> with tempfile.TemporaryDirectory() as folder:
        ...     _demo_plugin(folder)
        ...     blocks = manifest.declared_from_code(folder)
        >>> [(block["entry"], block["kind"]) for block in blocks]
        [('demo_plugin:demo', 'experiment')]
    """
    objects = load(folder, loading)
    _check_analysis_ids(objects, read_table(folder)["name"], pyproject_path(folder))
    blocks = [block_of(entry, obj) for entry, obj in objects.items()]
    return strings.merge(blocks, strings.read(folder), folder)


def _check_analysis_ids(objects: dict, plugin: str, path: Path) -> None:
    """``ManifestError`` when two analyses of the plugin are called alike (an analysis is
    named by its function name), or an experiment suggests an analysis of this plugin
    that is not there or writes this plugin's name in front of it."""
    names: dict[str, str] = {}
    for entry, obj in objects.items():
        if obj.__nanoapp__.spec.kind == "analysis":
            name = entry.partition(":")[2]
            if name in names:
                raise ManifestError(
                    f"{path}: the analyses '{names[name]}' and '{entry}' are both called "
                    f"'{name}'; an experiment names an analysis by its function name, so "
                    "rename one"
                )
            names[name] = entry
    for entry, obj in objects.items():
        for wanted in getattr(obj.__nanoapp__.spec, "analyses", ()):
            owner, colon, name = wanted.rpartition(":")
            if colon and _fold(owner) != _fold(plugin):
                continue  # another plugin: the core finds it, or skips it
            if colon:
                spelled = (
                    "" if owner == plugin else f" ('{owner}' is spelled '{plugin}')"
                )
                raise ManifestError(
                    f"{path}: entry '{entry}': analyses lists '{wanted}'; an analysis of "
                    f"this plugin{spelled} is written '{name}' alone"
                )
            if name not in names:
                near = difflib.get_close_matches(name, names, n=1)
                hint = f"; did you mean '{near[0]}'?" if near else ""
                raise ManifestError(
                    f"{path}: entry '{entry}': analyses lists '{wanted}', but this plugin "
                    f"declares no analysis of that name{hint}"
                )


def _fold(name: str) -> str:
    """`name` without case, and with `_` as `-`: how near two plugin names are."""
    return name.lower().replace("_", "-")


def load(folder, loading=None) -> dict:
    """Import every entry of the manifest and return ``{entry: object}``, in order.

    The import is fresh and leaves nothing behind: see ``declared_from_code``, which
    raises the same ``ManifestError``. `loading` is told each module before it is
    imported. Code the objects import later, while they run,
    no longer finds the plugin folder on ``sys.path``.

    Example:

        >>> import tempfile
        >>> from nanoapp_sdk.tooling import manifest
        >>> with tempfile.TemporaryDirectory() as folder:
        ...     _demo_plugin(folder)
        ...     loaded = manifest.load(folder)
        >>> list(loaded)
        ['demo_plugin:demo']
        >>> loaded["demo_plugin:demo"].__nanoapp__.spec.name
        'Demo'
    """
    path = pyproject_path(folder)
    entries = read_table(folder)["entries"]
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
            if loading is not None:
                loading(module_name)
            try:
                module = importlib.import_module(module_name)
                found = hasattr(module, name)
                obj = getattr(module, name, None)
            except KeyboardInterrupt:
                raise
            except BaseException as error:  # a plugin may also call exit()
                missing = getattr(error, "name", None)
                if isinstance(error, ModuleNotFoundError) and missing:
                    if f"{module_name}.".startswith(f"{missing}."):
                        raise _EntryMissing(path, entry) from None
                raise ManifestError(_mistake(error, root, module_name)) from None
            if not found:
                raise _EntryMissing(path, entry)
            kind = declared_kind(obj)
            if kind not in ("experiment", "analysis", "driver"):
                raise ManifestError(
                    f"{path}: entry '{entry}' is neither an @experiment, an @analysis nor a @driver"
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
        >>> from nanoapp_sdk import experiment
        >>> from nanoapp_sdk.tooling import manifest
        >>> @experiment(name="Demo", columns={"x": "V"})
        ... def demo(run):
        ...     run.emit(x=1.0)
        >>> block = manifest.block_of("demo_plugin:demo", demo)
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


def sync(folder, loading=None) -> bool:
    """Rewrite the generated part of ``pyproject.toml`` from the code.

    Everything outside the two marker lines is left byte for byte as it was. With no
    markers yet, the part is added at the end. Returns True if the file changed.
    ``ManifestError`` if only one marker is there, or a ``declared`` table is written
    outside the markers.

    Example:

        >>> import tempfile
        >>> from nanoapp_sdk.tooling import manifest
        >>> with tempfile.TemporaryDirectory() as folder:
        ...     _demo_plugin(folder)
        ...     first = manifest.sync(folder)
        ...     second = manifest.sync(folder)
        >>> first, second
        (True, False)
    """
    path = pyproject_path(folder)
    text = _text(path)
    span = _markers(path, text)
    code = declared_from_code(folder, loading)
    eol = "\r\n" if "\r\n" in text else "\n"
    block = render(code).replace("\n", eol)
    if span is None:
        if text and not text.endswith("\n"):
            text += eol
        new = (text + eol if text else "") + block
    else:
        if read_table(folder)["declared"] == code:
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

        >>> import tempfile
        >>> from nanoapp_sdk.tooling import manifest
        >>> with tempfile.TemporaryDirectory() as folder:
        ...     _demo_plugin(folder)
        ...     before = manifest.check(folder)
        ...     changed = manifest.sync(folder)
        ...     after = manifest.check(folder)
        >>> bool(before), after
        (True, [])
    """
    path = pyproject_path(folder)
    try:
        written = [spec.to_data() for spec in Manifest.read(folder).specs]
        _markers(path, _text(path))
        code = declared_from_code(folder)
    except ManifestError as error:
        return [str(error)]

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
    problems.append(ADVICE)
    return problems


def warnings(folder) -> list:
    """Plain sentences about forms that work but read badly; ``check`` prints them, never fails.

    A heading of more than ``MAX_FIELDS`` fields, and a label that two fields share
    under one heading (or both under none). Changes nothing.

    Example:

        >>> import tempfile
        >>> from nanoapp_sdk.tooling import manifest
        >>> with tempfile.TemporaryDirectory() as folder:
        ...     _demo_plugin(folder)
        ...     manifest.warnings(folder)
        []
    """
    notes = []
    for block in declared_from_code(folder):
        under = {}  # heading text ("" for none) -> the labels of its fields
        for field in block.get("parameters", ()):
            under.setdefault(plain(field.get("heading", "")), []).append(
                plain(field.get("label", field["name"]))
            )
        for heading, labels in under.items():
            if len(labels) > MAX_FIELDS:
                notes.append(
                    f"{block['entry']}: split «{heading}» into smaller headings "
                    f"({len(labels)} fields; {MAX_FIELDS} read well)"
                )
            where = f"under «{heading}»" if heading else "with no heading"
            for label in sorted({x for x in labels if labels.count(x) > 1}):
                notes.append(
                    f"{block['entry']}: the label «{label}» is on {labels.count(label)} "
                    f"fields {where}; give each its own"
                )
    return notes


def check_plugin(folder=None) -> None:
    """The one-line test every plugin carries: fail if ``check`` finds anything.

    ``folder`` defaults to the folder of the test file that calls it. Raises
    ``AssertionError`` listing the problems.

    Example:

        >>> import tempfile
        >>> from nanoapp_sdk.tooling import manifest
        >>> with tempfile.TemporaryDirectory() as folder:
        ...     _demo_plugin(folder)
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


def _mistake(error: BaseException, root: Path, module_name: str) -> str:
    """``<file>:<line>: <Type>: <message>``, at the innermost line of the plugin's own code."""
    lines = [
        (f.f_code.co_filename, n) for f, n in traceback.walk_tb(error.__traceback__)
    ]
    message = ""
    if isinstance(error, SyntaxError):
        lines.append((error.filename, error.lineno))
        message = error.msg
    elif error.args not in ((), (None,)):
        try:
            message = str(error)
        except Exception:
            pass
    where = module_name.replace(".", "/") + ".py"
    file = where
    if found := _own_line(reversed(lines), root):
        file, number = found
        where = f"{file}:{number}" if number else file
    message = " ".join(str(message).split())[:500]
    if re.match(rf"{re.escape(Path(file).name)}:\d", message):
        return message  # a DeclarationError says its own place
    return ": ".join(part for part in (where, type(error).__name__, message) if part)


def _own_line(lines, root: Path) -> tuple | None:
    """``(file, line)`` of the first of ``lines`` that is in the plugin's own code."""
    for filename, number in lines:
        path = Path(filename or "").resolve()
        # "<frozen ...>" resolves into the current folder; the author's .venv is not the plugin
        if path.is_relative_to(root) and path.is_file():
            if "site-packages" not in path.parts:
                return path.relative_to(root).as_posix(), number
    return None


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
            f"{path}: 'declared' is written outside the nanoapp markers; delete it"
            + _THEN_SYNC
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
