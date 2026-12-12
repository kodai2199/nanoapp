"""The components of the bench (M5, step 6), driven off-screen in both colour schemes.

State dot, number field, reading, instrument card, channel card, and the changes to the tag, the button,
the confirm dialog and the combo box. The rules of the M4.1 components hold: a ring on keyboard focus
only, a name, a target at least 28 high, a long text that stays inside, no QML warning.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

from tests.harness.items import checked_object, parent_of
from tests.screens.test_controls import (
    LONG,
    MIN_WIDTH,
    SCHEMES,
    SPACINGS,
    paints_outside,
)
from tests.screens.test_controls_frame import child_named, has_pixel, walk
from tests.screens.test_theme import TOKENS

TARGET_HEIGHT = 28


def box_around(item: Any, grow: int = 0) -> tuple[int, int, int, int]:
    """The scene rectangle of `item` (x0, y0, x1, y1), grown by `grow` pixels on every side."""
    from PySide6.QtCore import QPointF

    top_left = item.mapToScene(QPointF(0, 0))
    return (
        int(top_left.x()) - grow,
        int(top_left.y()) - grow,
        int(top_left.x() + item.width()) + grow,
        int(top_left.y() + item.height()) + grow,
    )


def field_of(root: Any) -> Any:
    """The TextField or the ComboBox inside a bench component (its `field` alias cannot cross)."""
    return next(
        i
        for i in walk(root)
        if i.metaObject().className().startswith(("TextField", "ComboBox"))
    )


def values(value: Any) -> list[Any]:
    return list(value.toVariant() if hasattr(value, "toVariant") else value)


# --- the state dot -----------------------------------------------------------------------------------

DOTS = """
    Column {
        x: 20; y: 20; spacing: 12
        AppStateDot { objectName: "idle"; status: "idle"; text: "Not connected" }
        AppStateDot { objectName: "busy"; status: "busy"; text: "Connecting" }
        AppStateDot { objectName: "ok"; status: "ok"; text: "Connected" }
        AppStateDot { objectName: "warn"; status: "warn"; text: "No limits" }
        AppStateDot { objectName: "bad"; status: "bad"; text: "Not reachable" }
        AppStateDot { objectName: "accent"; status: "accent"; text: "In a run" }
    }
    property color accentColour: Theme.accent
    property color idleColour: Theme.textFaint
    property color okColour: Theme.success
    property color warnColour: Theme.warning
    property color badColour: Theme.danger
"""


@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("state", ["idle", "ok", "warn", "bad", "accent"])
def test_each_state_dot_draws_a_pixel_of_its_token_colour(
    show_window: Callable[..., Any], scheme: str, state: str
) -> None:
    shown = show_window(DOTS, scheme=scheme)
    image = shown.grab()
    expected = shown.window.property(f"{state}Colour")
    dot = child_named(shown.find(state), "dot")
    assert dot.isVisible()
    assert has_pixel(image, expected, box_around(dot))
    assert shown.warnings == []


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_busy_state_shows_a_spinner_in_place_of_the_dot(
    show_window: Callable[..., Any], scheme: str
) -> None:
    shown = show_window(DOTS, scheme=scheme)
    busy = shown.find("busy")
    assert child_named(busy, "spinner").isVisible()
    assert not child_named(busy, "dot").isVisible()
    ok = shown.find("ok")
    assert not child_named(ok, "spinner").isVisible()
    assert child_named(ok, "halo").isVisible()
    assert not child_named(shown.find("idle"), "halo").isVisible()


def animators(root: Any) -> list[Any]:
    from PySide6.QtCore import QObject

    return [
        found
        for found in root.findChildren(QObject)
        if checked_object(found, "an animator")
        .metaObject()
        .className()
        .startswith("QQuickNumberAnimation")
    ]


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_busy_dot_animates_nothing_when_it_is_not_visible(
    show_window: Callable[..., Any], scheme: str
) -> None:
    shown = show_window(DOTS, scheme=scheme)
    busy = shown.find("busy")
    turning = animators(busy)
    assert len(turning) == 1
    shown.wait_until(lambda: turning[0].property("running"), "the spinner did not turn")
    busy.setProperty("visible", False)
    shown.wait_until(
        lambda: not turning[0].property("running"), "a hidden spinner still turns"
    )
    busy.setProperty("visible", True)
    busy.setProperty("status", "ok")
    shown.wait_until(
        lambda: not turning[0].property("running"), "a spinner turns in the ok state"
    )
    # Every other state draws no animation either.
    for name in ("idle", "ok", "warn", "bad", "accent"):
        assert not any(a.property("running") for a in animators(shown.find(name)))


def text_item(root: Any) -> Any:
    """The label of a state dot: the item that shows its text and counts its lines."""
    return next(
        i
        for i in walk(root)
        if i.property("lineCount") is not None and i.property("text")
    )


def scene_x(item: Any, edge: str) -> float:
    rect = item.mapRectToScene(item.boundingRect())
    return rect.left() if edge == "left" else rect.right()


@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("state", ["idle", "ok", "warn", "bad", "accent", "busy"])
def test_the_gap_between_the_dot_or_spinner_and_the_text_is_one_token_in_every_state(
    show_window: Callable[..., Any], scheme: str, state: str
) -> None:
    shown = show_window(DOTS, scheme=scheme)
    root = shown.find(state)
    glyph = child_named(root, "spinner" if state == "busy" else "dot")
    gap = scene_x(text_item(root), "left") - scene_x(glyph, "right")
    assert gap == TOKENS["space2"], (state, gap)
    # The halo, drawn in the room kept at the left, stays inside the component.
    assert paints_outside(root) == []


QUIET = """
    Column {
        x: 20; y: 20; spacing: 12
        AppStateDot { objectName: "loud"; status: "ok"; text: "live" }
        AppStateDot { objectName: "quiet"; status: "ok"; text: "live"; quiet: true }
    }
    property color mutedColour: Theme.textMuted
    property color successColour: Theme.success
"""


@pytest.mark.parametrize("scheme", SCHEMES)
def test_a_quiet_state_dot_has_muted_detail_text_and_a_small_dot_without_halo(
    show_window: Callable[..., Any], scheme: str
) -> None:
    shown = show_window(QUIET, scheme=scheme)
    window = shown.window
    loud, quiet = shown.find("loud"), shown.find("quiet")
    assert child_named(loud, "halo").isVisible()
    assert not child_named(quiet, "halo").isVisible()
    assert child_named(quiet, "dot").property("width") < child_named(
        loud, "dot"
    ).property("width")
    label = text_item(quiet)
    assert label.property("color") == window.property("mutedColour")
    assert label.property("font").pixelSize() == TOKENS["textDetail"]
    assert text_item(loud).property("font").pixelSize() == TOKENS["textBody"]
    assert child_named(quiet, "dot").property("color") == window.property(
        "successColour"
    )
    assert has_pixel(
        shown.grab(),
        window.property("successColour"),
        box_around(child_named(quiet, "dot")),
    )
    assert paints_outside(quiet) == []


NAMED = """
    AppStateDot { id: dotNamed; x: 20; y: 20; status: "ok"; text: "Connected" }
    AppReading { id: readingNamed; x: 20; y: 80; value: "1.24"; unit: "pA" }
    AppReading { id: dashNamed; x: 20; y: 140; value: "\\u2013"; muted: true }
    property string dotName: dotNamed.Accessible.name
    property string readingName: readingNamed.Accessible.name
    property string dashName: dashNamed.Accessible.name
"""


def test_the_state_dot_and_the_reading_have_names(
    show_window: Callable[..., Any],
) -> None:
    shown = show_window(NAMED)
    assert shown.window.property("dotName") == "Connected"
    assert shown.window.property("readingName") == "1.24 pA"
    assert shown.window.property("dashName") == "–"


# --- the number field --------------------------------------------------------------------------------

NUMBER = """
    Column {
        x: 20; y: 20; spacing: 12; width: 240
        AppNumberField {
            objectName: "number"; label: "Maximum voltage"; unit: "V"; text: "25"
            property int accepts: 0
            property int edits: 0
            onAccepted: accepts++
            onEdited: edits++
        }
        AppButton { objectName: "after"; text: "After" }
        AppNumberField { objectName: "off"; label: "Off"; unit: "s"; text: "1"; enabled: false }
        AppNumberField { objectName: "compact"; compact: true; placeholderText: "Set to"; unit: "V" }
        AppTextField { objectName: "plain"; label: "Name"; width: 240 }
    }
