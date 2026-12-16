"""Find QML items in tests without ever trusting a Python wrapper twice.

The screen destroys and recreates its delegates while a test runs, and PySide is not told when the
engine deletes an item it made: the old wrapper stays in shiboken's table, and a later object at the
same address comes back typed as that stale wrapper (a `QMetaObject`, a dead item). Calling anything
on such a wrapper, or letting `repr` or the collector touch it, is undefined behaviour. So:

- a wrapper never lives across an event-loop turn; a test keeps a `Handle`, which finds its item
  again, by object name, on every use;
- every wrapper that is used is first checked (`checked`): a dead or wrong-typed one fails the
  test with a message, it is never skipped.
"""

from __future__ import annotations

import gc
from collections.abc import Callable, Iterator
from typing import Any

import pytest
import shiboken6
from PySide6.QtCore import (
    Q_ARG,
    Q_RETURN_ARG,
    QMetaObject,
    QObject,
    QRectF,
    Qt,
)
from PySide6.QtQml import QQmlProperty
from PySide6.QtQuick import QQuickItem

_WALK_TRIES = 3  # walks; between two, the garbage is collected


def checked(item: Any, where: str = "") -> Any:
    """`item` when it is a live QQuickItem; otherwise fail the test, saying where it came from."""
    seen = f" ({where})" if where else ""
    if not shiboken6.isValid(item):
        pytest.fail(f"a stale item wrapper{seen}: its C++ object is gone")
    if not isinstance(item, QQuickItem):
        pytest.fail(
            f"a {type(item).__name__}{seen} where a QQuickItem should be: "
            "a stale wrapper at a reused address"
        )
    return item


def checked_object(obj: Any, where: str = "") -> Any:
    """`obj` when it is a live QObject (a dialog, a popup, an item); otherwise fail the test."""
    seen = f" ({where})" if where else ""
    if not shiboken6.isValid(obj):
        pytest.fail(f"a stale object wrapper{seen}: its C++ object is gone")
    if not isinstance(obj, QObject):
        pytest.fail(
            f"a {type(obj).__name__}{seen} where a QObject should be: "
            "a stale wrapper at a reused address"
        )
    return obj


def parent_of(item: Any, where: str = "") -> Any | None:
    """The parent item of `item` (None at the top), checked: walking up is as unsafe as down."""
    parent = checked(item, where).parentItem()
    return None if parent is None else checked(parent, where)


def ancestors(item: Any, where: str = "") -> Iterator[Any]:
    """`item`, then its parent, and so on up, each checked."""
    current = checked(item, where)
    while current is not None:
        yield current
        current = parent_of(current, where)


def within(item: Any, ancestor: Any) -> bool:
    """Whether `item` is `ancestor` or sits below it (`item` may be None: then False)."""
    if item is None:
        return False
    target = address_of(ancestor)
    return any(address_of(found) == target for found in ancestors(item, "walking up"))


def address_of(item: Any) -> int:
    """The C++ address of a live object (a plain number, safe to keep)."""
    checked_object(item)
    return shiboken6.getCppPointer(item)[0]


class _Stale(Exception):
    """A wrapper that is not a live item turned up during a walk; `item` is that wrapper."""

    def __init__(self, item: Any) -> None:
        super().__init__()
        self.item = item


def _live(item: Any) -> bool:
    return shiboken6.isValid(item) and isinstance(item, QQuickItem)


def _walk_once(
    root: Any, where: str, final: bool, prune: Callable[[Any], bool] | None
) -> list[Any]:
    found = []
    stack = [root]
    while stack:
        item = stack.pop()
        if not _live(item):
            if not final:
                raise _Stale(item)
            checked(item, where)  # fails the test, saying what it found
        if prune is not None and prune(item):
            continue  # neither it nor anything below it
        stack.extend(item.childItems())
        found.append(item)
    return found


def walk(
    root: Any, where: str = "", prune: Callable[[Any], bool] | None = None
) -> Iterator[Any]:
    """`root` and every item below it, each checked; depth first, last child first. An item
    for which `prune(item)` is true is left out with everything below it.

    A stale wrapper (a `QMetaObject` of a window that is gone, say) stays in shiboken's table, at
    its address, while anything still refers to it, and a new item at that address comes back as
    it. When one turns up it is cut from that address (`shiboken6.invalidate`: nothing of it is
    called), the garbage is collected on the main thread, as the app does, and the walk starts
    again, so the address gets a fresh wrapper; only a wrapper still stale then fails the test.
    Nothing may run the event loop while the items are used.
    """
    for attempt in range(_WALK_TRIES):
        try:
            final = attempt == _WALK_TRIES - 1
            return iter(_walk_once(root, where, final, prune))
        except _Stale as stale:
            try:
                shiboken6.invalidate(stale.item)
            except RuntimeError, TypeError:
                pass  # not a wrapper shiboken can cut: the collection may still free it
            del stale
            gc.collect()
    raise AssertionError("unreachable")


