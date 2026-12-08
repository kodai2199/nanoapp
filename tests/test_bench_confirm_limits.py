"""The Confirm limits button: shown while a typed limit is not yet handed to the bench, on a role's card and on
a list's channel row; a click sends the typed limits, once. Leaving the field still confirms it."""

from __future__ import annotations

from dataclasses import replace

from PySide6.QtCore import Qt

from nanoapp import _bench_fake as fake
from tests.bench_screen_support import Make, ready
from tests.bridges_support import until
from tests.item_walk import Handle, walk

pytest_plugins = ("tests.bridges_support", "tests.bench_screen_support")


def _shown(inside: Handle) -> int:
    """How many Confirm limits buttons show inside `inside`."""
    return sum(
        1
        for item in walk(inside.item(), "Confirm limits")
        if item.objectName() == "confirmLimits" and item.isVisible()
    )


def _bench_takes(screen, role: str, limit: str, value: float) -> None:
    """The core took the limit: its next view holds the value (the fake core does not do it by itself)."""
    view = screen.live.current
    roles = tuple(
        replace(
            r,
            limits=tuple(
                replace(item, value=value) if item.name == limit else item
                for item in r.limits
            ),
        )
        if r.name == role
        else r
        for r in view.roles
    )
    screen.show(replace(view, roles=roles))


def test_a_typed_limit_shows_the_button_and_a_click_sends_it_once(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen)
    card = screen.card("gate")
    assert _shown(card) == 0
    field = screen.limits("gate")[0]
    screen.type_into(field, "30")
    assert _shown(card) == 1
    button = card.named_below("confirmLimits")
    assert button.property("text") == "Confirm limits"
    assert _shown(screen.card("drain")) == 0
    sent = len(screen.live.called("set_limit"))
    screen.shown.click(button)
    until(lambda: len(screen.live.called("set_limit")) > sent, what="the limit sent")
    assert screen.live.called("set_limit")[sent:] == [("gate", "max_voltage", "30")]
    _bench_takes(screen, "gate", "max_voltage", 30.0)
    until(lambda: _shown(card) == 0, what="the button gone")
    # the field kept the focus; leaving it now sends nothing more
    screen.focus_on(screen.find("instrumentGrid"))
    assert len(screen.live.called("set_limit")) == sent + 1


def test_leaving_the_field_still_confirms_and_hides_the_button(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen)
    card = screen.card("gate")
    screen.type_into(screen.limits("gate")[1], "2")
    assert _shown(card) == 1
    screen.key(Qt.Key.Key_Tab)
    until(
        lambda: screen.live.called("set_limit")[-1:] == [("gate", "max_step", "2")],
        what="the limit sent",
    )
    _bench_takes(screen, "gate", "max_step", 2.0)
    until(lambda: _shown(card) == 0, what="the button gone")


def test_a_list_channel_row_has_the_button_too(bench_screen: Make) -> None:
    screen = ready(bench_screen, fake.lists_view())
    screen.shown.click(screen.items("editLimits")[0])
    screen.wait(lambda: len(screen.limits("sources[0]")) == 3, "the limit fields")
    screen.type_into(screen.limits("sources[0]")[0], "4")
    (row,) = [r for r in screen.items("memberRow") if _shown(r)]
    screen.shown.click(row.named_below("confirmLimits"))
    until(
        lambda: (
            screen.live.called("set_limit")[-1:] == [("sources[0]", "max_level", "4")]
        ),
        what="the limit sent",
    )
    _bench_takes(screen, "sources[0]", "max_level", 4.0)
    until(lambda: _shown(row) == 0, what="the button gone")
