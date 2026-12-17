"""How a label names a quantity: ``V_ds`` is a V with ds below it.

An underscore takes the letters and digits right after it (``Drain voltage V_ds (V)``: the subscript
is ``ds``); one with none after it is dropped, so no ``_`` of a label ever shows. The screen draws the
subscript as markup (``html``), a picture as mathtext (``mathtext``), and a text that cannot hold one
(a window title, a file name) writes the letters plain (``plain``).
"""

from __future__ import annotations

import html as _html
import re

_SUB = re.compile(r"_([^\W_]*)")


def parts(text: str) -> list[tuple[str, bool]]:
    """``text`` as ``(chunk, is_subscript)`` pieces, in order, with every ``_`` taken out."""
    found: list[tuple[str, bool]] = []
    at = 0
    for sub in _SUB.finditer(text):
        if sub.start() > at:
            found.append((text[at : sub.start()], False))
        if sub.group(1):
            found.append((sub.group(1), True))
        at = sub.end()
    if at < len(text):
        found.append((text[at:], False))
    return found


def plain(text: str) -> str:
    """``V_ds`` as ``Vds``."""
    return "".join(chunk for chunk, _ in parts(text))


def html(text: str) -> str:
    """``text`` as rich text: the subscripts in ``<sub>``, everything else escaped."""
    return "".join(
        f"<sub>{_html.escape(chunk, quote=False)}</sub>"
        if sub
        else _html.escape(chunk, quote=False)
        for chunk, sub in parts(text)
    )


def mathtext(text: str) -> str:
    """``text`` as matplotlib draws it: ``V$_\\mathregular{ds}$`` (upright, as the screen's)."""
    return "".join(
        f"$_\\mathregular{{{chunk}}}$" if sub else chunk.replace("$", r"\$")
        for chunk, sub in parts(text)
    )