def elided_texts(root: Any) -> list[str]:
    """The text of every visible item below `root` that is cut short (`truncated`), sorted."""
    return sorted(
        item.property("text")
        for item in walk(root)
        if item.isVisible() and item.property("truncated") is True
    )


def position(item: Any) -> tuple[float, float]:
    """Where `item` is on the scene: row (rounded) then column, to sort top to bottom."""
    point = item.mapToScene(item.boundingRect().topLeft())
    return (round(point.y()), point.x())


def in_rows(handles: list[Any]) -> list[Any]:
    """`handles` (each with an `item()`) top to bottom, then left to right. Items of one row of a
    grid or a flow sit a few pixels apart (a segmented control is shorter than a text field, a bold
    line is not as tall as a regular one): within 12 pixels of the row's first they are one row."""
    rows: list[list[Any]] = []
    for h in sorted(handles, key=lambda h: position(h.item())):
        if rows and position(h.item())[0] - position(rows[-1][0].item())[0] <= 12:
            rows[-1].append(h)
        else:
            rows.append([h])
    return [h for row in rows for h in sorted(row, key=lambda h: position(h.item())[1])]


def items_named(
    root: Any,
    name: str,
    match: tuple[str, Any] | None = None,
    visible: bool = True,
    where: Callable[[Any], bool] | None = None,
) -> list[Any]:
    """The items called `name` below `root`, top to bottom then left to right (fresh wrappers)."""
    found = []
    for item in walk(root, f"looking for {name!r}"):
        if item.objectName() != name or (visible and not item.isVisible()):
            continue
        if match is not None and item.property(match[0]) != match[1]:
            continue
        if where is not None and not where(item):
            continue
        found.append(item)
    return sorted(found, key=position)


class Missing(Exception):
    """A handle found nothing (yet), or too much: not an error of the wrappers."""


