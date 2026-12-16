"""The form layout (spec form_layout.html 0.3): a grid of cells planned once from the declaration and
the card's width, drawn by both cards. Pure: no Qt, no worker."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

CELL, GAP, ACROSS = 136, 12, 48  # Theme.cellWidth, space3, space7
BELOW, INSIDE = 20, 8  # the gap above a line, and inside a choice's block
CHAR, PAD, FOCUS = (
    8,
    24,
    2,
)  # the estimate's px a character; a button's padding; its focus ring
Measure = Callable[
    [str], float
]  # a label's width in px, in the buttons' bold detail font

Field = dict[str, Any]


def _labels(field: Field) -> list[str]:
    return field["choiceLabels"] or field["choices"]


def segmented(field: Field) -> bool:
    """A choice of at most four options draws as a row of buttons (L1); more is a list."""
    return field["kind"] == "choice" and len(_labels(field)) <= 4


def estimate(text: str) -> float:
    """A label's width with no font at hand: CHAR px a character, more than any bold detail
    character takes, so a plan made with it never runs short."""
    return CHAR * len(text)


def _cells_for(px: float) -> int:
    """The fewest cells, at least two, that hold `px`."""
    return max(2, -int(-(px + GAP) // (CELL + GAP)))


def _want(field: Field, measure: Measure) -> int:
    """The cells a field wants, 0 for the whole line (L1). Buttons are equal, each as wide as the
    longest label, and take the cells that needs, two at least."""
    kind, labels = field["kind"], _labels(field)
    if kind == "file":
        return 0
    if (
        kind == "multi"
    ):  # a box and its label each: two cells when they fit, else the line
        return 2 if _cells_for(sum(measure(x) + 2 * PAD for x in labels)) == 2 else 0
    if segmented(field):
        return _cells_for(len(labels) * (max(map(measure, labels)) + PAD) + 2 * FOCUS)
    if kind == "choice":
        return 2 if max(map(len, labels), default=0) > 16 else 1
    return 2 if field["slider"] else 1


def _span(field: Field, cells: int) -> int:
    """The cells a field takes in a heading of `cells`; a whole line is all of them."""
    want = field["want"]
    return cells if want == 0 or want > cells else want


def _groups(fields: list[Field]) -> list[list[Field]]:
    """The fields in units that stay on one line (a `line`'s members) or alone."""
    out: list[list[Field]] = []
    for f in fields:
        if out and f["line"] is not None and out[-1][-1]["line"] == f["line"]:
            out[-1].append(f)
        else:
            out.append([f])
    return out


def _units(fields: list[Field]) -> list[tuple[list[Field], list[list[Field]] | None]]:
    """The section's units in order: (fields, None) for plain fields and a line, (controller,
    its dependents' groups) for a controller, whose dependents sit just after it."""
    names = {f["name"] for f in fields}

    def of(f: Field) -> str | None:
        return f["when"]["name"] if f["when"] and f["when"]["name"] in names else None

    def below(
        name: str,
    ) -> list[Field]:  # what a field shows, and what those show, in order
        return [x for d in fields if of(d) == name for x in (d, *below(d["name"]))]

    deps = {f["name"]: below(f["name"]) for f in fields}
    units: list[tuple[list[Field], list[list[Field]] | None]] = []
    for f in (f for f in fields if of(f) is None):
        if deps[f["name"]]:
            units.append(([f], _groups(deps[f["name"]])))
        elif (
            f["line"] is not None
            and units
            and not units[-1][1]
            and units[-1][0][-1]["line"] == f["line"]
        ):
            units[-1][0].append(f)
        else:
            units.append(([f], None))
    return units


def _needs(unit, cells: int) -> list[int]:
    """The widths a half heading must hold for this unit, in every state it can be in."""
    head, deps = unit

    def width(fields: list[Field]) -> int:
        return sum(_span(f, cells) for f in fields)

    if deps and head[0]["kind"] == "choice":
        return [width(head), *(width(g) for g in deps)]
    return [width(head + [f for g in deps or () for f in g])]


class _Lines:
    """A heading's lines filling up: items placed cell by cell, a line opened when one does not fit."""

    def __init__(self, cells: int, hidden: list[str]) -> None:
        self.cells, self.hidden, self.lines, self.used = cells, hidden, [], cells

    def put(self, fields: list[Field], gap: int = BELOW, start: bool = False) -> None:
        spans = [_span(f, self.cells) for f in fields]
        if start or sum(spans) > self.cells - self.used:
            self.end()
        for f, span in zip(fields, spans):
            if self.used + span > self.cells:
                self.lines.append({"gap": gap if self.lines else 0, "items": []})
                self.used = 0
            self.lines[-1]["items"].append({
                "name": f["name"], "cell": self.used, "span": span,
                "segmented": f["kind"] == "choice" and segmented(f),
                "hidden": f["name"] in self.hidden,
            })  # fmt: skip
            self.used += span

    def end(self) -> None:
        self.used = self.cells


def _heading(section: dict, cells: int, half: int) -> dict:
    units = _units(section["fields"])
    is_half = half >= 2 and all(w <= half for u in units for w in _needs(u, cells))
    cells = half if is_half else cells
    hidden = section["hidden"]
    out = _Lines(cells, hidden)
    for head, deps in units:
        if deps is None:
            out.put(head)
            if head[0]["line"] is not None:
                out.end()
        elif head[0]["kind"] != "choice":
            out.put(head + [f for g in deps for f in g])
        else:
            shown = [[f for f in g if f["name"] not in hidden] for g in deps]
            shown = [g for g in shown if g]
            flat = [f for g in shown for f in g]
            if sum(_span(f, cells) for f in flat) <= cells - _span(head[0], cells):
                out.put(head + flat, start=True)
            else:
                out.put(head, start=True)
                out.end()  # what it shows goes under it, never half beside it
                for g in shown:
                    out.put(g, INSIDE)
            out.end()
    first = sum(i["span"] for i in out.lines[0]["items"]) if out.lines else cells
    drawing = None
    if section["drawing"]:
        drawing = (
            {"line": 0, "cell": first}
            if first < cells
            else {"line": len(out.lines), "cell": 0}
        )
    return {
        "name": section["name"],
        "half": is_half,
        "cells": cells,
        "lines": out.lines,
        "drawing": drawing,
    }


def plan(sections: list[dict], width: int, measure: Measure = estimate) -> dict:
    """The rows of headings for a card `width` px wide; `sections` as `form_sections` gives them.
    `measure` gives a label's width in the app's font (the bridge's); else an estimate."""
    sections = [
        {**s, "fields": [{**f, "want": _want(f, measure)} for f in s["fields"]]}
        for s in sections
    ]
    cells = max(1, (width + GAP) // (CELL + GAP))
    half = max(0, (width - ACROSS) // 2 + GAP) // (CELL + GAP)
    half = half if half >= 2 else 0
    rows: list[list[dict]] = []
    role = None
    for s in sections:
        if all(f["name"] in s["hidden"] for f in s["fields"]):
            continue
        h = _heading(s, cells, half)
        if (
            h["half"]
            and rows
            and len(rows[-1]) == 1
            and rows[-1][0]["half"]
            and role == s["role"]
        ):
            rows[-1].append(h)
        else:
            rows.append([h])
        role = s["role"]
    return {"cells": cells, "half": half, "rows": rows}


def form_sections(experiment: dict, hidden, drawn) -> list[dict]:
    """An experiment's fields as sections: the loose ones first (named ""), then its headings in order."""
    params = experiment["parameters"]

    def section(name: str, fields: list[Field]) -> dict:
        return {
            "name": name, "role": "", "fields": fields, "drawing": name in drawn,
            "hidden": [f["name"] for f in fields if f["name"] in hidden],
        }  # fmt: skip

    loose = [p for p in params if not p["heading"]]
    return ([section("", loose)] if loose else []) + [
        section(h["name"], [p for p in params if p["heading"] == h["name"]])
        for h in experiment["headings"]
    ]
