"""The helpers that find items (`tests/item_walk.py`): a handle survives a rebuild of the screen,
a wrapper kept from before is refused, and a walk fails on what it cannot trust."""

from __future__ import annotations

from dataclasses import replace

import pytest
import shiboken6
from PySide6.QtCore import QObject
from PySide6.QtQuick import QQuickItem

from nanoapp import _bench_fake as bench_fake
from tests.bench_screen_support import Make, ready
from tests.item_walk import Handle, Missing, address_of, checked, walk, within

pytest_plugins = ("tests.bridges_support", "tests.bench_screen_support")

Failed = pytest.fail.Exception


def test_checked_refuses_an_item_whose_object_is_gone() -> None:
    item = QQuickItem()
    assert checked(item) is item
    shiboken6.delete(item)
    with pytest.raises(Failed, match="stale item wrapper.*somewhere"):
        checked(item, "somewhere")


def test_checked_refuses_what_is_not_an_item() -> None:
    with pytest.raises(Failed, match="QObject where a QQuickItem should be"):
        checked(QObject())


def test_walk_fails_on_a_child_that_is_gone_instead_of_skipping_it() -> None:
    root, child = QQuickItem(), QQuickItem()
    child.setParentItem(root)
    assert [i for i in walk(root)] == [root, child]
    shiboken6.delete(child)
    # the parent no longer lists a deleted child, so the walk sees only the root: nothing stale
    assert list(walk(root)) == [root]
    shiboken6.delete(root)
    with pytest.raises(Failed, match="stale item wrapper"):
        list(walk(root, "the root"))


def test_within_follows_the_parents_and_takes_none() -> None:
    root, mid, leaf, other = QQuickItem(), QQuickItem(), QQuickItem(), QQuickItem()
    mid.setParentItem(root)
    leaf.setParentItem(mid)
    assert within(leaf, root) and within(leaf, leaf) and within(root, root)
    assert not within(root, leaf) and not within(leaf, other)
    assert not within(None, root)


def test_a_handle_to_nothing_fails_with_what_it_looked_for(bench_screen: Make) -> None:
    screen = ready(bench_screen)
    nothing = Handle.named(screen.root, "noSuchItem")
    assert not nothing.exists()
    with pytest.raises(Failed, match="no visible item called 'noSuchItem'"):
        nothing.item()
    # a handle never shows an item in its repr: pytest prints locals of a failing test
    assert repr(nothing) == "<Handle 'noSuchItem'>"
    with pytest.raises(Missing):
        nothing._find()


def test_a_handle_survives_the_screen_rebuilding_its_cards(bench_screen: Make) -> None:
    screen = ready(bench_screen)
    base = screen.live.current
    gate, drain = base.roles
    card = screen.card("gate")  # a handle
    kept = card.item()  # held-item-ok: a raw wrapper, the thing no test may do
    before = address_of(kept)
    assert card.property("title") == "gate"
    # the role goes away: its card is destroyed ...
    screen.show(
        replace(base, roles=(drain,)),
        lambda: not card.exists(),
        "the gate card gone",
    )
    assert not card.exists()
    # ... and comes back, in front of the other: a new card
    screen.show(
        replace(base, roles=(gate, drain, bench_fake.role("source", None))),
        lambda: card.exists(),
        "the gate card back",
    )
    assert card.property("title") == "gate"
    assert card.named_below("limitField").exists()
    assert card.address() == address_of(card.item())
    # the wrapper kept from before is refused, not used
    assert address_of(card.item()) != before
    with pytest.raises(Failed, match="stale item wrapper"):
        checked(kept, "the old gate card")
