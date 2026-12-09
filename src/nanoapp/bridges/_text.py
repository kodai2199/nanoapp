"""An author's text in the app's language: what the bridges give QML in place of a plugin's text."""

from __future__ import annotations

import re
from collections.abc import Mapping

DEFAULT_LANGUAGE = "en"


def in_language(value: object, language: str) -> str:
    """``value`` as the text of ``language``: a text as it is; a mapping its ``language`` text,
    else its English one (none: an empty text)."""
    if isinstance(value, Mapping):
        text = value.get(language) or value.get(DEFAULT_LANGUAGE) or ""
        return str(text)
    return "" if value is None else str(value)


def group_name(group: object) -> str:
    """A group's name: its text, or (one text per language) the English one."""
    if isinstance(group, Mapping):
        return str(group.get("en") or next(iter(group.values()), ""))
    return "" if group is None else str(group)


def column_label(labels: Mapping[str, object], name: str, language: str) -> str:
    """The label of column ``name`` in ``language``, or the column's id when the plugin gives none."""
    return in_language(labels.get(name), language) or name


_UNIT_GAP = re.compile(r"(?<=\d) (?=[^\W\d_]{1,3}(?![^\W\d_]))")


def keep_units(text: str) -> str:
    """``text`` with a no-break space between a number and a unit (a short word, `V`, `mV`, `min`)
    after it, so a line never wraps between them."""
    return _UNIT_GAP.sub("\u00a0", text)
