"""Words for a run's values, labels and choices, in the app's language."""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

from nanoapp_core import plugins as core_plugins
from nanoapp_core.datafolder import (
    RunSummary,
)
from nanoapp_core.names import natural_key
from nanoapp_core.record import (
    read_record,
)

from nanoapp.bridges._text import every_text, in_language
from nanoapp.formatting import DASH, quantity


def _value_text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return format(value, ".10g")
    return str(value)


def _typed(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _with_unit(value: object, unit: object) -> str:
    if value is None:  # no value: a dash alone, never a unit after it
        return DASH
    if _typed(value):  # an SI prefix, every digit (volts stay plain)
        return quantity(value, str(unit or ""))
    return f"{_value_text(value)} {unit}".strip() if unit else _value_text(value)


def _by_sample_text(by_sample: object, unit: object) -> str:
    """What each sample had, where the samples differed: ``S1: 1 m · S2: 2 m``."""
    if not isinstance(by_sample, Mapping):
        return ""
    return " \u00b7 ".join(
        f"{sample}: {_with_unit(value, unit)}"
        for sample, value in sorted(
            by_sample.items(), key=lambda one: natural_key(str(one[0]))
        )
    )


def _shown(value: object, unit: object, by_sample: object = None) -> str:
    """A parameter as one text: its value and unit, or (no value, but each sample's) theirs."""
    if value is None and by_sample:
        return _by_sample_text(by_sample, unit)
    return _with_unit(value, unit)


def _value_and_unit(value: object, unit: object, by_sample: object = None) -> dict:
    """The value's text and its unit, apart (a sample's values carry theirs: unit empty)."""
    if value is None and by_sample:
        return {"value": _by_sample_text(by_sample, unit), "unit": ""}
    if value is None:  # no value: a dash alone, the unit is not shown after it
        return {"value": DASH, "unit": ""}
    if isinstance(value, bool):  # the screen says it as yes or no, in its language
        return {"value": _value_text(value), "unit": "", "boolean": True}
    if _typed(value):
        text = quantity(value, str(unit or ""))
        number, gap, shown = text.rpartition(" ")
        return (
            {"value": number, "unit": shown}
            if gap and unit
            else {"value": text, "unit": ""}
        )
    return {"value": _value_text(value), "unit": unit or ""}


def _duration_text(seconds: float | None) -> str:
    if seconds is None:
        return ""
    hours, rest = divmod(int(round(seconds)), 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes:02d}:{secs:02d}"


def _tags(
    safe: object, not_safe: object, simulated: bool, no_limits: object
) -> list[str]:
    tags = []
    if safe is False or not_safe:
        tags.append("not-safe")
    if simulated:
        tags.append("simulated")
    if no_limits:
        tags.append("no-limits")
    return tags


def _first_line(text: str) -> str:
    stripped = text.strip()
    return stripped.splitlines()[0] if stripped else ""


def _local(stamp: str) -> str:
    try:
        return datetime.fromisoformat(stamp).astimezone().strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return ""


def _declared_labels(
    offers: Collection[Mapping[str, Any]],
) -> dict[str, dict[str, str]]:
    """The declared parameter labels of each experiment (`Experiments.offers`): its name in the
    app's language -> {parameter name: label in that language}."""
    return {
        _label_key("experiment", str(offer.get("name"))): {
            str(item["name"]): str(item["label"])
            for item in offer.get("parameters") or ()
            if item.get("name") and item.get("label")
        }
        for offer in offers
    }


def _label_key(kind: str, name: str) -> str:
    """Where `declared` holds the labels of an experiment or of an analysis (both are told by
    their names, which may agree)."""
    return f"{kind}:{name}"


def _entry_specs(
    folders: Sequence[Path],
) -> list[tuple[str, Any, list[Mapping[str, Any]]]]:
    """The experiments and analyses plugins offer, each (kind, name as declared, declared
    parameters): what words the parameters of a run or an analysis result."""
    return [
        (entry.kind, entry.spec.name, list(entry.spec.parameters))
        for plugin in core_plugins.find(folders)
        for entry in plugin.entries
        if entry.kind in ("experiment", "analysis")
    ]


def _analysis_labels(
    specs: Collection[tuple[str, Any, Sequence[Mapping[str, Any]]]], language: str
) -> dict[str, dict[str, str]]:
    """`_declared_labels` for the analyses of `specs` (`_entry_specs`), in `language`."""
    return {
        _label_key("analysis", in_language(name, language)): {
            str(item["name"]): in_language(item.get("label"), language)
            for item in parameters
            if item.get("name") and item.get("label")
        }
        for kind, name, parameters in specs
        if kind == "analysis"
    }


# the choice labels of each experiment or analysis: its key in `declared` -> parameter name ->
# the labels of its values as declared (one per language)
Choices = Mapping[str, Mapping[str, Mapping[str, object]]]


def _choice_words(
    specs: Collection[tuple[str, Any, Sequence[Mapping[str, Any]]]], language: str
) -> dict[str, dict[str, Mapping[str, object]]]:
    """The declared labels of the values of choice parameters, of each entry of `specs`."""
    return {
        _label_key(kind, in_language(name, language)): {
            str(item["name"]): item["choice_labels"]
            for item in parameters
            if item.get("name") and isinstance(item.get("choice_labels"), Mapping)
        }
        for kind, name, parameters in specs
    }


def _choice_label(given: object, value: object, language: str) -> str:
    """The label in `language` that `given` (a parameter's `choice_labels`) has for `value`;
    empty when it has none (the value then shows as recorded)."""
    if not isinstance(given, Mapping) or value is None:
        return ""
    return in_language(given.get(_value_text(value)), language)


def _choice_texts(given: object, value: object) -> list[str]:
    """The labels of `value` in each language (what the filter looks in)."""
    if not isinstance(given, Mapping) or value is None:
        return []
    return every_text(given.get(_value_text(value), ""))


def _labelled(label: str) -> dict[str, str]:
    """The value and unit of a choice that has a label: the label alone."""
    return {"value": label, "unit": ""} if label else {}


def _entry_ref(record: Mapping[str, Any]) -> str | None:
    """The experiment entry a run's record names, or None."""
    ref = read_record(record).made_by.get("entry")
    return ref if isinstance(ref, str) and ref else None


def _labels_of(summary: RunSummary, language: str) -> str:
    """The key of `summary`'s labels in `declared`."""
    return _label_key(summary.kind, in_language(summary.experiment, language))
