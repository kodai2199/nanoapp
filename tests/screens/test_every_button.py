"""Every button of every view does something (M6 words, step 6).

A button that does nothing is the worst a screen can have: it looks like a promise. The first usability
review found one (U1: the link at the foot of an experiment card, with no action to run, was dead). This test
draws every view of the app the picture tool knows (`tools.shots.VIEWS`, with its fakes), finds every
visible, enabled `AppButton`, link, card and row that has a click handler, clicks each with a real mouse
event, and asks what happened. Something must have: a call recorded by a fake (the instruments, the control, the
queue), a change in the properties of a bridge, a section, screen, dialog, menu or sheet that opened or
went, a property of something on screen that changed, focus that went to something else, the clipboard that
was written, or a file or address opened.

A click only counts when it reaches the item: a button behind a dialog, or scrolled out of sight, is tried
again in a fresh run of the view, or, when it never can be reached, reported. `EXEMPT` lists the buttons
that do nothing visible on purpose, each with the reason.
"""

from __future__ import annotations

import shutil
import time
from pathlib import Path
from typing import Any, NamedTuple

import pytest
import shiboken6
from PySide6.QtCore import QObject, QPoint, QPointF, Qt, QUrl, Slot
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtQuick import QQuickItem
from PySide6.QtTest import QTest

from tools import shots

pytest_plugins = ("tests.bridges_support",)

VIEWS = sorted(
    name for name, view in shots.VIEWS.items() if isinstance(view, shots.AppView)
)

# How long a click may take to show its effect (some go through a bridge thread).
EFFECT_SECONDS = 1.0
# Fresh runs of one view to reach the buttons a click on another put out of reach.
MAX_PASSES = 14
# What one button reads of an item, to see it change: text and states.
WATCHED = (
    "text",
    "checked",
    "selected",
    "currentIndex",
    "enabled",
    "title",
    "count",
    "busy",
    "value",
)
# Items that carry a click handler.
SIGNALS = ("clicked()", "toggled()")

_NO_PLUGINS = (
    "the picture's fake runs have no experiment installed: `Run.useParameters` waits for offers that never come "
    "(a silent end when no experiment is installed at all; noted in the M6 review, not a regression of this step)"
)
_SAME_MESSAGE = "the sheet shows the refusal of the data folder already, and these two would show the same one"

# Buttons that are found but not clicked: object name -> why. A click would leave the system's own
# dialog open over the window, which the off-screen platform cannot show or close.
NOT_CLICKED: dict[str, str] = {
    "changeFolder": "opens the system's folder dialog",
    "addFolder": "opens the system's folder dialog (the Plugins page's)",
    "windowMinimize": "would minimize the test window",
    "windowMaximize": "would change the test window's size",
    "windowClose": "would close the test window",
}

# (view or "*", object name) -> why a click on it shows nothing the test can see.
EXEMPT: dict[tuple[str, str], str] = {
    (
        "plugin-rows",
        "pluginAgain",
    ): "the rows are made up: there is no folder to prepare again",
    ("run-open", "useButton"): _NO_PLUGINS,
    ("run-open-interrupted", "useButton"): _NO_PLUGINS,
    ("run-open-notsafe", "useButton"): _NO_PLUGINS,
    ("settings-message", "defaultFolder"): _SAME_MESSAGE,
    ("settings-message", "openFolder"): _SAME_MESSAGE,
}
for _view in (
    "run-form run-form-wrong run-form-blocked run-form-away run-lockin-form run-confirm-form queue-idle queue-confirm queue-held-stopped queue-held-refused queue-held-failed queue-held-notsafe queue-held-point"
).split():
    EXEMPT[(_view, "defaultsButton")] = (
        "the form of this view already holds the defaults: there is nothing to put back"
    )


class Candidate(NamedTuple):
    key: tuple[
        str, int
    ]  # object name (or type), and which one of that name in the tree
    name: str
    text: str


def _live(item: Any) -> bool:
    return shiboken6.isValid(item) and isinstance(item, QQuickItem)


def _connected(item: QQuickItem, signal: str) -> bool:
    meta = item.metaObject()
    index = meta.indexOfSignal(signal)
    return index >= 0 and item.isSignalConnected(meta.method(index))


def _kind(item: QQuickItem) -> str:
    return item.metaObject().className().split("_QMLTYPE")[0]


def _ancestors(item: QQuickItem) -> list[QQuickItem]:
    found = []
    while item is not None:
        found.append(item)
        item = item.parentItem()
    return found


def _inside(inner: QQuickItem, outer: QQuickItem) -> bool:
    return any(a == outer for a in _ancestors(inner))