"""


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_number_field_accepts_on_enter_and_edits_only_when_the_text_changed(
    show_window: Callable[..., Any], scheme: str
) -> None:
    from PySide6.QtCore import Qt

    shown = show_window(NUMBER, scheme=scheme)
    number = shown.find("number")
    shown.tab()
    assert shown.focus_name() == "number"
    assert shown.focus_item() is not None
    shown.key(Qt.Key.Key_Return)
    assert number.property("accepts") == 1
    shown.tab()  # leaves unchanged
    assert shown.focus_name() == "after"
    assert number.property("edits") == 0
    shown.key(Qt.Key.Key_Tab, Qt.KeyboardModifier.ShiftModifier)
    assert shown.focus_name() == "number"
    shown.type("5")
    assert number.property("text") != "25"
    shown.tab()
    assert number.property("edits") == 1
    shown.key(Qt.Key.Key_Tab, Qt.KeyboardModifier.ShiftModifier)
    shown.type("1")
    shown.key(Qt.Key.Key_Return)  # taken by Enter: leaving does not say it again
    assert number.property("accepts") == 2
    shown.tab()
    assert number.property("edits") == 1
    assert shown.warnings == []


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_number_field_takes_free_text_and_asks_for_a_number_pad(
    show_window: Callable[..., Any], scheme: str
) -> None:
    from PySide6.QtCore import Qt

    shown = show_window(NUMBER, scheme=scheme)
    number = shown.find("number")
    field = field_of(number)
    assert (
        field.property("inputMethodHints") == Qt.InputMethodHint.ImhFormattedNumbersOnly
    )
    shown.tab()
    shown.key(Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
    shown.type("1e-3 V")
    assert (
        number.property("text") == "1e-3 V"
    )  # nothing is refused here: the bridge checks


@pytest.mark.parametrize("scheme", SCHEMES)
def test_a_disabled_number_field_takes_no_focus(
    show_window: Callable[..., Any], scheme: str
) -> None:
    shown = show_window(NUMBER, scheme=scheme)
    names = []
    for _ in range(4):
        shown.tab()
        names.append(shown.focus_name())
    assert "off" not in names
    assert names[:3] == ["number", "after", "compact"]
    off = shown.find("off")
    assert not field_of(off).property("activeFocus")
    shown.click(off)
    assert shown.focus_name() != "off"


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_number_field_has_the_height_and_the_radius_of_the_text_field(
    show_window: Callable[..., Any], scheme: str
) -> None:
    shown = show_window(NUMBER, scheme=scheme)
    number = field_of(shown.find("number"))
    plain = field_of(shown.find("plain"))
    assert number.property("height") == plain.property("height")
    assert number.property("background").property("radius") == plain.property(
        "background"
    ).property("radius")
    compact = shown.find("compact")
    assert compact.property("height") == number.property("height")  # no label above it
    assert shown.find("number").property("height") > compact.property("height")


ROW = """
    RowLayout {
        objectName: "row"; x: 20; y: 20; spacing: 12; width: 540
        AppNumberField { objectName: "f1"; label: "Maximum voltage"; unit: "V"; text: "25"
            Layout.preferredWidth: 160 }
        AppNumberField { objectName: "f2"; label: "Largest jump"; unit: "V"; text: "x"
            Layout.preferredWidth: 160
            errorText: "Not a number, and a message long enough to wrap onto a second line." }
        AppNumberField { objectName: "f3"; label: "Delay between steps"; unit: "s"; text: "0.01"
            Layout.preferredWidth: 160 }
    }
"""


def y_of(item: Any) -> float:
    return item.mapRectToScene(item.boundingRect()).top()


@pytest.mark.parametrize("scheme", SCHEMES)
def test_a_row_of_number_fields_stays_aligned_when_one_shows_an_error(
    show_window: Callable[..., Any], scheme: str
) -> None:
    shown = show_window(ROW, scheme=scheme)
    names = ("f1", "f2", "f3")
    fields = [shown.find(n) for n in names]
    boxes = [field_of(f) for f in fields]
    labels = [
        next(i for i in walk(f) if i.property("text") == t)
        for f, t in zip(
            fields, ("Maximum voltage", "Largest jump", "Delay between steps")
        )
    ]
    units = [
        next(i for i in walk(f) if i.property("text") in ("V", "s")) for f in fields
    ]
    assert len({y_of(f) for f in fields}) == 1
    assert len({y_of(label) for label in labels}) == 1
    assert len({y_of(b) for b in boxes}) == 1
    assert len({y_of(u) for u in units}) == 1
    message = next(
        i
        for i in walk(fields[1])
        if str(i.property("text")).startswith("Not a number") and i.isVisible()
    )
    outline = boxes[1].property("background")
    assert y_of(message) >= y_of(outline) + outline.property("height")
    # It takes its own field taller and nobody else's.
    assert fields[1].property("height") > fields[0].property("height")
    assert fields[0].property("height") == fields[2].property("height")
    assert y_of(boxes[0]) == y_of(boxes[1])
    # Taking the error away moves nothing.
    before = [y_of(b) for b in boxes]
    fields[1].setProperty("errorText", "")
    shown.settle()
    assert [y_of(b) for b in boxes] == before


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_compact_number_field_has_its_token_width_in_a_row(
    show_window: Callable[..., Any], scheme: str
) -> None:
    source = """
        RowLayout {
            objectName: "row"; x: 20; y: 20; width: 600
            AppNumberField { objectName: "wide"; label: "A"; Layout.fillWidth: true }
            AppNumberField { objectName: "compact"; compact: true; placeholderText: "Set to"; unit: "V" }
            AppButton { text: "Set" }
        }
    """
    shown = show_window(source, scheme=scheme)
    assert shown.find("compact").property("width") == TOKENS["compactFieldWidth"]


@pytest.mark.parametrize("scheme", SCHEMES)
def test_a_long_unit_elides_at_a_share_of_the_field_and_the_value_keeps_room(
    show_window: Callable[..., Any], scheme: str
) -> None:
    minimum = TOKENS["space7"] * 2  # the narrowest a number field gets
    source = f"""
        AppNumberField {{
            objectName: "long"; x: 20; y: 20; width: {minimum}; unit: "Chilovolt per secondo"
            text: "123456"
        }}
    """
    shown = show_window(source, scheme=scheme)
    number = shown.find("long")
    field = field_of(number)
    unit = next(
        i for i in walk(number) if i.property("text") == "Chilovolt per secondo"
    )
    assert unit.property("truncated") is True
    left = unit.mapRectToItem(number, unit.boundingRect()).left()
    right = unit.mapRectToItem(number, unit.boundingRect()).right()
    assert left >= 0
    assert right <= number.property("width")
    assert (
        unit.property("width") <= number.property("width") * TOKENS["unitMaxShare"] + 1
    )
    room = (
        field.property("width")
        - field.property("leftPadding")
        - field.property("rightPadding")
    )
    assert (
        room
        >= number.property("width") * (1 - TOKENS["unitMaxShare"]) - TOKENS["space7"]
    )
    assert room >= TOKENS["space5"]  # the value keeps a usable width
    assert paints_outside(number) == []
    assert shown.warnings == []


LOOKS = """
    Column {
        x: 20; y: 20; spacing: 20; width: 240
        AppNumberField { objectName: "calm"; label: "Calm"; unit: "V"; text: "25" }
        AppNumberField { objectName: "wrong"; label: "Wrong"; unit: "V"; text: "x"; errorText: "Not a number." }
        AppNumberField { objectName: "empty"; label: "Empty"; unit: "V"; warn: true; placeholderText: "\\u2013" }
    }
    property color outlineColour: Theme.outline
    property color dangerColour: Theme.danger
    property color warningColour: Theme.warning
