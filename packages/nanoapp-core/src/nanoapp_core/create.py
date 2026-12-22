"""A new plugin made from one of the examples: the name it takes, the three files and where its
SDK comes from. Creating is all or nothing: the files are written into a hidden folder beside the
target, which takes the target's name only when they are all there.
"""

import errno
import json
import os
import re
import secrets
import shutil
import unicodedata
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from importlib.metadata import version
from pathlib import Path

import nanoapp_sdk
from nanoapp_core import store
from nanoapp_core.errors import Refused
from nanoapp_sdk.problem import Problem

__all__ = [
    "EXAMPLES",
    "Example",
    "check_name",
    "create",
    "plugin_name",
    "sdk_source",
]

FOLDER = Path(__file__).parent / "examples"
# Written by scripts/build_release.py into the wheels of a release only.
ADDRESS = "sdk-address.txt"
# Folder names that would never work: Windows device names, and what an example's environment
# installs (a plugin named like one of them has no solution, or hides it).
RESERVED = frozenset(
    ("con", "prn", "aux", "nul")
    + tuple(f"{port}{n}" for port in ("com", "lpt") for n in range(10))
    + ("nanoapp-sdk", "pytest", "iniconfig", "packaging", "pluggy", "pygments")
    + ("colorama",)
)
_SHOWN_LIMIT = 80


@dataclass(frozen=True)
class Example:
    """An example of the gallery. ``name`` is the one its code declares."""

    id: str
    kind: str
    name: str
    sentence: Mapping[str, str]


EXAMPLES = (
    Example(
        "iv-curve",
        "experiment",
        "IV curve",
        {
            "en": "Sets a voltage, reads the current, repeats.",
            "it": "Imposta una tensione, legge la corrente, ripete.",
        },
    ),
    Example(
        "pretend-meter",
        "driver",
        "Pretend meter",
        {
            "en": "A source meter with no cable. Replace one class to drive yours.",
            "it": "Un source meter senza cavo. Basta sostituire una classe per pilotare il proprio.",
        },
    ),
    Example(
        "peak-current",
        "analysis",
        "Peak current",
        {
            "en": "Reads finished IV curves and gives the largest current of each.",
            "it": "Legge curve IV finite e dà la corrente massima di ciascuna.",
        },
    ),
)


def plugin_name(shown: str) -> str:
    """The folder and project name for a shown name; "" when nothing is left.

    >>> plugin_name("Diodo è 2")
    'diodo-e-2'
    """
    plain = unicodedata.normalize("NFKD", shown)
    plain = "".join(c for c in plain if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9]+", "-", plain).strip("-")[:40].rstrip("-")


def _shown_name(typed: str) -> str:
    """The name as typed, on one line: no control characters, line breaks or lone surrogates."""
    kept = "".join(
        c for c in typed if unicodedata.category(c) not in ("Cc", "Cs", "Zl", "Zp")
    )
    return kept.strip()[:_SHOWN_LIMIT].rstrip()


def check_name(shown: str, parent: Path, taken: Collection[str]) -> Problem | None:
    """Why `shown` cannot be a new plugin in `parent`; `taken` are the names plugins have."""
    name = plugin_name(_shown_name(shown))
    if not name:
        return Problem("name-no-letter", {})
    if name in RESERVED:
        return Problem("name-reserved", {"name": name})
    # as uv compares project names
    if name in (re.sub(r"[-_.]+", "-", other).lower() for other in taken):
        return Problem("name-taken", {"name": name})
    target = Path(parent) / name
    if os.path.lexists(target):
        return Problem("folder-exists", {"folder": str(target)})
    return None


def sdk_source(environ: Mapping[str, str] = os.environ) -> str:
    """The value of ``nanoapp-sdk`` in a new plugin's ``[tool.uv.sources]``: the file under
    ``NANOAPP_SDK_BASE``, else the address the app's release was built with, else the SDK of
    this checkout."""
    base = environ.get("NANOAPP_SDK_BASE")
    if base:
        address = f"{base.rstrip('/' + os.sep)}/nanoapp_sdk-{version('nanoapp-sdk')}-py3-none-any.whl"
    elif (FOLDER / ADDRESS).is_file():
        address = (FOLDER / ADDRESS).read_text(encoding="utf-8").strip()
    else:
        checkout = Path(nanoapp_sdk.__file__).resolve().parents[2]
        return f"{{ path = {_quoted(checkout.as_posix())}, editable = true }}"
    # uv takes no file: address as a source, only the path
    if address.startswith("file:"):
        return f"{{ path = {_quoted(Path.from_uri(address).as_posix())} }}"
    if "://" in address:
        return f"{{ url = {_quoted(address)} }}"
    return f"{{ path = {_quoted(Path(address).resolve().as_posix())} }}"


