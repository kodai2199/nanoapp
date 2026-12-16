"""The form layout (spec form_layout.html 0.3): a grid of cells planned once in the bridge from the
declaration and the card's width, drawn by both cards. Pure: no window, no worker."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from nanoapp.bridges.run import BOLD, DETAIL_PX
from nanoapp.bridges.run.layout import ACROSS, CELL, GAP, form_sections, plan

THEME = Path(__file__).parents[2] / "src/nanoapp/qml/NanoApp/Theme/Theme.qml"
USE = ["fixed", "inner", "outer"]
USE_LABELS = ["Fixed", "Inner", "Outer"]


def f(
    name,
    kind="number",
    *,
    choices=(),
    labels=None,
    slider="",
    when=None,
    line=None,
    heading="",
):
    return {
        "name": name, "label": name, "kind": kind, "choices": list(choices),
        "choiceLabels": list(labels if labels is not None else choices), "slider": slider,
        "when": when, "line": line, "heading": heading,
    }  # fmt: skip


def when(name, *values):
    return {"name": name, "values": list(values)}


def section(name, fields, hidden=(), role="", drawing=False):
    return {
        "name": name,
        "role": role,
        "fields": fields,
        "hidden": list(hidden),
        "drawing": drawing,
    }


def rows(found):
    return [[h["name"] for h in row] for row in found["rows"]]


def heading(found, name):
    return next(h for row in found["rows"] for h in row if h["name"] == name)


def lines(found, name):
    """A heading's lines as (name, cell, span) and, separately, the gap above each."""
    h = heading(found, name)
    return [
        [(i["name"], i["cell"], i["span"]) for i in line["items"]]
        for line in h["lines"]
    ]


def gaps(found, name):
    return [line["gap"] for line in heading(found, name)["lines"]]


def item(found, name, field):
    return next(
        i
        for line in heading(found, name)["lines"]
        for i in line["items"]
        if i["name"] == field
    )


def aux_out(name, hidden_state, role="aux_out"):
    """An AUX OUT pick as the lock-in declares it; `hidden_state` "fixed" or "inner"."""
    hidden = ["start", "stop", "points"] if hidden_state == "fixed" else ["value"]
    return section(name, [
        f("use", "choice", choices=USE, labels=USE_LABELS),
        f("value", when=when("use", "fixed")),
        f("start", when=when("use", "inner", "outer"), line=1),
        f("stop", when=when("use", "inner", "outer"), line=1),
        f("points", "integer", when=when("use", "inner", "outer"), line=1),
        f("settle"),
        f("ratio"),
    ], hidden=hidden, role=role)  # fmt: skip


def test_constants_match_the_theme():
    text = THEME.read_text(encoding="utf-8")

    def value(name):
        return int(re.search(rf"property int {name}: (\d+)", text).group(1))

    assert (CELL, GAP, ACROSS) == (value("cellWidth"), value("space3"), value("space7"))
    assert (DETAIL_PX, BOLD) == (value("textDetail"), value("weightBold"))


@pytest.mark.parametrize(
    ("width", "cells", "half"),
    [(650, 4, 2), (952, 6, 3), (570, 3, 0), (300, 2, 0), (100, 1, 0)],
)
def test_cells_from_the_width(width, cells, half):
    # half is 0 when two half headings of two cells do not fit: every heading is then full
    found = plan([], width)
    assert (found["cells"], found["half"]) == (cells, half)


@pytest.mark.parametrize(
    ("field", "span", "segmented"),
    [
        (f("x"), 1, False),
        (f("x", "integer"), 1, False),
        (f("x", slider="linear"), 2, False),
        (f("x", "switch"), 1, False),
        (f("x", "text"), 1, False),
        (
            f(
                "x",
                "choice",
                choices=["internal", "external"],
                labels=["Internal", "External"],
            ),
            2,
            True,
        ),
        (
            f(
                "x",
                "choice",
                choices=["a", "amb", "i1", "i100"],
                labels=["A", "A−B", "I 1 MΩ", "I 100 MΩ"],
            ),
            3,  # four equal buttons as wide as "I 100 MΩ"
            True,
        ),
        # up to four options are always buttons; too long for two cells, they take three
        (
            f(
                "x",
                "choice",
                choices=["6", "12", "18", "24"],
                labels=["6 dB/oct", "12 dB/oct", "18 dB/oct", "24 dB/oct"],
            ),
            3,
            True,
        ),
        (
            f(
                "x",
                "choice",
                choices=["fixed", "inner", "outer"],
                labels=["Fixed", "Inner axis", "Outer axis"],
            ),
            3,
            True,
        ),
        (
            f(
                "x",
                "choice",
                choices=["single", "sweep", "map"],
                labels=["Single point", "One sweep", "Serpentine map"],
            ),
            3,
            True,
        ),
        (f("x", "choice", choices=list("abcde")), 1, False),
        # a list whose longest label passes 16 characters takes two cells
        (
            f(
                "x",
                "choice",
                choices=["sr570", "none", "divider", "lna", "custom"],
                labels=[
                    "SR570 current amplifier",
                    "None",
                    "Voltage divider or gain",
                    "LNA",
                    "Custom",
                ],
            ),
            2,
            False,
        ),
        (
            f(
                "x",
                "multi",
                choices=["X", "Y", "R", "theta"],
                labels=["X", "Y", "R", "θ"],
            ),
            2,
            False,
        ),
        (
            f(
                "x",
                "multi",
                choices=list("abcde"),
                labels=["Harmonic %d" % n for n in range(1, 6)],
            ),
            6,
            False,
        ),
        (f("x", "file"), 6, False),
    ],
)
def test_cells_of_each_kind(field, span, segmented):
    found = plan([section("h", [field])], 952)
    assert (item(found, "h", "x")["span"], item(found, "h", "x")["segmented"]) == (
        span,
        segmented,
    )