def _clipped(item: QQuickItem, scene: QPointF) -> bool:
    """True when an ancestor that clips does not contain the scene point."""
    for ancestor in _ancestors(item):
        if ancestor.clip() and not ancestor.contains(ancestor.mapFromScene(scene)):
            return True
    return False


def _topmost(item: QQuickItem, point: QPointF) -> QQuickItem | None:
    """The item that gets a mouse press at `point` (in `item`'s own coordinates), searching down."""
    for child in reversed(sorted(item.childItems(), key=lambda c: c.z())):
        if not child.isVisible() or not child.isEnabled():
            continue
        if child.objectName() in ("AppToolTip", "pressWatcher"):
            continue  # a tooltip never takes the click, nor does what only watches presses
        if _kind(child) == "QQuickOverlay" and not _popups_of(child):
            continue  # nothing open in the overlay: the click goes through
        local = child.mapFromItem(item, point)
        if child.clip() and not child.contains(local):
            continue
        found = _topmost(child, local)
        if found is not None:
            return found
        if child.acceptedMouseButtons() != Qt.MouseButton.NoButton and child.contains(
            local
        ):
            return child
    return None


def _shown_by_hover(item: QQuickItem) -> bool:
    """True for the "more" button of a row or card: it is enabled only while the pointer or the
    keyboard is on its row, so whether it is enabled when listed depends on where the pointer
    last was. A user hovers the row first; the walk does the same (`_hover`)."""
    row = item.parentItem()
    return (
        item.objectName() == "moreButton"
        and row is not None
        and row.property("hasMenu") is True
    )


def _hover(window: Any, item: QQuickItem) -> None:
    """Move the pointer onto the row of a "more" button, until the button is enabled."""
    if item.isEnabled() or not _shown_by_hover(item):
        return
    row = item.parentItem()
    centre = row.mapToScene(QPointF(row.width() / 2, row.height() / 2)).toPoint()
    QTest.mouseMove(window, centre)
    deadline = time.monotonic() + EFFECT_SECONDS
    while not item.isEnabled() and time.monotonic() < deadline:
        QGuiApplication.processEvents()
        time.sleep(0.02)


def _hover_blocked(window: Any, item: QQuickItem) -> bool:
    """A row's "more" button still off after the hover, with a menu or dialog open over its
    window or sheet: that popup takes the pointer, so the row never shows the button."""
    return (
        not item.isEnabled()
        and _shown_by_hover(item)
        and _popups(window) > (1 if _in_overlay(item) else 0)
    )


def _candidates(window: Any) -> list[tuple[Candidate, QQuickItem]]:
    """Every visible, enabled item with a click handler, in tree order, with a key that lasts a run."""
    seen: dict[str, int] = {}
    found = []
    for item in shots._items(window.contentItem()):
        if not any(_connected(item, signal) for signal in SIGNALS):
            continue
        name = item.objectName() or _kind(item)
        ordinal = seen[name] = seen.get(name, -1) + 1
        if (
            item.isVisible()
            and (item.isEnabled() or _shown_by_hover(item))
            and item.width() > 0
            and item.height() > 0
        ):
            text = item.property("text")
            found.append(
                (
                    Candidate(
                        (name, ordinal), name, text if isinstance(text, str) else ""
                    ),
                    item,
                )
            )
    return found


def _in_overlay(item: QQuickItem) -> bool:
    return any(_kind(a) == "QQuickOverlay" for a in _ancestors(item))


def _popup_of(item: QQuickItem) -> QQuickItem | None:
    """The dialog, menu or sheet `item` lives in (the overlay's child above it), or None."""
    for a in _ancestors(item):
        parent = a.parentItem()
        if parent is not None and _kind(parent) == "QQuickOverlay":
            return a
    return None


def _in_file_field(item: QQuickItem) -> bool:
    """A file field's Choose button opens the system's file dialog."""
    found = item.parentItem()
    while found is not None:
        if found.objectName() == "fileField":
            return True
        found = found.parentItem()
    return False


