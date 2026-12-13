"""The bench screen M6.4 (step 7d): channels with their kinds, list roles, kept channels with Zero,
no kind named in QML, and the add sheet's focus while rows arrive late. Keys and mouse, on the fake bench."""

from __future__ import annotations

import re
from dataclasses import replace
from pathlib import Path

from nanoapp_core.live.views import SearchView
from nanoapp_core.search import Found
from PySide6.QtCore import Qt

from tools.fakes import bench as fake
from tests.harness.bench import Make, open_add, ready, texts
from tests.harness.screen import accessible

pytest_plugins = ("tests.bridges_support", "tests.harness.bench")

QML = Path(__file__).resolve().parents[2] / "src" / "nanoapp" / "qml"


def open_box(screen) -> None:
    """Focus the box that adds a channel to the list and open its list with Enter."""
    screen.focus_on(screen.list_block().part("addBox.field"))
    screen.key(Qt.Key.Key_Return)
    screen.wait(lambda: screen.list_block().property("choosing"), "the open list")


# the guide walk finds a role's card by the role's name, which the instrument's row shows too
# one instrument, once, with its channels under it


def test_an_instrument_shows_once_with_its_channels_their_kinds_and_roles(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, fake.lists_view())
    assert len(screen.instrument_cards()) == 1
    assert texts(screen.row_parts("nameLabel")) == [
        "ref",
        "aux1",
        "aux2",
        "aux3",
        "aux4",
        "in1",
        "in2",
        "in3",
        "in4",
    ]
    kinds = texts(screen.row_parts("kindsLabel"))
    assert kinds[0] == "Lock-in · Frequency source"
    assert kinds[1] == "DC source" and kinds[5] == "Voltmeter"
    # a free channel shows no tag
    assert texts(screen.row_parts("roleLabel")) == ["Lock-in", "Sources 1", "Sources 2"]
    # the row that holds the Zero button keeps its columns where the others have them
    first, *others = screen.row_parts("roleLabel")
    assert all(abs(other.rect_in(first).x()) < 0.5 for other in others)
    kinds_at = [h.rect_in(first).x() for h in screen.row_parts("kindsLabel")]
    assert max(kinds_at) - min(kinds_at) < 0.5
    assert "X 1.20 mV" in texts(screen.row_readings(False))[0]
    assert texts(screen.row_readings(True)) == [
        "kept on at 0.500 V"
    ]  # aux1 is kept on: it says so where a reading would be
    assert "Level 0.000 V" in texts(screen.row_readings(False))[1]


# list roles


def test_a_list_role_says_its_range_its_kind_and_its_channels_in_order(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, fake.lists_view())
    card = screen.list_block()
    assert card.property("title") == "Sources"
    assert card.property("subtitle") == "DC source · 1 to 6"
    assert texts(screen.block_parts("usedBy")) == ["Used by Lock-in sweep"]
    assert texts(screen.each("memberPlace")) == ["1", "2"]
    assert texts(screen.each("memberChannel")) == ["lockin1 · aux1", "lockin1 · aux2"]
    # the members are rows of the one card, not cards of their own
    assert [h.property("title") for h in screen.shown_in("roles.roleCards")] == [
        "Lock-in"
    ]
    assert texts(screen.each("memberLimits")) == ["5 V · 0.1 V · 0.05 s"] * 2
    # the limit fields open on Limits, the same fields a one-channel card has
    assert screen.limits("sources[0]") == []
    screen.shown.click(screen.each("editLimits")[0])
    screen.wait(lambda: len(screen.limits("sources[0]")) == 3, "the limit fields")


def test_adding_a_channel_by_keys_asks_the_bench_for_that_channel(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, fake.lists_view())
    open_box(screen)
    screen.key(Qt.Key.Key_Down)
    screen.key(Qt.Key.Key_Return)
    screen.wait(
        lambda: ("add_channel", "sources", "lockin1:aux3") in screen.live.calls,
        "the add call",
    )


def test_adding_a_channel_by_mouse_asks_the_bench_for_that_channel(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, fake.lists_view())
    screen.shown.click(screen.list_block().part("addBox.field"))
    screen.wait(lambda: screen.list_block().property("choosing"), "the open list")
    screen.key(Qt.Key.Key_Down)
    screen.key(Qt.Key.Key_Down)
    screen.key(Qt.Key.Key_Return)
    screen.wait(
        lambda: ("add_channel", "sources", "lockin1:aux4") in screen.live.calls,
        "the add call",
    )


def test_the_x_takes_a_channel_out_of_its_list(bench_screen: Make) -> None:
    screen = ready(bench_screen, fake.lists_view())
    buttons = screen.each("removeChannel")
    assert len(buttons) == 2
    screen.shown.click(buttons[1])
    screen.wait(
        lambda: ("remove_channel", "sources", 1) in screen.live.calls, "the remove call"
    )


def test_alt_down_and_alt_up_move_a_channel_and_the_ends_stay(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, fake.lists_view())
    screen.focus_on(screen.each("removeChannel")[0].item())
    screen.key(Qt.Key.Key_Up, Qt.KeyboardModifier.AltModifier)
    assert not [c for c in screen.live.calls if c[0] == "move_channel"]
    screen.key(Qt.Key.Key_Down, Qt.KeyboardModifier.AltModifier)
    screen.wait(
        lambda: ("move_channel", "sources", 0, 1) in screen.live.calls, "the move call"
    )
    screen.focus_on(screen.each("removeChannel")[1].item())
    screen.key(Qt.Key.Key_Up, Qt.KeyboardModifier.AltModifier)
    screen.wait(
        lambda: ("move_channel", "sources", 1, 0) in screen.live.calls,
        "the move up call",
    )


