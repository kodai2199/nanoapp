"""The one screen harness: load a screen (the per-screen modules do), find items by handle, press keys,
wait for a condition. Every mechanic a screen test needs lives here once; `bench.py`, `runs.py`,
`experiments.py`, `page.py` and `compare.py` add only what is true of their own screen.

No helper keeps a wrapper of a QML item across an event-loop turn (see `tests/harness/items.py`):
what `Screen` returns for an item is a `Handle`, which finds its item again on every use, so a test
may keep it across waits. What returns a value is plain data.
"""

from __future__ import annotations

import sys
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject, Qt
from PySide6.QtQml import QQmlProperty
from PySide6.QtQuick import QQuickItem

from tests.conftest import ShownWindow
from tests.harness.items import (
    Handle,
    Missing,
    address_of,
    checked,
    checked_object,
    items_named,
    object_named,
    walk,
)

# The (screen class, path) of every `Screen.handle` that had to fall back to an objectName because
# the screen's QML declares no property for it. Milestone 8.0.1 part 3b declares them all; its guard
# test then checks that this set stays empty, and the fallback goes away.
FALLBACKS: set[tuple[str, str]] = set()

# An elided text may report one or two pixels over its item, and a font measures a little wider
# (hinting and rounding differ between FreeType, DirectWrite and CoreText) and a tip text
# fits by a pixel or two on Linux into eliding: every text-fit assertion allows this much.
TEXT_SLACK = 2


def ctrl_cap(rest: str) -> str:
    """The chord on the app's Ctrl key as the screen writes it: the Command key on macOS (K3),
    so `KeyLabels` writes `⌘ F` there and `Ctrl F` elsewhere. Read at call time, so a test may
    pretend another system (`KeyLabels.system` is `Qt.platform.os`, `osx` exactly where
    `sys.platform` is `darwin`)."""
    return f"{'⌘' if sys.platform == 'darwin' else 'Ctrl'} {rest}"


def fits(item: Any) -> bool:
    """The whole text of `item` fits its width, within `TEXT_SLACK` (an elided text counts
    as fitted closely)."""
    wide = item.property("implicitWidth")
    assert wide is not None, "the item has no implicitWidth"
    return wide <= item.width() + TEXT_SLACK


def overflows(item: Any) -> bool:
    """The text is not elided and is wider than the item, beyond `TEXT_SLACK`."""
    wide = item.property("contentWidth")
    return (
        wide is not None
        and item.property("truncated") is not True
        and wide > item.width() + TEXT_SLACK
    )


def accessible(item: Any, what: str) -> str:
    """What the accessibility tree says of `item` (a handle or an item): "Name" or "Description"."""
    from PySide6.QtGui import QAccessible

    target = item.item() if isinstance(item, Handle) else item
    QAccessible.setActive(True)
    return QAccessible.queryAccessibleInterface(target).text(
        getattr(QAccessible.Text, what)
    )


def _named_below(root: Any, name: str) -> Any | None:
    """The object called `name` below `root` (visible or not), or None."""
    found = root.findChild(QObject, name)
    if found is None and isinstance(root, QQuickItem):
        for item in walk(root, f"looking for {name!r}"):
            if item.objectName() == name:
                return item
    return found