def _spot(window: Any, item: QQuickItem) -> QPoint | str:
    """A point of `item` where a click reaches it; else "popup" (a dialog, menu or sheet is over it)
    or "covered" (behind something else, or out of sight)."""
    over = False
    width, height = item.width(), item.height()
    scene_root = window.contentItem()
    for fx, fy in (
        (0.5, 0.5),
        (0.2, 0.5),
        (0.8, 0.5),
        (0.5, 0.2),
        (0.5, 0.8),
        (0.2, 0.2),
        (0.8, 0.8),
    ):
        here = QPointF(width * fx, height * fy)
        scene = item.mapToScene(here)
        if not (
            0 <= scene.x() < scene_root.width() and 0 <= scene.y() < scene_root.height()
        ):
            continue
        if _clipped(item, scene):
            continue
        hit = _topmost(scene_root, scene)
        if hit is not None and _inside(hit, item):
            return scene.toPoint()
        # a popup over another (the index dialog over the Settings sheet) covers it too
        over = over or (
            hit is not None
            and _in_overlay(hit)
            and (not _in_overlay(item) or _popup_of(hit) is not _popup_of(item))
        )
    return "popup" if over else "covered"


def _items_state(window: Any) -> tuple[Any, ...]:
    rows = []
    for item in shots._items(window.contentItem()):
        if _kind(item) == "QQuickOverlay":
            continue  # shows when a tooltip does; the popups are counted apart
        if not item.isVisible() or any(
            a.objectName() == "AppToolTip" for a in _ancestors(item)
        ):
            continue  # a tooltip the pointer brings up is not an effect of the click
        row = [_kind(item), item.objectName()]
        row += [item.property(name) for name in WATCHED]
        rows.append(tuple(map(repr, row)))
    return tuple(rows)


def _bridges_state(running: Any) -> str:
    rows = []
    for name, bridge in vars(running.bridges).items():
        if not isinstance(bridge, QObject):
            continue
        meta = bridge.metaObject()
        for number in range(meta.propertyCount()):
            prop = meta.property(number)
            if prop.isReadable():
                rows.append(f"{name}.{prop.name()}={prop.read(bridge)!r}")
    return "\n".join(rows)


class Effects:
    """What the app has done so far: for a click to be seen as having done something."""

    def __init__(
        self, window: Any, running: Any, recorded: Any, opened: list[str]
    ) -> None:
        self.window, self.running, self.recorded, self.opened = (
            window,
            running,
            recorded,
            opened,
        )

    def snapshot(self) -> tuple[Any, ...]:
        return (
            self.recorded(),
            tuple(self.opened),
            QGuiApplication.clipboard().text(),
            _bridges_state(self.running),
            _items_state(self.window),
            _popups(self.window),
        )

    def quiet(self) -> None:
        """Wait until the app stops changing: what an earlier click set going (a refusal
        that comes back from the bridge thread) must not be taken for this click's."""
        last, since = self.snapshot(), time.monotonic()
        deadline = since + EFFECT_SECONDS
        while time.monotonic() < min(deadline, since + 0.15):
            QGuiApplication.processEvents()
            time.sleep(0.02)
            now = self.snapshot()
            if now != last:
                last, since = now, time.monotonic()

    def focus(self) -> QQuickItem | None:
        item = self.window.activeFocusItem()
        return item if item is not None and _live(item) else None


def _address(item: Any) -> int | None:
    """Where the item lives (the wrapper may be gone by the time it is compared)."""
    return None if item is None else shiboken6.getCppPointer(item)[0]


def _click(window: Any, point: QPoint) -> None:
    QTest.mouseClick(
        window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, point
    )


def _popups_of(overlay: QQuickItem) -> int:
    return sum(
        1
        for c in overlay.childItems()
        if c.isVisible() and c.objectName() != "AppToolTip"
    )


def _popups(window: Any) -> int:
    """How many dialogs, menus and sheets are open (visible items in the overlay; a
    tooltip, which the pointer left over a button brings up, is not one)."""
    overlays = [
        i for i in window.contentItem().childItems() if _kind(i) == "QQuickOverlay"
    ]
    return _popups_of(overlays[0]) if overlays else 0


def _settled_popups(window: Any) -> int:
    """The number of popups once it has stopped changing (they fade in and out)."""
    last, since = -1, time.monotonic()
    deadline = since + EFFECT_SECONDS
    while time.monotonic() < deadline:
        QGuiApplication.processEvents()
        now = _popups(window)
        if now != last:
            last, since = now, time.monotonic()
        elif time.monotonic() - since > 0.25:
            break
        time.sleep(0.02)
    return last


def _close_popups(window: Any, left: int) -> None:
    """Escape closes what a click opened, until as many popups are open as before it."""
    deadline = time.monotonic() + EFFECT_SECONDS
    while _popups(window) > left and time.monotonic() < deadline:
        QTest.keyClick(window, Qt.Key.Key_Escape)
        for _ in range(10):
            QGuiApplication.processEvents()
            time.sleep(0.02)