# what the bench refuses, in words


# a kept channel and Zero


def test_a_kept_channel_says_so_and_zero_walks_it_back(bench_screen: Make) -> None:
    screen = ready(bench_screen, fake.lists_view())
    assert texts(screen.row_readings(True)) == ["kept on at 0.500 V"]
    assert len(screen.row_parts("zeroKept")) == 1
    screen.shown.click(screen.row_parts("zeroKept")[0])
    screen.wait(lambda: ("stop", "sources[0]") in screen.live.calls, "the stop call")


# no kind named in QML


def test_no_qml_file_names_a_kind() -> None:
    named = re.compile(r"""["'](SourceMeter|Raw|DCSource|LockIn|Voltmeter)["']""")
    found = [
        f"{path.name}:{number}"
        for path in sorted(QML.rglob("*.qml"))
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        if named.search(line)
    ]
    assert found == []


# the add sheet keeps its focus while rows arrive


def _found(address: str) -> Found:
    return Found(
        "sim", "sim-source-meter", "Simulated source meter", address, None, True
    )


def test_the_first_row_takes_the_focus_once_and_later_rows_do_not(
    bench_screen: Make,
) -> None:
    searching = replace(fake.add_view(), search=SearchView(True, (), ()))
    screen = ready(bench_screen, searching)
    open_add(screen)
    assert screen.focus_name() == "addressInput"
    screen.show(
        replace(searching, search=SearchView(True, (_found("SIM::5"),), ())),
        lambda: len(screen.shown_in("popups.addSheet.found")) == 1,
    )
    screen.wait(
        lambda: screen.focus_name() == "foundRow", "the first row has the focus"
    )
    screen.show(
        replace(
            searching, search=SearchView(True, (_found("SIM::1"), _found("SIM::5")), ())
        ),
        lambda: len(screen.shown_in("popups.addSheet.found")) == 2,
    )
    # SIM::1 sorts before the focused SIM::5: the focus stays with SIM::5
    assert screen.focus_name() == "foundRow"
    assert accessible(screen.shown.focus_item(), "Name") == "SIM::5"


def test_typing_an_address_keeps_the_focus_when_rows_arrive(bench_screen: Make) -> None:
    searching = replace(fake.add_view(), search=SearchView(True, (), ()))
    screen = ready(bench_screen, searching)
    open_add(screen)
    screen.type_into(screen.visible("popups.addSheet.addressField.field"), "GPIB0::8")
    screen.show(
        replace(searching, search=SearchView(True, (_found("SIM::5"),), ())),
        lambda: len(screen.shown_in("popups.addSheet.found")) == 1,
    )
    assert screen.focus_name() == "addressInput"


# --- step 7e: the bench redesigned: one instrument card with its channels, one card per list ------------------


def test_the_instrument_with_kinds_is_one_full_width_card_holding_its_rows(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, fake.lists_view())
    (card,) = screen.instrument_cards()
    assert card.property("fullWidth") is True
    rows = screen.rows()
    assert len(rows) == 9
    inside = card.rect_in(card)
    assert all(row.rect_in(card).y() > 0 for row in rows)
    assert all(row.rect_in(card).bottom() <= inside.bottom() for row in rows)
    # the five columns line up across rows: the same x for each column's first cell
    for name in ("nameLabel", "kindsLabel"):
        xs = {round(h.rect_in(card).x()) for h in screen.row_parts(name)}
        assert len(xs) == 1, name


def test_a_kept_member_says_so_in_its_row_and_its_zero_walks_it_back(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, fake.lists_view())
    assert texts(screen.member_readings(True)) == ["kept on at 0.500 V"]
    assert len(screen.each("zeroButton")) == 1
    screen.shown.click(screen.each("zeroButton")[0])
    screen.wait(lambda: ("stop", "sources[0]") in screen.live.calls, "the stop call")


def test_the_arrow_buttons_move_a_member(bench_screen: Make) -> None:
    screen = ready(bench_screen, fake.lists_view())
    screen.shown.click(screen.each("moveDown")[0])
    screen.wait(
        lambda: ("move_channel", "sources", 0, 1) in screen.live.calls, "the move call"
    )


def test_a_channels_kinds_are_whole_when_the_card_has_room(bench_screen: Make) -> None:
    # "Source meter · Raw" measures 110.2 px: a column of the measured width, laid out in whole pixels, cut it to
    # "Source meter · Ra…"
    meter = fake.lockin(
        name="smu1",
        channels=("a", "b", "c"),
        channel_kinds=tuple((name, ("SourceMeter", "Raw")) for name in "abc"),
        kind_labels=(
            ("SourceMeter", {"en": "Source meter", "it": "Source meter"}),
            ("Raw", {"en": "Raw", "it": "Grezzo"}),
        ),
    )
    view = fake.lists_view()
    screen = ready(bench_screen, replace(view, instruments=(*view.instruments, meter)))
    kinds = screen.row_parts("kindsLabel")
    assert "Source meter · Raw" in [h.property("text") for h in kinds]
    assert [h.property("text") for h in kinds if h.property("truncated")] == []
