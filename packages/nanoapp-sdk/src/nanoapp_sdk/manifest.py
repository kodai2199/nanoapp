"""The manifest: ``[tool.nanoapp]`` in a plugin folder's ``pyproject.toml``.

Reading and checking values work on the text alone and never import the plugin.
Only ``declared_from_code``, ``sync``, ``check`` and ``check_plugin`` load its code.
"""

from __future__ import annotations

from pathlib import Path

BEGIN = '# >>> nanoapp: written by "python -m nanoapp_sdk sync". Do not edit.'
END = "# <<< nanoapp"
SYSTEMS = ("windows", "linux", "macos")


class ManifestError(ValueError):
    """The manifest cannot be used. The message names the file and the key."""


def read(folder) -> dict:
    """Return ``[tool.nanoapp]`` of ``folder/pyproject.toml`` as plain data, checked.

    The result has ``name`` and ``version`` (from ``[project]``), ``entries``, ``systems``
    (all three when left out), ``requires`` (a list of dicts with ``name`` and optionally
    ``why`` and ``url``) and ``declared`` (a list, empty before the first sync).

    ``ManifestError`` naming the key: no file, no ``[tool.nanoapp]``, ``entries`` missing,
    empty or not ``"module:object"`` text, an unknown system, a ``requires`` item without
    ``name``, any unknown or misspelt key (in ``[tool.nanoapp]`` or in a ``requires`` item).
    The plugin's code is not imported.
    """
    raise NotImplementedError


def describe(entry: str, obj) -> dict:
    """Return the ``declared`` block of one entry, from its ``__nanoapp__``.

    An experiment: ``entry``, ``kind``, ``name``, ``roles`` (``[{"name", "role"}]``, the
    role being the role class's name), ``columns`` (``[{"name", "unit"}]``), ``plots``
    (``[[x, y]]``), ``parameters``. A driver: ``entry``, ``kind``, ``name``, ``roles`` (a
    list of role class names) and ``channels``. Keys in that order.
    """
    raise NotImplementedError


def declared_from_code(folder) -> list:
    """Import every entry of the manifest and return their ``declared`` blocks.

    The folder is put first on ``sys.path`` for the import. ``ManifestError`` when a
    module cannot be imported, a name is not in it, or the object is neither an
    experiment nor a driver; the message names the entry.
    """
    raise NotImplementedError


def render(declared: list) -> str:
    """Return the generated part as TOML text, from ``BEGIN`` to ``END`` inclusive.

    One ``[[tool.nanoapp.declared]]`` table per entry; lists of tables are written one
    inline table per line, as on the spec page. Reading the text back with ``tomllib``
    gives ``declared`` again.
    """
    raise NotImplementedError


def sync(folder) -> bool:
    """Rewrite the generated part of ``pyproject.toml`` from the code.

    Everything outside the two marker lines is left byte for byte as it was. With no
    markers yet, the part is added at the end. Returns True if the file changed.
    ``ManifestError`` if only one marker is there, or a ``declared`` table is written
    outside the markers.
    """
    raise NotImplementedError


def check(folder) -> list:
    """Return what is wrong, as a list of plain sentences; empty when all is well.

    Changes nothing. Reports a mistake in the author's part, an entry that cannot be
    loaded, and every difference between the generated part and the code (naming the
    entry and what differs), ending with the advice to run ``python -m nanoapp_sdk sync``.
    """
    raise NotImplementedError


def check_plugin(folder=None) -> None:
    """The one-line test every plugin carries: fail if ``check`` finds anything.

    ``folder`` defaults to the folder of the test file that calls it. Raises
    ``AssertionError`` listing the problems.
    """
    raise NotImplementedError


def _pyproject(folder) -> Path:
    return Path(folder) / "pyproject.toml"