"""


def edge_has(image: Any, field: Any, colour: Any) -> bool:
    """True when the colour is on the field's top edge, just inside its box."""
    x0, y0, x1, _y1 = box_around(field)
    return has_pixel(image, colour, (x0 + 20, y0, x1 - 20, y0 + 2))


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_error_and_warning_outlines_and_the_message_under_the_field(
    show_window: Callable[..., Any], scheme: str
) -> None:
    shown = show_window(LOOKS, scheme=scheme)
    image = shown.grab()
    window = shown.window
    calm = field_of(shown.find("calm"))
    wrong = field_of(shown.find("wrong"))
    empty = field_of(shown.find("empty"))
    assert edge_has(image, calm, window.property("outlineColour"))
    assert not edge_has(image, calm, window.property("dangerColour"))
    assert edge_has(image, wrong, window.property("dangerColour"))
    assert edge_has(image, empty, window.property("warningColour"))
    assert not edge_has(image, empty, window.property("outlineColour"))
    message = next(
        i for i in walk(shown.find("wrong")) if i.property("text") == "Not a number."
    )
    assert message.isVisible()
    assert message.mapToItem(shown.find("wrong"), 0, 0).y() >= wrong.property("height")
    assert not any(
        i.isVisible() and i.property("text") == "Not a number."
        for i in walk(shown.find("calm"))
    )


@pytest.mark.parametrize("scheme", SCHEMES)
def test_a_long_value_never_runs_under_the_unit(
    show_window: Callable[..., Any], scheme: str
) -> None:
    source = """
        AppNumberField {
            objectName: "long"; x: 20; y: 20; width: 160; unit: "mV"
            text: "123456789012345678901234567890"
        }
        property color ground: Theme.surfaceCard
    """
    shown = show_window(source, scheme=scheme)
    image = shown.grab()
    number = shown.find("long")
    field = field_of(number)
    unit = next(i for i in walk(number) if i.property("text") == "mV")
    x0, y0, x1, y1 = box_around(field)
    unit_left = int(unit.mapToScene(unit.boundingRect().topLeft()).x())
    ground = shown.window.property("ground").name()
    # Between the end of the text area and the unit nothing but the field's own colour is drawn.
    gap_from = x1 - int(field.property("rightPadding"))
    assert gap_from < unit_left
    for x in range(gap_from, unit_left):
        for y in range(y0 + 4, y1 - 4):
            assert image.pixelColor(x, y).name() == ground, (x, y)


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_number_field_ring_shows_with_focus_and_its_target_is_tall_enough(
    show_window: Callable[..., Any], scheme: str
) -> None:
    shown = show_window(NUMBER, scheme=scheme)
    shown.tab()
    assert shown.ring_visible(shown.find("number"))
    assert field_of(shown.find("number")).property("height") >= TARGET_HEIGHT
    shown.tab(2)
    assert shown.focus_name() == "compact"
    assert not shown.ring_visible(shown.find("number"))
    assert shown.ring_visible(shown.find("compact"))
    assert shown.find("compact").property("height") >= TARGET_HEIGHT


NAMES = """
    AppNumberField { id: labelled; x: 20; y: 20; label: "Maximum voltage"; unit: "V"; errorText: "Too big." }
    AppNumberField { id: compact; x: 20; y: 100; compact: true; placeholderText: "Set to"; unit: "V" }
    property string labelledName: labelled.field.Accessible.name
    property string labelledDescription: labelled.field.Accessible.description
    property string compactName: compact.field.Accessible.name
"""


def test_the_number_field_names_itself_by_its_label_or_its_placeholder(
    show_window: Callable[..., Any],
) -> None:
    shown = show_window(NAMES)
    assert shown.window.property("labelledName") == "Maximum voltage"
    assert shown.window.property("labelledDescription") == "V Too big."
    assert shown.window.property("compactName") == "Set to"


# --- the reading -------------------------------------------------------------------------------------

READINGS = """
    AppReading { objectName: "value"; x: 20; y: 20; value: "1.24"; unit: "pA" }
    AppReading { objectName: "dash"; x: 20; y: 80; value: "\\u2013"; muted: true }
    property color mutedColour: Theme.textMuted
    property color textColour: Theme.text
    property int size: Theme.textReading
"""


@pytest.mark.parametrize("scheme", SCHEMES)
def test_a_reading_is_large_tabular_and_baseline_aligned_with_its_smaller_unit(
    show_window: Callable[..., Any], scheme: str
) -> None:
    shown = show_window(READINGS, scheme=scheme)
    reading = shown.find("value")
    texts = [i for i in walk(reading) if isinstance(i.property("text"), str)]
    number = next(t for t in texts if t.property("text") == "1.24")
    unit = next(t for t in texts if t.property("text") == "pA")
    assert number.property("font").pixelSize() == shown.window.property("size")
    assert unit.property("font").pixelSize() < number.property("font").pixelSize()
    assert number.property("color") == shown.window.property("textColour")
    assert unit.property("color") == shown.window.property("mutedColour")
    base_number = number.mapToScene(
        number.boundingRect().topLeft()
    ).y() + number.property("baselineOffset")
    base_unit = unit.mapToScene(unit.boundingRect().topLeft()).y() + unit.property(
        "baselineOffset"
    )
    assert abs(base_number - base_unit) <= 1
    dash = next(i for i in walk(shown.find("dash")) if i.property("text") == "–")
    assert dash.property("color") == shown.window.property("mutedColour")
    assert shown.warnings == []


# --- the instrument card -----------------------------------------------------------------------------

CARD = """
    Column {
        x: 20; y: 20; spacing: 16; width: 320
        AppInstrumentCard {
            objectName: "card"; name: "smu1"; tag: "Simulated"; description: "Simulated source meter"
            address: "SIM::1"; status: "ok"; statusText: "Connected"; channels: ["a", "b"]
            hasMenu: true; menuLabel: "Instrument menu"
            property int clicks: 0
            property int activations: 0
            onClicked: clicks++
            onActivated: activations++
        }
        AppInstrumentCard {
            objectName: "failed"; name: "smu2"; tag: "Simulated"; description: "Simulated source meter"
            address: "SIM::7"; status: "bad"; statusText: "Not reachable: nothing answers at SIM::7"
            actionText: "Try again"
            property int tries: 0
            onActionClicked: tries++
        }
        AppInstrumentCard {
            objectName: "idle"; name: "smu3"; description: "Source meter"; address: "GPIB0::3"
            status: "idle"; statusText: "Not connected"
        }
    }
"""


@pytest.mark.parametrize("scheme", SCHEMES)
def test_tab_reaches_the_instrument_cards_and_their_action_with_the_right_looks(
    show_window: Callable[..., Any], scheme: str
) -> None:
    shown = show_window(CARD, scheme=scheme, height=700)
    shown.tab()
    assert shown.focus_name() == "card"
    assert shown.selection_ring(shown.find("card"))
    assert not shown.ring_visible(shown.find("card"))
    shown.tab()
    assert shown.focus_name() == "failed"
    shown.tab()
    assert shown.focus_name() == "actionButton"
    assert shown.ring_visible(shown.find("failed"))
    shown.tab()
    assert shown.focus_name() == "idle"
    for name in ("card", "failed", "idle"):
        assert shown.find(name).property("height") >= TARGET_HEIGHT
    assert shown.find("card").property("height") == TOKENS["instrumentCardHeight"]
    action = child_named(shown.find("failed"), "actionButton")
    assert action.property("height") >= TARGET_HEIGHT
    assert shown.warnings == []