class Screen:
    """The app (or a bare window) with a screen on it, found through handles.

    `root_name` is the objectName of the screen's own QML root; `handle` resolves paths from it
    (empty: from the window's content item)."""

    root_name = ""

    def __init__(self, shown: ShownWindow) -> None:
        self.shown = shown

    # --- finding -------------------------------------------------------------------------------

    def root(self) -> Any:
        return self.shown.window.contentItem()

    def find(self, name: str) -> Handle:
        """The object called `name` (visible or not; a dialog, a sheet, an item): a handle."""
        return Handle.object(self.shown.window, name)

    def one(self, name: str) -> Handle:
        """The one visible item called `name`; any other count fails."""
        found = len(items_named(self.root(), name))
        assert found == 1, f"{found} items called {name!r}"
        return Handle.named(self.root, name, unique=True)

    def items(self, name: str, match: tuple[str, Any] | None = None) -> list[Handle]:
        """Handles of the visible items called `name` (with `match=(property, value)`), top to
        bottom then left to right.

        The list is made now; handle `i` is always "the `i`-th item" when it is used.
        """
        found = len(items_named(self.root(), name, match))
        return [Handle.named(self.root, name, i, match) for i in range(found)]

    def prop(self, name: str, prop: str) -> Any:
        return self.one(name).property(prop)

    def handle(self, path: str) -> Handle:
        """The item at `path`, a dotted path of properties each declared by its QML parent
        (`"addButton"`, `"form.nameField"`: a `readonly property alias` per handle), starting at
        the screen's root item. Found again on every use, like any handle.

        TRANSITIONAL, until part 3b of wave L declares those properties: a segment the parent
        declares no property for is looked up by objectName instead, and each such use is
        recorded in the module-level `FALLBACKS`. The guard test of 3b checks that `FALLBACKS`
        is empty, so no fallback outlives it.
        """
        parts = path.split(".") if path else []
        label = f"{path!r} on {type(self).__name__}"

        def find() -> Any:
            if parts and parts[0] == "shell":
                # the app's chrome (status line, side bar, finder ...): not a screen's part
                current = self.shown.window
            elif self.root_name:
                current = object_named(self.shown.window, self.root_name)
            else:
                current = self.root()
            chain = [checked_object(current, label)]
            for part in parts:
                step = QQmlProperty(chain[-1], part).read()
                if step is None:
                    step = _named_below(chain[-1], part)
                    if step is None:
                        raise Missing(f"no property or object {part!r} in {path!r}")
                    FALLBACKS.add((type(self).__name__, path))
                elif not isinstance(step, QObject):
                    raise Missing(f"{part!r} in {path!r} is not an object")
                chain.append(checked_object(step, label))
            # the parents' wrappers must outlive the child's (see `Handle.below`)
            found._anchor = chain
            return chain[-1]

        found = Handle(label, find, checked_object)
        return found

    def visible(self, path: str) -> Handle:
        """The item at `path` (see `handle`), which must be shown now: the visible one a test
        is about to act on or read."""
        found = self.handle(path)
        assert found.shown(), f"{path!r} is not shown"
        return found

    def present(self, path: str) -> list[Handle]:
        """`[handle]` when the item at `path` (see `handle`) is shown now, else `[]`: what a
        test about to say "it is there" or "it is gone" reads."""
        found = self.handle(path)
        return [found] if found.shown() else []

    def field(self, item: Handle) -> Handle:
        """The TextField or ComboBox inside `item`: a handle."""

        def pick(root: Any) -> Any | None:
            for current in walk(root, "looking for a field"):
                kind = current.metaObject().className()
                if kind.startswith(("TextField", "ComboBox")):
                    return current
            return None

        return Handle.below(item, "a field", pick)

    # --- acting --------------------------------------------------------------------------------

    def key(self, key: Any, modifier: Any = None) -> None:
        self.shown.key(key, modifier)

    def ctrl(self, key: Any) -> None:
        self.shown.key(key, Qt.KeyboardModifier.ControlModifier)

    def press(self, *keys: Any) -> None:
        """Press `keys` one after the other; a `(key, modifier)` pair presses a chord."""
        for key in keys:
            if isinstance(key, tuple):
                self.key(*key)
            else:
                self.key(key)

    def type_into(self, item: Handle, text: str, replace: bool = True) -> None:
        """Put the focus in the field of `item` and type `text` over what is there."""
        self.focus_on(self.field(item))
        if replace:
            self.shown.key(Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
        self.shown.type(text)

    def focus_on(self, item: Any) -> None:
        item.forceActiveFocus()
        self.settle()

    def open_sheet(self, name: str) -> Handle:
        sheet = self.find(name)
        self.wait(lambda: sheet.property("opened"), f"{name} open")
        return sheet

    def open_at(self, path: str) -> Handle:
        """Wait for the sheet or dialog `path` (see `handle`) to open; its handle."""
        sheet = self.handle(path)
        self.wait(lambda: sheet.property("opened"), f"{path} open")
        return sheet

    def section(self) -> str:
        """The section the app shows (the app, not a bare window)."""
        return self.shown.bridges.shell.section

    def open_section(self, section: str) -> None:
        """Press the number of `section` in the project and wait for the app to say so."""
        key = {"bench": Qt.Key.Key_1, "experiments": Qt.Key.Key_2, "runs": Qt.Key.Key_3}
        self.key(key[section])
        self.wait(lambda: self.section() == section, "the section", timeout=30_000)

    def wait_shown(self, name: str, what: str) -> None:
        """Wait until the item called `name` is visible."""
        self.wait(lambda: self.find(name).property("visible"), what, timeout=30_000)

    # --- waiting -------------------------------------------------------------------------------

    def wait(
        self, predicate: Callable[[], Any], what: str, timeout: int = 5000
    ) -> None:
        """Run the event loop until `predicate()` is true; fail naming `what` after `timeout` ms."""
        self.shown.wait_until(predicate, what, timeout)

    def settle(self) -> None:
        """Deliver the queued events (bindings, signals); it never sleeps."""
        self.shown.settle()

    # --- reading the focus ---------------------------------------------------------------------

    def focus_id(self) -> int | None:
        """The address of the item with the focus, or None: plain data, safe across turns."""
        item = self.shown.focus_item()
        return None if item is None else address_of(item)

    def focus_name(self) -> str:
        """The objectName of the item with the focus ("" when none or unnamed)."""
        item = self.shown.focus_item()
        return "" if item is None else checked(item, "the focus").objectName()

    def has_focus(self, where: str | Handle) -> bool:
        """The focus is on the item at `where` (a path, see `handle`, or a handle) or inside
        it; an item that is not there has none."""
        found = self.handle(where) if isinstance(where, str) else where
        focused = self.shown.focus_item()
        return focused is not None and found.exists() and found.contains(focused)

    def focus_property(self, prop: str) -> Any:
        """A property of the item with the focus."""
        item = self.shown.focus_item()
        assert item is not None, "nothing has the focus"
        return checked(item, "the focus").property(prop)