class Visit:
    """One run of a view: click what is still to try; what each click did goes in `outcome`."""

    def __init__(
        self,
        todo: set[tuple[str, int]],
        outcome: dict[tuple[str, int], str],
        opened: list[str],
        wait_instruments: bool = True,
    ) -> None:
        self.todo, self.outcome, self.opened = todo, outcome, opened
        self.wait_instruments = wait_instruments
        self.listed: dict[tuple[str, int], Candidate] = {}

    def __call__(self, window: Any, running: Any, recorded: Any) -> None:
        if self.wait_instruments:
            # A project opens its instruments on a thread: until it is open the screen shows
            # no instrument, and buttons come and go (a slow runner lists them in one
            # run and misses them in the next). List once the instruments have settled.
            shots._wait(
                lambda: not running.bridges.instruments.opening,
                "the instruments did not finish opening",
            )
            QGuiApplication.processEvents()
        effects = Effects(window, running, recorded, self.opened)
        for candidate, item in _candidates(window):
            self.listed[candidate.key] = candidate
            # What a popup that is open from the start covers is tried in the views of those screens.
            if _spot(window, item) == "popup" and candidate.key in self.todo:
                self.outcome.setdefault(candidate.key, "behind a popup")
        for key in list(self.listed):
            if key not in self.todo or key in self.outcome:
                continue
            if not self._settle(window, key):
                continue
            item = _locate(window, key)
            if item is None:
                continue
            _hover(window, item)
            point = _spot(window, item)
            if isinstance(point, str):
                _reveal(item)
                QGuiApplication.processEvents()
                item = _locate(window, key)
                if item is None:
                    continue
                _hover(window, item)
                point = _spot(window, item)
            if isinstance(point, str):
                if point == "popup" or _hover_blocked(
                    window, item
                ):  # the view's own popup (a click's is closed before the next)
                    self.outcome[key] = "behind a popup"
                continue  # else out of reach now: tried again in a fresh run
            if key[0] in NOT_CLICKED or _in_file_field(item):
                self.outcome[key] = "not clicked"
                continue
            if item.property("selected") is True:
                self.outcome[key] = (
                    "already selected"  # clicking what is chosen already changes nothing
                )
                continue
            QGuiApplication.clipboard().clear()
            effects.quiet()
            before, focus_before = effects.snapshot(), _address(effects.focus())
            open_before = _popups(window)
            _click(window, point)
            self.outcome[key] = self._effect(window, effects, key, before, focus_before)
            _close_popups(window, open_before)
            if _settled_popups(window) < open_before:
                return  # a dialog or sheet went: what is left of this run is tried in a fresh one
            QGuiApplication.processEvents()

    def _settle(self, window: Any, key: tuple[str, int]) -> bool:
        """Wait until the item stops moving (a sheet slides in, a list scrolls); False when it is gone."""
        last = None
        deadline = time.monotonic() + EFFECT_SECONDS
        while time.monotonic() < deadline:
            item = _locate(window, key)
            if item is None:
                return False
            here = item.mapToScene(QPointF(0, 0))
            where = (round(here.x()), round(here.y()))
            if where == last:
                return True
            last = where
            QGuiApplication.processEvents()
            time.sleep(0.03)
        return True

    def _effect(
        self,
        window: Any,
        effects: Effects,
        key: tuple[str, int],
        before: tuple[Any, ...],
        focus_before: int | None,
    ) -> str:
        """ "ok" as soon as the click has shown an effect, "dead" when none comes in time."""
        deadline = time.monotonic() + EFFECT_SECONDS
        while True:
            QGuiApplication.processEvents()
            clicked = _locate(window, key)
            focus = effects.focus()
            if focus is not None and (
                clicked is None
                or not (_inside(focus, clicked) or _inside(clicked, focus))
            ):
                # A click that can take focus leaves it on the item; focus anywhere else was sent there.
                takes = clicked is not None and bool(
                    clicked.property("focusPolicy") & Qt.FocusPolicy.ClickFocus.value
                )
                if takes or _address(focus) != focus_before:
                    return "ok"
            if effects.snapshot() != before:
                return "ok"
            if time.monotonic() > deadline:
                return "dead"
            time.sleep(0.05)


def _locate(window: Any, key: tuple[str, int]) -> QQuickItem | None:
    """The visible, enabled item of this key now (a wrapper is never kept across an event turn)."""
    for candidate, item in _candidates(window):
        if candidate.key == key:
            return item
    return None