@pytest.mark.parametrize("scheme", SCHEMES)
def test_a_click_on_an_instrument_card_gives_focus_without_a_ring(
    show_window: Callable[..., Any], scheme: str
) -> None:
    shown = show_window(CARD, scheme=scheme, height=700)
    card = shown.find("idle")
    shown.click(card)
    assert shown.focus_name() == "idle"
    assert not shown.selection_ring(card)
    assert not shown.ring_visible(card)


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_action_is_clicked_by_the_mouse_and_by_tab_and_space(
    show_window: Callable[..., Any], scheme: str
) -> None:
    from PySide6.QtCore import Qt

    shown = show_window(CARD, scheme=scheme, height=700)
    failed = shown.find("failed")
    action = child_named(failed, "actionButton")
    shown.click(action)
    assert failed.property("tries") == 1
    shown.find("card").forceActiveFocus(Qt.FocusReason.TabFocusReason)
    shown.tab(2)
    assert shown.focus_name() == "actionButton"
    shown.key(Qt.Key.Key_Space)
    assert failed.property("tries") == 2
    shown.key(Qt.Key.Key_Return)
    assert failed.property("tries") == 3
    # The action is a button of its own: the card itself was not activated or clicked by it.
    assert shown.find("card").property("clicks") == 0
    assert shown.find("card").property("activations") == 0


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_chips_show_only_without_an_action_and_the_names_are_given(
    show_window: Callable[..., Any], scheme: str
) -> None:
    shown = show_window(CARD, scheme=scheme, height=700)
    card = shown.find("card")
    chips = [i for i in walk(card) if i.property("text") in ("a", "b")]
    assert len(chips) == 2
    failed = shown.find("failed")
    assert not child_named(card, "actionButton").isVisible()
    assert child_named(failed, "actionButton").isVisible()
    assert not any(
        i.isVisible() and i.property("text") in ("a", "b") for i in walk(failed)
    )


CARD_NAMES = """
    AppInstrumentCard {
        id: named; x: 20; y: 20; width: 300; name: "smu1"; description: "Simulated source meter"
        address: "SIM::1"; status: "ok"; statusText: "Connected"; channels: ["a", "b"]
    }
    property string cardName: named.Accessible.name
    property string cardDescription: named.Accessible.description
"""


def test_an_instrument_card_is_named_by_its_name_and_described_by_the_rest(
    show_window: Callable[..., Any],
) -> None:
    shown = show_window(CARD_NAMES)
    assert shown.window.property("cardName") == "smu1"
    description = shown.window.property("cardDescription")
    for part in ("Simulated source meter", "SIM::1", "Connected", "a b"):
        assert part in description


GRID_OF_CARDS = """
    AppCardGrid {
        objectName: "grid"; x: 0; y: 0; width: 700; height: 600; label: "Instruments"
        model: [{ n: "smu1" }, { n: "smu2" }, { n: "smu3" }, { n: "smu4" }]
        delegate: AppInstrumentCard {
            required property var modelData
            name: modelData.n; description: "Source meter"; address: "SIM::1"
            status: "ok"; statusText: "Connected"; channels: ["a"]; hasMenu: true; menuLabel: "Menu"
        }
        property int activated_index: -1
        property var asked: []
        onActivated: index => activated_index = index
        onMenuRequested: (index, where) => asked = asked.concat([index])
    }
"""


@pytest.mark.parametrize("scheme", SCHEMES)
def test_in_a_card_grid_the_instrument_card_behaves_as_the_select_card(
    show_window: Callable[..., Any], scheme: str
) -> None:
    from PySide6.QtCore import Qt

    shown = show_window(GRID_OF_CARDS, scheme=scheme, width=700, height=600)
    grid = shown.find("grid")
    shown.tab()
    assert shown.focus_name() == "grid"
    columns = grid.property("columns")
    assert columns == 2
    assert grid.property("currentIndex") == 0
    shown.key(Qt.Key.Key_Right)
    assert grid.property("currentIndex") == 1
    shown.key(Qt.Key.Key_Down)
    assert grid.property("currentIndex") == 3
    shown.key(Qt.Key.Key_Left)
    assert grid.property("currentIndex") == 2
    shown.key(Qt.Key.Key_Up)
    assert grid.property("currentIndex") == 0
    shown.key(Qt.Key.Key_Return)
    assert grid.property("activated_index") == 0
    shown.key(Qt.Key.Key_Menu)
    assert values(grid.property("asked")) == [0]
    shown.key(Qt.Key.Key_F10, Qt.KeyboardModifier.ShiftModifier)
    assert values(grid.property("asked")) == [0, 0]
    current = next(i for i in walk(grid) if i.property("name") == "smu1")
    assert current.property("selected") is True
    assert shown.selection_ring(current)  # the one look for the current card
    other = next(i for i in walk(grid) if i.property("name") == "smu2")
    assert other.property("selected") is False
    assert not shown.selection_ring(other)
    assert shown.warnings == []


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_instrument_card_asks_for_a_menu_with_its_button_and_a_right_click(
    show_window: Callable[..., Any], scheme: str
) -> None:
    from PySide6.QtCore import Qt

    shown = show_window(CARD, scheme=scheme, height=700)
    card = shown.find("card")
    asked: list[Any] = []
    card.menuRequested.connect(lambda where: asked.append(where))
    shown.hover(card)
    more = child_named(card, "moreButton")
    assert more.property("opacity") == 1
    shown.click(more)
    assert len(asked) == 1
    shown.click_at(card, Qt.MouseButton.RightButton, across=1 / 3)
    assert len(asked) == 2


@pytest.mark.parametrize("scheme", SCHEMES)
def test_a_two_line_state_text_stays_inside_the_card_at_the_minimum_card_width(
    show_window: Callable[..., Any], scheme: str
) -> None:
    source = f"""
        AppInstrumentCard {{
            objectName: "subject"; x: 20; y: 20; width: {TOKENS["cardMinWidth"]}
            name: "smu2"; description: "Simulated source meter"; address: "SIM::7"; status: "bad"
            statusText: "Not reachable: nothing answers at SIM::7"; actionText: "Try again"
        }}
    """
    shown = show_window(source, scheme=scheme)
    card = shown.find("subject")
    label = next(
        i
        for i in walk(card)
        if str(i.property("text")).startswith("Not reachable")
        and i.property("lineCount") is not None
        and i.isVisible()
    )
    assert label.property("lineCount") == 2
    assert paints_outside(card) == []
    button = child_named(card, "actionButton")
    assert label.mapToScene(label.boundingRect().topRight()).x() <= (
        button.mapToScene(button.boundingRect().topLeft()).x()
    )
    assert shown.warnings == []


# --- the channel card --------------------------------------------------------------------------------