def create(
    example: str,
    shown: str,
    parent: Path,
    *,
    taken: Collection[str] = (),
    sdk: str | None = None,
) -> Path:
    """Make a plugin from `example` in a new folder of `parent`, and return the folder.

    `sdk` is the SDK line's value (default: `sdk_source()`). Refused, with nothing left
    behind, for a name `check_name` refuses and when the files cannot be written.
    """
    parent = Path(parent)
    problem = check_name(shown, parent, taken)
    if problem:
        raise Refused(problem)
    name = _shown_name(shown)
    target = parent / plugin_name(name)
    files = _files(example, name, target.name, sdk or sdk_source())
    temporary = parent / f".new-{secrets.token_hex(4)}"
    try:
        os.mkdir(temporary)
        for file, text in files.items():
            (temporary / file).write_text(text, encoding="utf-8", newline="\n")
        _take_name(temporary, target)
    except BaseException as error:
        shutil.rmtree(temporary, ignore_errors=True)
        if isinstance(error, OSError):
            raise Refused(_write_problem(error, parent, target)) from error
        raise
    return target


def _take_name(temporary: Path, target: Path) -> None:
    """Rename `temporary` to `target`, never into or over a folder that is there.

    Windows refuses such a rename itself (and, for a moment, one of files a scanner holds
    open: `store.rename` tries again). Elsewhere a rename replaces an empty folder, so the
    name is claimed first with a folder that is ours to replace.
    """
    if os.name == "nt":
        store.rename(temporary, target)
        return
    os.mkdir(target)
    try:
        os.rename(temporary, target)
    except BaseException:
        try:
            os.rmdir(target)  # only if still empty
        except OSError:
            pass  # the error to tell is the rename's
        raise


def _write_problem(error: OSError, parent: Path, target: Path) -> Problem:
    if error.errno in (errno.ENOSPC, errno.EDQUOT):
        return Problem("disk-full", {})
    # Windows may say "access denied" for a target that is there
    if isinstance(error, FileExistsError) or os.path.lexists(target):
        return Problem("folder-exists", {"folder": str(target)})
    return Problem(
        "cannot-create", {"folder": str(parent), "detail": error.strerror or str(error)}
    )


def _quoted(text: str) -> str:
    """`text` as a string both Python and TOML read back exactly."""
    return json.dumps(text, ensure_ascii=False)


def _files(example: str, shown: str, name: str, sdk: str) -> dict[str, str]:
    """The files of the new plugin, the manifest last. Only the places where the example
    declares a name or the SDK change: its words elsewhere (a column's label) stay."""
    source = FOLDER / example
    old = next(one.name for one in EXAMPLES if one.id == example)
    changes = {
        "pyproject.toml": [
            (f'\nname = "{example}"\n', f'\nname = "{name}"\n'),
            (f'\nname = "{old}"\n', f"\nname = {_quoted(shown)}\n"),
            (
                'nanoapp-sdk = { path = "../../../../../nanoapp-sdk", editable = true }',
                f"nanoapp-sdk = {sdk}",
            ),
        ]
    }
    module = example.replace("-", "_") + ".py"
    changes[module] = [(f'name="{old}"', f"name={_quoted(shown)}")]
    if example == "pretend-meter":  # and what discover() lists
        listed = "(Link.ADDRESS, {})"
        changes[module].append(
            (listed.format(f'"{old}"'), listed.format(_quoted(shown)))
        )
    files = {}
    for path in [*sorted(source.glob("*.py")), source / "pyproject.toml"]:
        lines = path.read_text(encoding="utf-8").split("\n")
        text = "\n".join(x for x in lines if not x.lstrip().startswith("# --8<--"))
        text = text.rstrip("\n") + "\n"
        for before, after in changes.get(path.name, ()):
            if text.count(before) != 1:
                raise RuntimeError(f"{path}: expected one {before!r}")
            text = text.replace(before, after)
        files[path.name] = text
    return files
