"""An author's text in the app's language: what the bridges give QML in place of a plugin's text."""

from __future__ import annotations

import re
from collections.abc import Mapping

from PySide6.QtCore import QCoreApplication

DEFAULT_LANGUAGE = "en"


def in_language(value: object, language: str) -> str:
    """``value`` as the text of ``language``: a text as it is; a mapping its ``language`` text,
    else its English one (none: an empty text)."""
    if isinstance(value, Mapping):
        text = value.get(language) or value.get(DEFAULT_LANGUAGE) or ""
        return str(text)
    return "" if value is None else str(value)


def every_text(value: object) -> list[str]:
    """Every text of an author's text, in each language (what a filter looks in)."""
    if isinstance(value, Mapping):
        return [str(text) for text in value.values()]
    return [str(value)]


def heading_name(heading: object) -> str:
    """A heading's name: its text, or (one text per language) the English one."""
    if isinstance(heading, Mapping):
        return str(heading.get("en") or next(iter(heading.values()), ""))
    return "" if heading is None else str(heading)


def column_label(labels: Mapping[str, object], name: str, language: str) -> str:
    """The label of column ``name`` in ``language``, or the column's id when the plugin gives none."""
    return in_language(labels.get(name), language) or name


_UNIT_GAP = re.compile(r"(?<=\d) (?=[^\W\d_]{1,3}(?![^\W\d_]))")


def keep_units(text: str) -> str:
    """``text`` with a no-break space between a number and a unit (a short word, `V`, `mV`, `min`)
    after it, so a line never wraps between them."""
    return _UNIT_GAP.sub("\u00a0", text)


def analysis_name(name: str, parts: Mapping[str, object], language: str) -> str:
    """An analysis result's name in ``language``: its declared name (text, or one per language)
    then the sample's name, or the count of runs read (``Tensione di soglia · 2 misure``). The
    record's ``name_parts`` are what the core kept beside the English ``name``, which is what a
    record without parts, or with parts not whole, shows."""
    if not parts:
        return name
    declared = in_language(parts.get("name"), language)
    runs = parts.get("runs")
    if not declared or not isinstance(runs, int) or isinstance(runs, bool) or runs < 1:
        return name
    if runs == 1:
        label = str(parts.get("label") or "")
        return f"{declared} · {label}" if label else name
    # the words of AnalyseForm.qml's line ("%1 · %n run(s)"), which lupdate keeps in the catalogue;
    # tests/bridges/test_analysis_names_app.py fails if that line goes
    text = QCoreApplication.translate("AnalyseForm", "%1 · %n run(s)", "", runs)
    return text.replace("%1", declared)