CHANNEL = """
    Column {
        x: 20; y: 20; spacing: 16; width: 400
        AppButton { objectName: "before"; text: "Before" }
        AppChannelCard {
            id: card
            objectName: "channel"; title: "gate"; subtitle: "Source meter"; tag: "Limits set"
            tagTone: "success"
            width: 400
            AppComboBox {
                id: channelCombo
                objectName: "channelCombo"; currentValue: "a"; Layout.fillWidth: true
                onActivated: value => currentValue = value
                model: [{ value: "a", text: "smu1 \\u00b7 channel a" }, { value: "b", text: "smu1 \\u00b7 channel b" }]
            }
            AppNumberField { objectName: "first"; label: "Maximum voltage"; unit: "V"; text: "25"; Layout.fillWidth: true }
            AppNumberField { objectName: "second"; label: "Largest jump"; unit: "V"; text: "1"; Layout.fillWidth: true }
            AppButton { objectName: "set"; text: "Set"; Layout.alignment: Qt.AlignRight }
        }
        AppButton { objectName: "after"; text: "After" }
    }
    property string cardName: card.Accessible.name
    property bool isGroup: card.Accessible.role === Accessible.Grouping
    property color plain: Theme.divider
    property color accent: Theme.accent
    property bool channelPopupOpen: card.children.length >= 0 && channelCombo.field.popup.visible
"""


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_channel_card_shows_the_selection_look_while_a_child_has_the_focus(
    show_window: Callable[..., Any], scheme: str
) -> None:
    from PySide6.QtCore import Qt

    shown = show_window(CHANNEL, scheme=scheme, height=700)
    card = shown.find("channel")
    assert not shown.selection_ring(card)
    shown.tab()
    assert shown.focus_name() == "before"
    assert not shown.selection_ring(card)
    shown.tab()
    assert shown.focus_name() == "channelCombo"
    assert shown.selection_ring(card)
    assert card.property("within") is True
    shown.tab()
    assert shown.focus_name() == "first"
    assert shown.selection_ring(card)
    shown.tab(2)
    assert shown.focus_name() == "set"
    assert shown.selection_ring(card)
    shown.tab()
    assert shown.focus_name() == "after"
    assert not shown.selection_ring(card)
    assert card.property("within") is False
    shown.key(Qt.Key.Key_Tab, Qt.KeyboardModifier.ShiftModifier)
    assert shown.selection_ring(card)
    assert shown.warnings == []


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_channel_card_tab_order_follows_the_order_of_its_children(
    show_window: Callable[..., Any], scheme: str
) -> None:
    shown = show_window(CHANNEL, scheme=scheme, height=700)
    order = []
    for _ in range(6):
        shown.tab()
        order.append(shown.focus_name())
    assert order == ["before", "channelCombo", "first", "second", "set", "after"]


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_channel_card_takes_the_look_from_a_click_in_a_child_and_loses_it(
    show_window: Callable[..., Any], scheme: str
) -> None:
    shown = show_window(CHANNEL, scheme=scheme, height=700)
    card = shown.find("channel")
    shown.click(field_of(shown.find("first")))
    assert shown.selection_ring(card)
    shown.click(shown.find("after"))
    assert not shown.selection_ring(card)


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_channel_card_is_a_named_group_and_not_a_tab_stop_itself(
    show_window: Callable[..., Any], scheme: str
) -> None:
    shown = show_window(CHANNEL, scheme=scheme, height=700)
    assert shown.window.property("cardName") == "gate"
    assert shown.window.property("isGroup") is True
    card = shown.find("channel")
    assert card.property("focusPolicy") == 0  # Qt.NoFocus
    for _ in range(8):
        shown.tab()
        assert shown.focus_name() != "channel"


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_channel_card_border_is_plain_then_accent(
    show_window: Callable[..., Any], scheme: str
) -> None:
    shown = show_window(CHANNEL, scheme=scheme, height=700)
    card = shown.find("channel")

    def border(image: Any) -> Any:
        x0, y0, x1, _y1 = box_around(card)
        return image.pixelColor((x0 + x1) // 2, y0)

    window = shown.window
    assert border(shown.grab()).name() == window.property("plain").name()
    shown.tab(2)
    assert border(shown.grab()).name() == window.property("accent").name()


@pytest.mark.parametrize("scheme", SCHEMES)
def test_a_combo_box_works_inside_a_channel_card(
    show_window: Callable[..., Any], scheme: str
) -> None:
    from PySide6.QtCore import Qt

    shown = show_window(CHANNEL, scheme=scheme, height=700)
    combo = shown.find("channelCombo")
    shown.tab(2)
    assert shown.focus_name() == "channelCombo"
    shown.key(Qt.Key.Key_Space)
    shown.wait_until(
        lambda: shown.window.property("channelPopupOpen"),
        "the combo box popup did not open",
    )
    assert shown.selection_ring(shown.find("channel"))  # the card keeps its look
    shown.key(Qt.Key.Key_Down)
    shown.key(Qt.Key.Key_Return)
    shown.wait_until(
        lambda: not shown.window.property("channelPopupOpen"),
        "the combo box popup did not close",
    )
    assert combo.property("currentValue") == "b"
    assert shown.focus_name() == "channelCombo"


# --- the tag and the button --------------------------------------------------------------------------

TAGS = """
    Row {
        x: 20; y: 20; spacing: 12
        AppTag { objectName: "success"; text: "Limits set"; tone: "success" }
        AppTag { objectName: "warning"; text: "No limits"; tone: "warning" }
        AppTag { objectName: "neutral"; text: "Simulated"; tone: "neutral" }
    }
    property color successFill: Theme.successSurface
    property color successText: Theme.success
    property color warningFill: Theme.warningSurface
    property color warningText: Theme.warning
    property color warningLine: Theme.warningLine
"""


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_tag_has_a_success_and_a_warning_tone_with_a_tinted_fill_and_readable_text(
    show_window: Callable[..., Any], scheme: str
) -> None:
    shown = show_window(TAGS, scheme=scheme)
    image = shown.grab()
    window = shown.window
    ok = shown.find("success")
    warn = shown.find("warning")
    assert has_pixel(image, window.property("successFill"), box_around(ok))
    assert has_pixel(image, window.property("successText"), box_around(ok))
    assert has_pixel(image, window.property("warningFill"), box_around(warn))
    assert has_pixel(image, window.property("warningText"), box_around(warn))
    assert has_pixel(image, window.property("warningLine"), box_around(warn))
    assert not has_pixel(image, window.property("warningLine"), box_around(ok))
    assert ok.property("height") == TOKENS["tagHeight"]


BUTTONS = """
    Row {
        x: 20; y: 20; spacing: 12
        AppButton { objectName: "warn"; text: "Work without limits\\u2026"; tone: "warning"; iconName: "triangle-alert" }
        AppButton { objectName: "small"; text: "Try again"; small: true }
        AppButton { objectName: "plain"; text: "Plain" }
        AppButton { objectName: "plainWarn"; text: "Off"; tone: "warning"; enabled: false }
    }
    property color warningText: Theme.warning
    property color warningLine: Theme.warningLine
    property color outline: Theme.outline
"""


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_warning_button_has_a_warning_outline_and_text_and_the_small_one_is_28_high(
    show_window: Callable[..., Any], scheme: str
) -> None:
    shown = show_window(BUTTONS, scheme=scheme)
    image = shown.grab()
    window = shown.window
    warn = shown.find("warn")
    assert has_pixel(image, window.property("warningText"), box_around(warn))
    assert has_pixel(image, window.property("warningLine"), box_around(warn))
    assert not has_pixel(image, window.property("outline"), box_around(warn))
    assert has_pixel(image, window.property("outline"), box_around(shown.find("plain")))
    assert not has_pixel(
        image, window.property("warningText"), box_around(shown.find("plainWarn"))
    )
    small = shown.find("small")
    assert small.property("height") == TOKENS["controlHeightSmall"]
    assert small.property("height") >= TARGET_HEIGHT
    assert warn.property("height") == TOKENS["controlHeight"]


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_warning_and_small_buttons_take_tab_with_a_ring_and_a_name(
    show_window: Callable[..., Any], scheme: str
) -> None:
    from PySide6.QtCore import Qt

    shown = show_window(BUTTONS, scheme=scheme)
    for name in ("warn", "small", "plain"):
        shown.tab()
        assert shown.focus_name() == name
        assert shown.ring_visible(shown.find(name))
        assert shown.find(name).property("text") != ""
    shown.tab()
    assert shown.focus_name() != "plainWarn"  # disabled
    shown.find("small").forceActiveFocus(Qt.FocusReason.MouseFocusReason)
    shown.settle()
    assert not shown.ring_visible(shown.find("small"))


# --- the confirm dialog ------------------------------------------------------------------------------

CONFIRM = """
    AppButton { objectName: "opener"; x: 20; y: 20; text: "Open" }
    AppConfirmDialog {
        id: dialog
        objectName: "dialog"
        title: "Work without limits?"
        message: "NanoApp will send the gate whatever voltage an experiment asks, in one jump."
        confirmText: "&Confirm (10)"
        confirmWidthText: "&Confirm (10)"
        cancelText: "Cancel"
        alternateText: "Set limits"
        confirmEnabled: false
        danger: true
        property int confirms: 0
        property int cancels: 0
        property int alternates: 0
        onConfirmed: confirms++
        onCancelled: cancels++
        onAlternate: alternates++
    }
"""


def open_dialog(shown: Any) -> Any:
    dialog = shown.find("dialog")
    dialog.open()
    shown.wait_until(lambda: dialog.property("opened"), "the dialog did not open")
    shown.settle()
    return dialog


def button_named(dialog: Any, text: str) -> Any:
    return next(
        i
        for i in walk(dialog.property("contentItem"))
        if i.metaObject().className().startswith("AppButton")
        and i.property("text") == text
    )


def focus_text(shown: Any) -> Any:
    return shown.focus_item().property("text")


def confirm_button(dialog: Any) -> Any:
    return next(
        i
        for i in walk(dialog.property("contentItem"))
        if i.objectName() == "confirmButton"
    )


@pytest.mark.parametrize("scheme", SCHEMES)
def test_a_disabled_confirm_button_is_dim_unfocusable_and_cannot_be_clicked(
    show_window: Callable[..., Any], scheme: str
) -> None:
    shown = show_window(CONFIRM, scheme=scheme)
    dialog = open_dialog(shown)
    confirm = confirm_button(dialog)
    assert confirm.property("enabled") is False
    assert confirm.property("visible") is True
    cancel = button_named(dialog, "Cancel")
    assert cancel.property("enabled") is True
    assert focus_text(shown) == "Cancel"  # the default focus is Cancel
    shown.click(confirm)
    assert dialog.property("confirms") == 0
    assert dialog.property("opened") is True
    assert shown.warnings == []


@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("key", ["Key_Return", "Key_Enter", "Key_Space"])
def test_enter_return_and_space_do_not_confirm_while_it_is_disabled(
    show_window: Callable[..., Any], scheme: str, key: str
) -> None:
    from PySide6.QtCore import Qt

    shown = show_window(CONFIRM, scheme=scheme)
    open_dialog(shown)
    shown.key(getattr(Qt.Key, key))
    assert shown.find("dialog").property("confirms") == 0


@pytest.mark.parametrize("scheme", SCHEMES)
def test_tab_never_lands_on_the_disabled_confirm_button_and_tab_then_space_cannot_confirm(
    show_window: Callable[..., Any], scheme: str
) -> None:
    from PySide6.QtCore import Qt

    shown = show_window(CONFIRM, scheme=scheme)
    dialog = open_dialog(shown)
    seen = []
    for _ in range(5):
        shown.tab()
        assert shown.focus_name() != "confirmButton"
        seen.append(shown.focus_item().property("text"))
    assert set(seen) == {"Cancel", "Set limits"}
    shown.tab()
    shown.key(Qt.Key.Key_Space)
    assert dialog.property("confirms") == 0


@pytest.mark.parametrize("scheme", SCHEMES)
def test_an_accelerator_does_not_confirm_while_it_is_disabled(
    show_window: Callable[..., Any], scheme: str
) -> None:
    from PySide6.QtCore import Qt

    shown = show_window(CONFIRM, scheme=scheme)
    dialog = open_dialog(shown)
    shown.key(Qt.Key.Key_C, Qt.KeyboardModifier.AltModifier)
    assert dialog.property("confirms") == 0
    assert dialog.property("opened") is True


@pytest.mark.parametrize("scheme", SCHEMES)
def test_enabling_the_confirm_button_while_open_makes_it_work_without_moving_the_focus(
    show_window: Callable[..., Any], scheme: str
) -> None:
    from PySide6.QtCore import Qt

    shown = show_window(CONFIRM, scheme=scheme)
    dialog = open_dialog(shown)
    assert focus_text(shown) == "Cancel"
    dialog.setProperty("confirmEnabled", True)
    shown.settle()
    assert focus_text(shown) == "Cancel"
    assert confirm_button(dialog).property("enabled") is True
    assert dialog.property("opened") is True
    shown.tab(2)  # Cancel, Set limits, Confirm
    assert shown.focus_name() == "confirmButton"
    shown.key(Qt.Key.Key_Return)
    assert dialog.property("confirms") == 1
    assert dialog.property("cancels") == 0


@pytest.mark.parametrize("scheme", SCHEMES)
def test_a_click_confirms_once_the_button_is_enabled(
    show_window: Callable[..., Any], scheme: str
) -> None:
    shown = show_window(CONFIRM, scheme=scheme)
    dialog = open_dialog(shown)
    dialog.setProperty("confirmEnabled", True)
    shown.settle()
    shown.click(confirm_button(dialog))
    assert dialog.property("confirms") == 1


@pytest.mark.parametrize("scheme", SCHEMES)
def test_changing_the_confirm_text_does_not_change_the_dialog_or_the_button_width(
    show_window: Callable[..., Any], scheme: str
) -> None:
    shown = show_window(CONFIRM, scheme=scheme)
    dialog = open_dialog(shown)
    confirm = confirm_button(dialog)
    assert focus_text(shown) == "Cancel"
    widths = set()
    positions = set()
    for text in ("&Confirm (10)", "&Confirm (9)", "&Confirm (1)", "&Confirm"):
        dialog.setProperty("confirmText", text)
        shown.settle()
        widths.add((dialog.property("width"), confirm.property("width")))
        positions.add(
            (
                confirm.mapToScene(confirm.boundingRect().topLeft()).x(),
                confirm.mapToScene(confirm.boundingRect().topRight()).x(),
            )
        )
    assert len(widths) == 1
    assert len(positions) == 1
    assert focus_text(shown) == "Cancel"
    assert dialog.property("opened") is True


@pytest.mark.parametrize("scheme", SCHEMES)
def test_disabling_confirm_while_it_has_the_focus_hands_the_focus_to_cancel(
    show_window: Callable[..., Any], scheme: str
) -> None:
    shown = show_window(CONFIRM, scheme=scheme)
    dialog = open_dialog(shown)
    dialog.setProperty("confirmEnabled", True)
    shown.settle()
    shown.tab(2)
    assert shown.focus_name() == "confirmButton"
    dialog.setProperty("confirmEnabled", False)
    shown.settle()
    assert focus_text(shown) == "Cancel"
    assert shown.ring_visible(button_named(dialog, "Cancel"))
    assert dialog.property("opened") is True


DEFAULT_WIDTH = """
    AppConfirmDialog {
        id: dialog
        objectName: "dialog"
        title: "Work without limits?"
        message: "NanoApp will send the gate whatever voltage an experiment asks."
        confirmText: "Confirm (10)"
        cancelText: "Cancel"
        confirmEnabled: false
    }
"""


@pytest.mark.parametrize("scheme", SCHEMES)
def test_without_a_width_text_the_dialog_still_does_not_resize_while_open(
    show_window: Callable[..., Any], scheme: str
) -> None:
    shown = show_window(DEFAULT_WIDTH, scheme=scheme)
    dialog = open_dialog(shown)
    confirm = confirm_button(dialog)
    seen = set()
    for text in (
        "Confirm (10)",
        "Confirm (9)",
        "Confirm (5)",
        "Confirm (1)",
        "Confirm",
    ):
        dialog.setProperty("confirmText", text)
        shown.settle()
        seen.add(
            (
                dialog.property("width"),
                confirm.property("width"),
                confirm.mapToScene(confirm.boundingRect().topLeft()).x(),
            )
        )
    assert len(seen) == 1
    assert focus_text(shown) == "Cancel"
    # A new opening starts again from the text it has then.
    dialog.close()
    shown.wait_until(lambda: not dialog.property("opened"), "the dialog did not close")
    first_width = confirm.property("width")
    dialog.open()
    shown.wait_until(lambda: dialog.property("opened"), "the dialog did not open")
    shown.settle()
    assert confirm.property("width") < first_width


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_alternate_button_sits_between_the_two_and_emits_alternate(
    show_window: Callable[..., Any], scheme: str
) -> None:
    shown = show_window(CONFIRM, scheme=scheme)
    dialog = open_dialog(shown)
    alternate = button_named(dialog, "Set limits")
    cancel = button_named(dialog, "Cancel")
    confirm = confirm_button(dialog)
    x = [
        i.mapToScene(i.boundingRect().topLeft()).x()
        for i in (cancel, alternate, confirm)
    ]
    assert x == sorted(x)
    assert alternate.property("variant") == "quiet"
    shown.click(alternate)
    assert dialog.property("alternates") == 1
    assert dialog.property("confirms") == 0
    assert dialog.property("cancels") == 0
    shown.wait_until(lambda: not dialog.property("opened"), "the dialog did not close")


@pytest.mark.parametrize("scheme", SCHEMES)
def test_without_an_alternate_text_there_is_no_third_button_and_no_gap_for_it(
    show_window: Callable[..., Any], scheme: str
) -> None:
    shown = show_window(CONFIRM, scheme=scheme)
    dialog = shown.find("dialog")
    dialog.setProperty("alternateText", "")
    dialog.setProperty("confirmEnabled", True)
    dialog.open()
    shown.wait_until(lambda: dialog.property("opened"), "the dialog did not open")
    shown.settle()
    cancel = button_named(dialog, "Cancel")
    confirm = confirm_button(dialog)
    gap = (
        confirm.mapToScene(confirm.boundingRect().topLeft()).x()
        - cancel.mapToScene(cancel.boundingRect().topRight()).x()
    )
    assert gap == TOKENS["space2"]
    shown.tab()
    assert shown.focus_name() == "confirmButton"
    assert not any(
        i.objectName() == "alternateButton" and i.isVisible()
        for i in walk(dialog.property("contentItem"))
    )


@pytest.mark.parametrize("scheme", SCHEMES)
def test_cancel_and_escape_cancel_and_the_default_dialog_still_confirms(
    show_window: Callable[..., Any], scheme: str
) -> None:
    from PySide6.QtCore import Qt

    shown = show_window(CONFIRM, scheme=scheme)
    dialog = open_dialog(shown)
    shown.key(Qt.Key.Key_Escape)
    shown.wait_until(lambda: dialog.property("cancels") == 1, "Esc did not cancel")
    assert dialog.property("confirms") == 0
    assert dialog.property("confirmEnabled") is False
    plain = show_window(
        'AppConfirmDialog { objectName: "dialog"; title: "T"; message: "M"; confirmText: "Yes"; cancelText: "No"\n'
        "  property int confirms: 0; onConfirmed: confirms++ }",
        scheme=scheme,
    )
    other = plain.find("dialog")
    assert other.property("confirmEnabled") is True
    assert other.property("alternateText") == ""


# --- the combo box -----------------------------------------------------------------------------------

COMBOS = """
    Column {
        x: 20; y: 20; spacing: 16; width: 320
        AppButton { objectName: "before"; text: "Before" }
        AppComboBox {
            id: combo
            objectName: "combo"; label: "Channel"; currentValue: "a"
            property var picked: []
            model: [{ value: "a", text: "smu1 \\u00b7 channel a" }, { value: "b", text: "smu1 \\u00b7 channel b" },
                    { value: "c", text: "smu2 \\u00b7 channel a" }]
            onActivated: value => { currentValue = value; picked = picked.concat([value]) }
        }
        AppComboBox {
            id: offCombo
            objectName: "off"; label: "Off"; currentValue: "a"; enabled: false
            model: [{ value: "a", text: "Nothing to choose" }]
        }
        AppButton { objectName: "after"; text: "After" }
    }
    property bool popupOpen: combo.field.popup.visible
    property color overlay: Theme.surfaceOverlay
    property Item popupContent: combo.field.popup.contentItem
    property bool popupOpened: combo.field.popup.opened
    property real popupWidth: combo.field.popup.width
    property bool offPopupOpen: offCombo.field.popup.visible
"""


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_combo_box_opens_by_click_space_and_alt_down(
    show_window: Callable[..., Any], scheme: str
) -> None:
    from PySide6.QtCore import Qt

    shown = show_window(COMBOS, scheme=scheme, height=600)
    window = shown.window
    field = field_of(shown.find("combo"))
    shown.click(field)
    shown.wait_until(lambda: window.property("popupOpen"), "a click did not open it")
    shown.key(Qt.Key.Key_Escape)
    shown.wait_until(lambda: not window.property("popupOpen"), "Esc did not close it")
    assert shown.focus_name() == "combo"
    shown.key(Qt.Key.Key_Space)
    shown.wait_until(lambda: window.property("popupOpen"), "Space did not open it")
    shown.key(Qt.Key.Key_Escape)
    shown.wait_until(lambda: not window.property("popupOpen"), "Esc did not close it")
    shown.key(Qt.Key.Key_Down, Qt.KeyboardModifier.AltModifier)
    shown.wait_until(lambda: window.property("popupOpen"), "Alt+Down did not open it")
    shown.key(Qt.Key.Key_Escape)
    shown.wait_until(lambda: not window.property("popupOpen"), "Esc did not close it")
    assert shown.focus_name() == "combo"
    assert shown.warnings == []


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_combo_box_moves_with_the_arrows_picks_with_enter_and_gives_the_focus_back(
    show_window: Callable[..., Any], scheme: str
) -> None:
    from PySide6.QtCore import Qt

    shown = show_window(COMBOS, scheme=scheme, height=600)
    window = shown.window
    combo = shown.find("combo")
    shown.tab(2)
    assert shown.focus_name() == "combo"
    assert shown.ring_visible(combo)
    shown.key(Qt.Key.Key_Return)
    shown.wait_until(lambda: window.property("popupOpen"), "Enter did not open it")
    shown.key(Qt.Key.Key_Down)
    shown.key(Qt.Key.Key_Down)
    shown.key(Qt.Key.Key_Up)
    shown.key(Qt.Key.Key_Return)
    shown.wait_until(lambda: not window.property("popupOpen"), "Enter did not close it")
    assert combo.property("currentValue") == "b"
    assert values(combo.property("picked")) == ["b"]
    assert shown.focus_name() == "combo"
    assert shown.ring_visible(combo)
    shown.tab()
    assert shown.focus_name() == "after"  # the focus left the combo box, not its list


@pytest.mark.parametrize("scheme", SCHEMES)
def test_escape_keeps_the_value_and_a_closed_popup_returns_the_focus(
    show_window: Callable[..., Any], scheme: str
) -> None:
    from PySide6.QtCore import Qt

    shown = show_window(COMBOS, scheme=scheme, height=600)
    window = shown.window
    combo = shown.find("combo")
    shown.tab(2)
    shown.key(Qt.Key.Key_Space)
    shown.wait_until(lambda: window.property("popupOpen"), "Space did not open it")
    shown.key(Qt.Key.Key_Down)
    shown.key(Qt.Key.Key_Escape)
    shown.wait_until(lambda: not window.property("popupOpen"), "Esc did not close it")
    assert combo.property("currentValue") == "a"
    assert values(combo.property("picked")) == []
    assert shown.focus_name() == "combo"


EDGE = """
    AppComboBox {
        id: edge
        objectName: "edge"; x: 20; y: %(y)d; width: 240; currentValue: "a"
        model: [{ value: "a", text: "One" }, { value: "b", text: "Two" }, { value: "c", text: "Three" },
                { value: "d", text: "Four" }, { value: "e", text: "Five" }, { value: "f", text: "Six" },
                { value: "g", text: "Seven" }, { value: "h", text: "Eight" }]
    }
    property bool popupOpened: edge.field.popup.opened
    property Item popupContent: edge.field.popup.contentItem
    property Item popupItem: edge.field.popup.contentItem.parent
"""


def popup_rect(shown: Any) -> Any:
    window = shown.window
    item = window.property("popupItem")
    return item.mapRectToScene(item.boundingRect())


@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("y", [10, 200, 240, 270])
def test_the_combo_box_list_opens_upward_when_short_of_room_and_never_leaves_the_window(
    show_window: Callable[..., Any], scheme: str, y: int
) -> None:
    height = 300
    shown = show_window(EDGE % {"y": y}, scheme=scheme, width=400, height=height)
    window = shown.window
    field = field_of(shown.find("edge"))
    shown.click(field)
    shown.wait_until(lambda: window.property("popupOpened"), "the popup did not open")
    shown.settle()
    rect = popup_rect(shown)
    box = field.mapRectToScene(field.boundingRect())
    assert rect.top() >= 0
    assert rect.bottom() <= height
    # The field stays visible and reachable: the list covers none of it.
    assert rect.bottom() <= box.top() + 1 or rect.top() >= box.bottom() - 1
    if y == 10:
        assert rect.top() >= box.bottom()  # room below: it opens downward
    if y >= 240:
        assert rect.bottom() <= box.top() + 1  # no room below: upward
    assert rect.height() >= TOKENS["menuItemHeight"] * 2
    assert shown.warnings == []


@pytest.mark.parametrize("scheme", SCHEMES)
def test_a_disabled_combo_box_takes_no_focus_and_no_click(
    show_window: Callable[..., Any], scheme: str
) -> None:
    shown = show_window(COMBOS, scheme=scheme, height=600)
    names = []
    for _ in range(4):
        shown.tab()
        names.append(shown.focus_name())
    assert names[:3] == ["before", "combo", "after"]
    off = shown.find("off")
    shown.click(field_of(off))
    assert shown.focus_name() != "off"
    assert not shown.window.property("offPopupOpen")


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_combo_box_list_is_on_the_overlay_surface_with_a_shadow_and_menu_like_rows(
    show_window: Callable[..., Any], scheme: str
) -> None:
    shown = show_window(COMBOS, scheme=scheme, height=600)
    window = shown.window
    field = field_of(shown.find("combo"))
    shown.click(field)
    shown.wait_until(lambda: window.property("popupOpen"), "the popup did not open")
    shown.wait_until(lambda: window.property("popupOpened"), "the popup is not open")
    shown.settle()
    content = window.property("popupContent")
    x0, y0, x1, y1 = box_around(content)
    image = shown.grab()
    # The list's own surface is the overlay one, as the menu's.
    assert (
        image.pixelColor(x0 - 2, (y0 + y1) // 2).name()
        == window.property("overlay").name()
    )
    assert window.property("popupWidth") == field.property("width")
    rows = [i for i in walk(content) if i.property("text") in ("smu2 · channel a",)]
    assert rows
    row = parent_of(parent_of(rows[0], "a choice"), "a choice row")
    assert row.property("height") == TOKENS["menuItemHeight"]
    # A shadow: just below the list the window is darker than far from it.
    near = image.pixelColor((x0 + x1) // 2, y1 + 6)
    far = image.pixelColor((x0 + x1) // 2, y1 + 60)
    assert near.lightness() < far.lightness()


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_combo_box_is_a_field_with_a_chevron_at_the_right_edge(
    show_window: Callable[..., Any], scheme: str
) -> None:
    shown = show_window(COMBOS, scheme=scheme, height=600)
    combo = shown.find("combo")
    field = field_of(combo)
    assert field.property("height") == TOKENS["controlHeight"]
    assert field.property("width") == combo.property("width")  # full width
    assert field.property("background").property("radius") == TOKENS["radiusMedium"]
    chevron = field.property("indicator")
    assert chevron.property("name") == "chevron-down"
    assert (
        field.property("width") - chevron.property("x") - chevron.property("width")
        == TOKENS["space3"]
    )


# --- everything keeps its name, its size, its words inside ------------------------------------------

WHOLE = """
    Column {
        x: 20; y: 20; spacing: 12; width: 360
        AppNumberField { id: number; label: "Maximum voltage"; unit: "V"; text: "25" }
        AppInstrumentCard { id: card; name: "smu1"; description: "Simulated"; address: "SIM::1"
            status: "ok"; statusText: "Connected"; actionText: "Try again"; width: 320 }
        AppChannelCard { id: channel; title: "gate"; width: 360
            AppComboBox { id: combo; currentValue: "a"; model: [{ value: "a", text: "smu1" }] }
        }
        AppButton { id: warn; text: "Work without limits"; tone: "warning" }
    }
    property string numberName: number.field.Accessible.name
    property string cardName: card.Accessible.name
    property string channelName: channel.Accessible.name
    property string comboName: combo.field.Accessible.name
    property string warnName: warn.Accessible.name
"""


@pytest.mark.parametrize("scheme", SCHEMES)
def test_every_interactive_part_has_an_accessible_name(
    show_window: Callable[..., Any], scheme: str
) -> None:
    shown = show_window(WHOLE, scheme=scheme, height=700)
    for name in ("number", "card", "channel", "combo", "warn"):
        assert shown.window.property(f"{name}Name") != "", name
    assert shown.warnings == []


LONGS = {
    "AppStateDot": f'AppStateDot {{ width: 300; status: "bad"; text: "{LONG}" }}',
    "AppStateDotBusy": f'AppStateDot {{ width: 300; status: "busy"; text: "{LONG}" }}',
    "AppNumberField": f'AppNumberField {{ width: 220; label: "{LONG}"; unit: "mV"; errorText: "{LONG}" }}',
    "AppNumberFieldCompact": f'AppNumberField {{ width: 120; compact: true; placeholderText: "{LONG}"; unit: "mV" }}',
    "AppNumberFieldUnit": f'AppNumberField {{ width: {TOKENS["space7"] * 2}; label: "x"; unit: "{LONG}"; text: "12" }}',
    "AppReading": f'AppReading {{ width: 200; value: "{LONG}"; unit: "pA" }}',
    "AppInstrumentCard": f'AppInstrumentCard {{ width: {TOKENS["cardMinWidth"]}; name: "{LONG}"; tag: "Simulated"; description: "{LONG}"; address: "{LONG}"; status: "ok"; statusText: "{LONG}"; channels: ["a", "{LONG}"]; hasMenu: true }}',
    "AppInstrumentCardAction": f'AppInstrumentCard {{ width: {TOKENS["cardMinWidth"]}; name: "{LONG}"; tag: "Simulated"; description: "{LONG}"; address: "SIM::7"; status: "bad"; statusText: "{LONG}"; actionText: "{LONG}"; hasMenu: true }}',
    "AppChannelCard": f'AppChannelCard {{ width: 360; title: "{LONG}"; subtitle: "{LONG}"; tag: "No limits"; tagTone: "warning"; AppNumberField {{ label: "{LONG}"; unit: "V"; Layout.fillWidth: true }} AppComboBox {{ label: "{LONG}"; currentValue: 1; model: [{{ value: 1, text: "{LONG}" }}]; Layout.fillWidth: true }} AppButton {{ text: "{LONG}"; tone: "warning"; iconName: "triangle-alert" }} }}',
    "AppComboBox": f'AppComboBox {{ width: 220; label: "{LONG}"; currentValue: 1; model: [{{ value: 1, text: "{LONG}" }}] }}',
    "AppButton": f'Item {{ width: 300; height: 40; AppButton {{ anchors.fill: parent; text: "{LONG}"; tone: "warning"; iconName: "triangle-alert" }} }}',
    "AppButtonSmall": f'Item {{ width: 120; height: 28; AppButton {{ anchors.fill: parent; text: "{LONG}"; small: true }} }}',
}


@pytest.mark.parametrize("spacing", SPACINGS)
@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("name", sorted(LONGS))
def test_long_text_stays_inside_the_bench_components(
    show_window: Callable[..., Any],
    widen_font: Callable[[int], None],
    name: str,
    scheme: str,
    spacing: int,
) -> None:
    widen_font(spacing)
    source = LONGS[name].replace("{", '{ objectName: "subject"; x: 20; y: 20;', 1)
    shown = show_window(source, scheme=scheme, width=MIN_WIDTH, height=500)
    shown.wait_images()
    assert paints_outside(shown.find("subject")) == []
    assert shown.warnings == []


CONFIRM_LONG = f"""
    AppConfirmDialog {{
        objectName: "subject"; title: "{LONG}"; message: "{LONG}"; confirmText: "{LONG}"
        confirmWidthText: "{LONG}"; cancelText: "{LONG}"; alternateText: "{LONG}"
    }}
"""


@pytest.mark.parametrize("spacing", SPACINGS)
@pytest.mark.parametrize("scheme", SCHEMES)
def test_long_text_stays_inside_the_confirm_dialog_with_an_alternate_button(
    show_window: Callable[..., Any],
    widen_font: Callable[[int], None],
    scheme: str,
    spacing: int,
) -> None:
    widen_font(spacing)
    shown = show_window(CONFIRM_LONG, scheme=scheme, width=MIN_WIDTH, height=500)
    dialog = shown.find("subject")
    dialog.open()
    shown.wait_until(lambda: dialog.property("opened"), "the dialog did not open")
    shown.wait_images()
    assert paints_outside(dialog.property("contentItem")) == []
    assert dialog.property("width") <= MIN_WIDTH
    assert shown.warnings == []


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_states_never_draw_outside_a_card_in_a_narrow_column(
    show_window: Callable[..., Any], scheme: str
) -> None:
    shown = show_window(DOTS, scheme=scheme)
    for name in ("idle", "busy", "ok", "warn", "bad"):
        dot = shown.find(name)
        assert paints_outside(dot) == [], name