def transfer_curve(sweep_back):
    return [
        section("Drain", [f("vds")]),
        section("Timing", [f("settle")]),
        section("Direction", [f("sweep_back", "switch"), f("cycles", "integer", when=when("sweep_back", True))],
                hidden=[] if sweep_back else ["cycles"]),
        section("Gate sweep", [f("start", line=1), f("stop", line=1), f("step", line=1)]),
    ]  # fmt: skip


def test_transfer_curve_at_650():
    found = plan(transfer_curve(False), 650)
    assert rows(found) == [["Drain", "Timing"], ["Direction"], ["Gate sweep"]]
    assert [
        heading(found, n)["half"]
        for n in ("Drain", "Timing", "Direction", "Gate sweep")
    ] == [True, True, True, False]
    assert heading(found, "Drain")["cells"] == 2
    assert heading(found, "Direction")["cells"] == 2  # half, though alone in its row
    assert heading(found, "Gate sweep")["cells"] == 4
    assert lines(found, "Gate sweep") == [
        [("start", 0, 1), ("stop", 1, 1), ("step", 2, 1)]
    ]


def test_a_switched_off_field_keeps_its_cell():
    off, on = plan(transfer_curve(False), 650), plan(transfer_curve(True), 650)
    assert (
        lines(off, "Direction")
        == lines(on, "Direction")
        == [[("sweep_back", 0, 1), ("cycles", 1, 1)]]
    )
    assert item(off, "Direction", "cycles")["hidden"] is True
    assert item(on, "Direction", "cycles")["hidden"] is False


def test_a_choices_fields_sit_beside_it_when_they_fit():
    found = plan([aux_out("o1", "fixed")], 952)
    # half: three cells; Use (2) and Value (1) on one line, the plain fields 20 px under
    assert lines(found, "o1") == [
        [("use", 0, 2), ("value", 2, 1)],
        [("settle", 0, 1), ("ratio", 1, 1)],
    ]
    assert gaps(found, "o1") == [0, 20]


def test_a_choices_fields_go_just_under_it_when_they_do_not_fit():
    found = plan([aux_out("o1", "inner")], 952)
    assert lines(found, "o1") == [
        [("use", 0, 2)],
        [("start", 0, 1), ("stop", 1, 1), ("points", 2, 1)],
        [("settle", 0, 1), ("ratio", 1, 1)],
    ]
    assert gaps(found, "o1") == [0, 8, 20]


@pytest.mark.parametrize("width", [570, 650, 952, 1400])
def test_a_choice_moves_nothing_beside_its_block(width):
    fixed = plan([aux_out("o1", "fixed"), aux_out("o2", "fixed")], width)
    inner = plan([aux_out("o1", "inner"), aux_out("o2", "fixed")], width)
    assert rows(fixed) == rows(inner)
    for name in ("o1", "o2"):
        assert heading(fixed, name)["half"] == heading(inner, name)["half"]
        assert heading(fixed, name)["cells"] == heading(inner, name)["cells"]
    assert lines(fixed, "o2") == lines(inner, "o2")
    assert (
        lines(fixed, "o1")[-1] == lines(inner, "o1")[-1]
    )  # Settling time and the ratio keep their cells


def test_picks_of_one_role_pair_and_narrow_cards_are_full():
    picks = [aux_out("o1", "inner"), aux_out("o2", "fixed"), aux_out("o3", "fixed"),
             aux_out("i1", "fixed", role="aux_in"), aux_out("i2", "fixed", role="aux_in")]  # fmt: skip
    assert rows(plan(picks, 952)) == [["o1", "o2"], ["o3"], ["i1", "i2"]]
    assert rows(plan(picks, 570)) == [["o1"], ["o2"], ["o3"], ["i1"], ["i2"]]
    assert all(not h["half"] for row in plan(picks, 570)["rows"] for h in row)