def _reveal(item: QQuickItem | None) -> None:
    """Scroll the lists the item is in until it is in the middle of each (what a user's wheel does)."""
    if item is None:
        return
    for ancestor in _ancestors(item)[1:]:
        if (
            ancestor.property("contentY") is None
            or ancestor.property("contentItem") is None
        ):
            continue
        content = ancestor.property("contentItem")
        top = item.mapToItem(content, QPointF(0, 0)).y()
        room = max(0.0, ancestor.property("contentHeight") - ancestor.height())
        ancestor.setProperty(
            "contentY",
            min(room, max(0.0, top - (ancestor.height() - item.height()) / 2)),
        )


def _visit_view(
    name: str, tmp_path: Path, opened: list[str]
) -> tuple[dict[tuple[str, int], str], dict[tuple[str, int], Candidate], list[str]]:
    view = shots.VIEWS[name]
    outcome: dict[tuple[str, int], str] = {}
    listed: dict[tuple[str, int], Candidate] = {}
    problems: list[str] = []
    stalled = 0
    for number in range(MAX_PASSES):
        todo = {k for k in listed if k not in outcome} if listed else None
        visit = Visit(
            todo if todo is not None else _ALL,
            outcome,
            opened,
            wait_instruments=view.instruments
            != "opening",  # that view holds the open on purpose
        )
        before = len(outcome)
        work = tmp_path / f"pass-{number}"
        work.mkdir()
        shots._draw_app(view, "light", "en", work, problems, name, inspect=visit)
        shutil.rmtree(work, ignore_errors=True)
        listed.update(visit.listed)
        stalled = stalled + 1 if len(outcome) == before else 0
        if problems or stalled == 2 or all(k in outcome for k in listed):
            break
    return outcome, listed, problems


class _Everything(set):
    def __contains__(self, _: object) -> bool:
        return True


_ALL: set[tuple[str, int]] = _Everything()


class _Opener(QObject):
    """Stands where the system opens a folder or an address: it records, and opens nothing."""

    def __init__(self) -> None:
        super().__init__()
        self.opened: list[str] = []

    @Slot(QUrl)
    def take(self, url: QUrl) -> None:
        self.opened.append(url.toString())


@pytest.fixture
def opened_addresses(qapp: Any) -> Any:
    """Folders and addresses the app asks the system to open are recorded, never opened."""
    opener = _Opener()
    for scheme in ("file", "http", "https", "mailto"):
        QDesktopServices.setUrlHandler(scheme, opener, "take")
    yield opener.opened
    for scheme in ("file", "http", "https", "mailto"):
        QDesktopServices.unsetUrlHandler(scheme)


@pytest.fixture
def single_clicks(qapp: Any) -> Any:
    """What the app puts off until no double click can come is done at once: a queue row folds its
    keys line then, and the rows would move between the aim and the click."""
    hints = QGuiApplication.styleHints()
    usual = hints.mouseDoubleClickInterval()
    hints.setMouseDoubleClickInterval(1)
    yield
    hints.setMouseDoubleClickInterval(usual)


@pytest.mark.parametrize("name", VIEWS)
@pytest.mark.usefixtures("single_clicks")
def test_every_button_of_the_view_does_something(
    name: str,
    qapp: Any,
    tmp_path: Path,
    opened_addresses: list[str],
    trashed: list[Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("NANOAPP_SHOTS_TIMEOUT", "30")
    outcome, listed, problems = _visit_view(name, tmp_path, opened_addresses)
    assert not problems, problems
    dead = [
        listed[k]
        for k, v in outcome.items()
        if v == "dead" and (name, k[0]) not in EXEMPT and ("*", k[0]) not in EXEMPT
    ]
    unreached = [
        listed[k]
        for k in listed
        if k not in outcome and (name, k[0]) not in EXEMPT and ("*", k[0]) not in EXEMPT
    ]
    assert not dead, f"{name}: clicked, and nothing happened: " + ", ".join(
        f"{c.name}#{c.key[1]} {c.text!r}" for c in dead
    )
    assert not unreached, f"{name}: never reachable by a click: " + ", ".join(
        f"{c.name}#{c.key[1]} {c.text!r}" for c in unreached
    )


def test_a_file_chosen_for_a_view_is_still_there(qapp: Any, tmp_path: Path) -> None:
    """The form looks at its files every two seconds: one that is gone is said to have changed."""
    kept: list[bool] = []

    def look(_window: Any, running: Any, _recorded: Any) -> None:
        kept.extend(
            Path(f["path"]).is_file() for f in running.bridges.run.files.values()
        )

    problems: list[str] = []
    name = "run-pulses-confirm"
    shots._draw_app(
        shots.VIEWS[name], "light", "en", tmp_path, problems, name, inspect=look
    )
    assert not problems
    assert kept and all(kept)