class Handle:
    """A way to find one item again; every use looks it up afresh, so it may be kept across waits.

    Anything not defined here goes to the item itself (`handle.property("text")`,
    `handle.width()`, `handle.isVisible()`), through a wrapper found just then and dropped at once.
    `item()` returns such a wrapper: use it on the same line, never keep it.
    """

    def __init__(
        self,
        label: str,
        find: Callable[[], Any],
        check: Callable[[Any, str], Any] = checked,
    ) -> None:
        self._label = label
        self._find = find
        self._check = check
        self._anchor: Any = None  # see `below`

    @classmethod
    def named(
        cls,
        root_of: Callable[[], Any],
        name: str,
        index: int = 0,
        match: tuple[str, Any] | None = None,
        unique: bool = False,
        where: Callable[[Any], bool] | None = None,
    ) -> Handle:
        """The `index`-th visible item called `name` (with `match=(property, value)`), found from
        `root_of()` each time; `unique` also fails when there is more than one."""
        what = f"{name!r}" + (f" with {match[0]}={match[1]!r}" if match else "")
        if index:
            what += f" no. {index}"

        def find() -> Any:
            found = items_named(root_of(), name, match, where=where)
            if unique and len(found) != 1:
                raise Missing(f"{len(found)} visible items called {what}, wanted one")
            if index >= len(found):
                raise Missing(f"no visible item called {what} ({len(found)} found)")
            return found[index]

        return cls(what, find)

    @classmethod
    def below(
        cls,
        parent: Handle,
        label: str,
        pick: Callable[[Any], Any | None],
        check: Callable[[Any, str], Any] = checked,
    ) -> Handle:
        """The thing `pick(item)` returns for the item `parent` finds now (None: not there)."""

        def find() -> Any:
            # The parent's wrapper must outlive the child's: PySide drops a child it found with
            # `findChild` when the parent's wrapper dies. It is kept until the next lookup.
            anchor = parent.item()
            found = pick(anchor)
            if found is None:
                raise Missing(f"no {label} inside {parent}")
            handle._anchor = anchor
            return found

        handle = cls(f"{label} in {parent}", find, check)
        return handle

    def descendant(self, label: str, wanted: Callable[[Any], bool]) -> Handle:
        """The first item (top to bottom, left to right) below this one, this one included, for which `wanted(item)`
        is true; found again on every use."""

        def pick(root: Any) -> Any | None:
            found = [c for c in walk(root, f"looking for {label}") if wanted(c)]
            return min(found, key=position) if found else None

        return Handle.below(self, label, pick)

    def named_below(self, name: str, visible: bool = True, **match: Any) -> Handle:
        """The first item called `name` below this one (visible ones unless `visible` is False),
        with the given property values."""
        return self.descendant(
            repr(name),
            lambda i: (
                i.objectName() == name
                and (i.isVisible() or not visible)
                and all(i.property(k) == v for k, v in match.items())
            ),
        )

    def with_text(self, text: str, **match: Any) -> Handle:
        """The first visible item below this one whose `text` is `text` (and other properties)."""
        return self.descendant(
            f"text {text!r}",
            lambda i: (
                i.isVisible()
                and i.property("text") == text
                and all(i.property(k) == v for k, v in match.items())
            ),
        )

    def rect_in(self, other: Handle) -> QRectF:
        """This item's rectangle in the coordinates of `other` (plain data)."""
        mine = self.item()
        return mine.mapRectToItem(
            other.item(), QRectF(0, 0, mine.width(), mine.height())
        )

    def contains(self, other: Any) -> bool:
        """This item is `other` or one of its ancestors (`other` is a handle or an item)."""
        mine = self.address()
        target = other.item() if isinstance(other, Handle) else other
        return any(address_of(i) == mine for i in ancestors(target, "walking up"))

    def object_below(self, name: str) -> Handle:
        """The QObject called `name` that is a child of this item (a tooltip, a timer, a popup)."""

        def pick(root: Any) -> Any | None:
            return root.findChild(QObject, name)

        return Handle.below(self, f"object {name!r}", pick, checked_object)

    def part(self, path: str) -> Handle:
        """The item a dotted `path` of declared properties reaches from this one (`"setField"`,
        `"fields.limit"`): what a delegate or component says it holds (`readonly property
        alias`). Found again on every use; an undeclared name is a failure, not a search."""

        def pick(root: Any) -> Any | None:
            current = root
            for name in path.split("."):
                current = QQmlProperty(current, name).read()
                if not isinstance(current, QObject):
                    return None
            return current

        return Handle.below(self, f"part {path!r}", pick, checked_object)

    def at(self, index: int) -> Handle:
        """The `index`-th delegate of this view (a Repeater, ListView or GridView, declared by
        its screen as a `readonly property Item`), through the view's own `itemAt` or
        `itemAtIndex`; found again on every use."""
        return Handle.below(
            self,
            f"delegate no. {index}",
            lambda view: _delegate(view, index),
        )

    def where(self, **match: Any) -> Handle:
        """The first delegate of this view (see `at`) whose properties equal `match`, in model
        order; found again on every use, so the card that matches now is the one used."""

        def pick(view: Any) -> Any | None:
            for index in range(int(view.property("count"))):
                found = _delegate(view, index)
                if found is not None and all(
                    found.property(k) == v for k, v in match.items()
                ):
                    return found
            return None

        what = ", ".join(f"{k}={v!r}" for k, v in match.items())
        return Handle.below(self, f"delegate with {what}", pick)

    def all(self) -> list[Handle]:
        """A handle for every delegate of this view now (see `at`)."""
        return [self.at(i) for i in range(self.count())]

    def count(self) -> int:
        """How many delegates this view has now (its model's rows, not only the visible)."""
        return int(self.property("count"))

    def shown(self) -> bool:
        """Whether the item is there and visible now (a missing one is not shown)."""
        return self.exists() and bool(self.property("visible"))

    @classmethod
    def object(cls, window: Any, name: str) -> Handle:
        """The QObject called `name` in `window` (a dialog, a sheet, an item), found each time."""
        return cls(
            f"object {name!r}", lambda: object_named(window, name), checked_object
        )

    def item(self) -> Any:
        """A fresh wrapper of the item; a missing one fails the test, saying what was looked for."""
        try:
            return self._check(self._find(), self._label)
        except Missing as why:
            pytest.fail(str(why))

    def exists(self) -> bool:
        """Whether the item is there now; a stale wrapper still fails the test."""
        try:
            self._check(self._find(), self._label)
        except Missing:
            return False
        return True

    def invoke(self, member: str) -> None:
        """Call a method (or a QML function) of the item that takes no argument."""
        QMetaObject.invokeMethod(self.item(), member)

    def address(self) -> int:
        """The C++ address of the item now: plain data to say "the same item" across turns."""
        return address_of(self.item())

    def __eq__(self, other: object) -> bool:
        """A handle equals a handle that finds the same item now, or that item itself."""
        if isinstance(other, Handle):
            return self.address() == other.address()
        if other is None:
            return False
        return self.address() == address_of(other)

    __hash__ = None  # type: ignore[assignment]

    def __getattr__(self, name: str) -> Any:
        if name.startswith("_"):
            raise AttributeError(name)
        return getattr(self.item(), name)

    def __repr__(
        self,
    ) -> str:  # never touches an item: pytest calls this on failing locals
        return f"<Handle {self._label}>"


def _delegate(view: Any, index: int) -> Any | None:
    """Delegate `index` of a Repeater (`itemAt`) or a ListView or GridView (`itemAtIndex`),
    called through the meta object: the view's wrapper is a bare `QQuickItem`."""
    member = (
        "itemAtIndex"
        if view.metaObject().indexOfMethod("itemAtIndex(int)") >= 0
        else "itemAt"
    )
    return QMetaObject.invokeMethod(
        view,
        member,
        Qt.ConnectionType.DirectConnection,
        Q_RETURN_ARG(QQuickItem),
        Q_ARG(int, index),
    )


def object_named(window: Any, name: str) -> Any:
    """The QObject called `name` (a dialog, a sheet, an item) or `Missing`; not yet checked."""
    found = window.findChild(QObject, name)
    if found is None:
        for item in walk(window.contentItem(), f"looking for {name!r}"):
            if item.objectName() == name:
                return item
        raise Missing(f"no object named {name!r}")
    return found
