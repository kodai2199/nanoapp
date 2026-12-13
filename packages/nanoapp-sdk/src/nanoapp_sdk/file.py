"""A file the operator chose, as a parameter's value: ``File`` and the rule for its name."""

from __future__ import annotations

import hashlib
import unicodedata

from nanoapp_sdk.errors import ParameterError

__all__ = ["File", "file_name_problem"]


class File:
    """A file chosen by the operator, as a parameter's value: its name and its bytes.

    ``File(name, data)``; ``name`` is a plain file name (no folders, no control
    characters, something before the suffix), else ``ParameterError``. ``.text`` is the content as UTF-8 text (a leading byte-order
    mark is dropped; anything else raises ``ParameterError``), ``.sha256`` the hex hash
    of the bytes and ``.size`` their number.

    Example:

        >>> from nanoapp_sdk import File
        >>> file = File("v.csv", b"1,2\\n")
        >>> file.text, file.size
        ('1,2\\n', 4)
        >>> file.sha256[:8]
        '52186c93'
    """

    __slots__ = ("name", "data")

    def __init__(self, name: str, data: bytes):
        if not isinstance(name, str) or not name:
            raise TypeError(f"a File needs a name, text; got {name!r}")
        if not isinstance(data, (bytes, bytearray)):
            raise TypeError(
                f"a File needs its data as bytes; got {type(data).__name__}"
            )
        problem = file_name_problem(name)
        if problem:
            raise ParameterError(
                f"file name {name!r} {problem}; give the file's name, not its path, "
                "for example 'voltages.csv'"
            )
        self.name = name
        self.data = bytes(data)

    @property
    def text(self) -> str:
        try:
            return self.data.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise ParameterError(f"file '{self.name}' is not UTF-8 text") from None

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.data).hexdigest()

    @property
    def size(self) -> int:
        return len(self.data)

    def __eq__(self, other):
        if not isinstance(other, File):
            return NotImplemented
        return (self.name, self.data) == (other.name, other.data)

    def __hash__(self):
        return hash((self.name, self.data))

    def __repr__(self):
        return f"File({self.name!r}, {self.size} bytes)"


_FORBIDDEN = frozenset('<>:"|?*')
_RESERVED = frozenset(
    ["CON", "PRN", "AUX", "NUL"]
    + [f"{device}{n}" for device in ("COM", "LPT") for n in range(1, 10)]
)


def file_name_problem(name: str) -> str | None:
    """Why ``name`` is not a plain file name, or None when it is."""
    if not name:
        return "is empty"
    if "/" in name or "\\" in name:
        return "has a folder separator"
    if name in (".", ".."):
        return "is a folder reference"
    if len(name) > 1 and name[0].isascii() and name[0].isalpha() and name[1] == ":":
        return "starts with a drive letter"
    if any(unicodedata.category(char) == "Cc" for char in name):
        return "has a control character"
    if "." in name and not name[: name.rfind(".")]:
        return "has nothing before its suffix"
    if any(char in _FORBIDDEN for char in name):
        return 'has a character some systems cannot save (one of <>:"|?*)'
    if name[-1] in ". ":
        return "ends with a dot or a space"
    if name.split(".")[0].rstrip(" ").upper() in _RESERVED:
        return "is a name Windows keeps for devices"
    return None