def test_half_is_decided_over_every_state():
    reference = section("Reference", [
        f("frequency_use", "choice", choices=USE, labels=USE_LABELS),
        f("frequency", when=when("frequency_use", "fixed")),
        *(f(n, when=when("frequency_use", "inner", "outer"), line=1) for n in ("start", "stop", "points", "settle")),
        f("harmonic", "integer"),
    ], hidden=["start", "stop", "points", "settle"])  # fmt: skip
    sequence = section(
        "Sequence",
        [f("sequence", "choice", choices=["single", "sweep", "map"]), f("wait")],
    )
    detection = section("Detection", [
        f("input", "choice", choices=["a", "amb", "i1", "i100"], labels=["A", "A−B", "I 1 MΩ", "I 100 MΩ"]),
        f("tau", "choice", choices=list("abcdefgh")),
        f("slope", "choice", choices=["6", "12", "18", "24"], labels=["6 dB/oct", "12 dB/oct", "18 dB/oct", "24 dB/oct"]),
    ])  # fmt: skip
    found = plan([sequence, reference, detection], 952)
    # Reference shows four fields on one line on Inner: full even while on Fixed; the halves pair past it
    assert rows(found) == [["Sequence"], ["Reference"], ["Detection"]]
    found = plan([sequence, detection, reference], 952)
    assert rows(found) == [["Sequence", "Detection"], ["Reference"]]
    assert lines(found, "Reference")[0] == [
        ("frequency_use", 0, 2),
        ("frequency", 2, 1),
    ]


def test_a_line_keeps_its_fields_together_and_ends_its_line():
    fields = [f("a"), f("b", line=1), f("c", line=1), f("d", line=1), f("e")]
    assert lines(plan([section("h", fields)], 650), "h") == [
        [("a", 0, 1), ("b", 1, 1), ("c", 2, 1), ("d", 3, 1)], [("e", 0, 1)]]  # fmt: skip
    # three cells: the line does not fit beside a, so it starts its own
    assert lines(plan([section("h", fields)], 440), "h") == [
        [("a", 0, 1)], [("b", 0, 1), ("c", 1, 1), ("d", 2, 1)], [("e", 0, 1)]]  # fmt: skip


def test_a_line_wider_than_the_card_wraps_cell_by_cell():
    fields = [f(n, line=1) for n in "abcd"]
    assert lines(plan([section("h", fields)], 440), "h") == [
        [("a", 0, 1), ("b", 1, 1), ("c", 2, 1)], [("d", 0, 1)]]  # fmt: skip


def test_plain_fields_fill_lines_in_declared_order():
    fields = [f(n) for n in "abcde"]
    # each fits half: a half heading keeps its two cells even alone in its row
    assert lines(plan([section("h", fields)], 650), "h") == [
        [("a", 0, 1), ("b", 1, 1)], [("c", 0, 1), ("d", 1, 1)], [("e", 0, 1)]]  # fmt: skip
    assert gaps(plan([section("h", fields)], 650), "h") == [0, 20, 20]


def test_a_heading_with_every_field_hidden_is_left_out():
    found = plan(
        [
            section("a", [f("x")]),
            section("b", [f("y")], hidden=["y"]),
            section("c", [f("z")]),
        ],
        650,
    )
    assert rows(found) == [["a", "c"]]


def test_the_drawing_takes_a_free_cell_of_the_first_line_else_its_own_line():
    def direction(width):
        return heading(
            plan(
                [
                    section(
                        "Direction",
                        transfer_curve(False)[2]["fields"],
                        ["cycles"],
                        drawing=True,
                    )
                ],
                width,
            ),
            "Direction",
        )

    # half at 952: three cells, the drawing after Cycles
    assert direction(952)["drawing"] == {"line": 0, "cell": 2}
    # two cells: the line is full, the drawing gets a line under it
    assert direction(650)["drawing"] == {"line": 1, "cell": 0}
    assert heading(plan([section("h", [f("x")])], 650), "h")["drawing"] is None


def test_the_drawing_does_not_make_a_heading_full():
    found = plan(
        [
            section("Drain", [f("vds")]),
            section(
                "Direction",
                transfer_curve(False)[2]["fields"],
                ["cycles"],
                drawing=True,
            ),
        ],
        650,
    )
    assert rows(found) == [["Drain", "Direction"]]
    assert heading(found, "Direction")["drawing"] == {"line": 1, "cell": 0}


def test_form_sections_from_the_experiment_map():
    experiment = {
        "parameters": [f("loose1"), f("vds", heading="drain"), f("loose2"), f("start", heading="gate")],
        "headings": [{"name": "gate", "label": "Gate", "folded": False}, {"name": "drain", "label": "Drain", "folded": False}],
    }  # fmt: skip
    found = form_sections(experiment, hidden=["loose2"], drawn={"gate"})
    # the fields with no heading first, as ""; then the headings in declared order
    assert [(s["name"], [p["name"] for p in s["fields"]], s["hidden"], s["drawing"]) for s in found] == [
        ("", ["loose1", "loose2"], ["loose2"], False),
        ("gate", ["start"], [], True),
        ("drain", ["vds"], [], False),
    ]  # fmt: skip


def test_what_a_shown_field_shows_stays_in_its_block():
    fields = [
        f("use", "choice", choices=USE, labels=USE_LABELS),
        f("read", "switch", when=when("use", "inner")),
        f("name", "text", when=when("read", True)),
    ]
    found = plan([section("h", fields)], 952)
    assert lines(found, "h") == [[("use", 0, 2)], [("read", 0, 1), ("name", 1, 1)]]
