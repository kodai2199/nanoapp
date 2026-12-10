"""Helpers for the bench screen tests: the app on a fake live bench, items found by name.

No helper keeps a wrapper of a QML item across an event-loop turn (see `tests/item_walk.py`): what
`Screen` returns for an item is a `Handle`, which finds its item again on every use, so a test may
keep it across waits. What it returns for a value is plain data.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from nanoapp import _bench_fake as bench_fake
from nanoapp.bridges import AppContext
from nanoapp_core.names import SystemFolders
from nanoapp_core.settings import AppSettings
from tests.bridges_support import FakeFactory, FakeLive, until
from tests.conftest import ShownApp
from tests.item_walk import Handle, address_of, checked, items_named, walk

pytest_plugins = ("tests.bridges_support",)


def make_context(
    tmp_path: Path, fake: Any, simulated: bool = True, clock: Any = None
) -> AppContext:
    folders = SystemFolders(tmp_path / "cfg", tmp_path / "logs", tmp_path / "docs")
    settings = AppSettings(data_folder=tmp_path / "data")
    settings.simulated = simulated
    context = AppContext(folders, settings, app_root=None, live_factory=fake)
    if clock is not None:
        context.clock = clock
    return context


def enter(shown: ShownApp, name: str = "g", person: str = "Anna Rossi") -> None:
    """Create a user and a project (when there is none) and open the project."""
    bridges = shown.bridges
    data_folder = shown.context.data_folder
    if not bridges.shell.user:
        known = data_folder.users()
        folder = known[0].folder.name if known else bridges.users.create(person)
        assert bridges.shell.chooseUser(folder)
    user = data_folder.user(bridges.shell.user)
    made = data_folder.project_folder(user, name)
    bridges.projects.refresh()
    assert bridges.shell.chooseProject(made.relative_to(user.folder).as_posix())
    assert bridges.shell.setSection("bench")  # a project opens on its overview
    until(lambda: bridges.bench.active or bridges.bench.opening, what="the bench")
    shown.settle()


# An elided text may report one or two pixels over its item, and a font measures a little wider
# (hinting and rounding differ between FreeType, DirectWrite and CoreText) and tips a text that
# fits by a pixel or two on Linux into eliding: every text-fit assertion allows this much.
TEXT_SLACK = 2


def fits(item: Any) -> bool:
    """The whole text of `item` fits its width, within `TEXT_SLACK` (an elided text counts as
    having fitted closely)."""
    wide = item.property("implicitWidth")
    assert wide is not None, "the item has no implicitWidth"
    return wide <= item.width() + TEXT_SLACK


def overflows(item: Any) -> bool:
    """The text is not elided and is wider than its item, beyond `TEXT_SLACK`."""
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


class Screen:
    """The app in a project, on a fake live bench; `live` is the bench the screen shows."""

    def __init__(self, shown: ShownApp, fake: FakeFactory) -> None:
        self.shown = shown
        self.fake = fake

    @property
    def live(self) -> FakeLive:
        return self.fake.live

    @property
    def bench(self) -> Any:
        return self.shown.bridges.bench

    def root(self) -> Any:
        return self.shown.window.contentItem()

    def applied(self) -> bool:
        """The bridge has taken the view the live bench says now (not just its names or flags)."""
        # `_view` is the last view the bridge read: the one point at which "applied" is exact.
        return self.bench._feed.view == self.live.view()

    def show(
        self,
        view: Any,
        until_: Callable[[], Any] | None = None,
        what: str = "the new view on the screen",
    ) -> None:
        """The bench now says `view`: return once the bridge has applied exactly that view, the
        events it set going are delivered and, when given, `until_()` (the thing the caller will
        assert on, as a test of the items) is true."""
        self.live.current = view
        self.live.fire()
        until(self.applied, what="the bridge to take the new view")
        self.shown.settle()
        if until_ is not None:
            self.shown.wait_until(until_, what)

    def items(self, name: str) -> list[Handle]:
        """Handles to the visible items called `name`, top to bottom then left to right.

        The list is made now; handle `i` is always "the `i`-th such item" when it is used.
        """
        found = len(items_named(self.root(), name))
        return [Handle.named(self.root, name, i) for i in range(found)]

    def one(self, name: str) -> Handle:
        found = len(items_named(self.root(), name))
        assert found == 1, f"{found} items called {name!r}"
        return Handle.named(self.root, name, unique=True)

    def prop(self, name: str, prop: str) -> Any:
        return self.one(name).property(prop)

    def find(self, name: str) -> Handle:
        """The object called `name` (visible or not; a dialog, a sheet, an item): a handle."""
        return Handle.object(self.shown.window, name)

    def wait(
        self, predicate: Callable[[], Any], what: str, timeout: int = 5000
    ) -> None:
        self.shown.wait_until(predicate, what, timeout)

    def _card(self, kind: str, key: str, value: str, what: str) -> Handle:
        """One card `kind` whose `key` is `value`; the card may still be on its way, so wait."""
        card = Handle.named(self.root, kind, 0, (key, value), unique=True)
        self.shown.wait_until(card.exists, f"no card {what!r}")
        return card

    def card(self, role: str) -> Handle:
        return self._card("channelCard", "title", role, role)

    def instrument(self, name: str) -> Handle:
        return self._card("instrumentCard", "name", name, name)

    def limits(self, role: str) -> list[Handle]:
        """The limit fields of the role's card, left to right."""
        match = ("role", role)
        found = len(items_named(self.root(), "limitField", match))
        return [Handle.named(self.root, "limitField", i, match) for i in range(found)]

    def entries(self) -> list[tuple[str, str]]:
        """The right side of the status line: (status, text)."""
        found = self.find("statusLine").property("entries").toVariant()
        return [(e["status"], e["text"]) for e in found]

    def open_sheet(self, name: str) -> Handle:
        sheet = self.find(name)
        self.shown.wait_until(lambda: sheet.property("opened"), f"{name} open")
        return sheet

    def key(self, key: Any, modifier: Any = None) -> None:
        self.shown.key(key, modifier)

    def to_overview(self) -> None:
        """Esc from the Bench: the project's overview, from where Esc leaves the project."""
        from PySide6.QtCore import Qt

        shell = self.shown.bridges.shell
        self.key(Qt.Key.Key_Escape)
        until(lambda: shell.section == "overview", what="the overview")

    def to_bench(self) -> None:
        """Key 1: back on the Bench from the overview (Stay in the leave sheet stays there)."""
        from PySide6.QtCore import Qt

        shell = self.shown.bridges.shell
        self.key(Qt.Key.Key_1)
        until(lambda: shell.section == "bench", what="the Bench")

    def ctrl(self, key: Any) -> None:
        from PySide6.QtCore import Qt

        self.shown.key(key, Qt.KeyboardModifier.ControlModifier)

    def field(self, item: Handle) -> Handle:
        """The TextField or ComboBox inside a bench component, as a handle."""

        def pick(root: Any) -> Any | None:
            for current in walk(root, "looking for a field"):
                kind = current.metaObject().className()
                if kind.startswith(("TextField", "ComboBox")):
                    return current
            return None

        return Handle.below(item, "a field", pick)

    def type_into(self, item: Handle, text: str, replace: bool = True) -> None:
        """Put focus in the field of `item` and type `text` over what is there."""
        from PySide6.QtCore import Qt

        self.focus_on(self.field(item))
        if replace:
            self.shown.key(Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
        self.shown.type(text)

    def focus_id(self) -> int | None:
        """The address of the item that has the focus, or None: plain data, safe across turns."""
        item = self.shown.focus_item()
        return None if item is None else address_of(item)

    def focus_name(self) -> str:
        """The objectName of the item that has the focus ("" when none or unnamed)."""
        item = self.shown.focus_item()
        return "" if item is None else checked(item, "the focus").objectName()

    def focus_property(self, prop: str) -> Any:
        """A property of the item that has the focus."""
        item = self.shown.focus_item()
        assert item is not None, "nothing has the focus"
        return checked(item, "the focus").property(prop)

    def focus_on(self, item: Any) -> None:
        item.forceActiveFocus()
        self.shown.settle()


Make = Callable[..., Screen]


def ready(make: Make, view: Any = None, **kwargs: Any) -> Screen:
    """A screen on `view` (the ready bench when None), once the bench is open and settled."""
    screen = make(view if view is not None else bench_fake.view(), **kwargs)
    until(lambda: screen.bench.active, what="the bench")
    screen.shown.settle()
    return screen


def searches(screen: Screen) -> int:
    """How many searches the fake bench was asked for."""
    return len([c for c in screen.live.calls if c[0] == "search"])


def open_add(screen: Screen) -> Handle:
    """Open the add-instrument sheet by its shortcut."""
    from PySide6.QtCore import Qt

    screen.ctrl(Qt.Key.Key_I)
    return screen.open_sheet("addInstrumentSheet")


@pytest.fixture
def bench_screen(
    start_app: Callable[..., ShownApp], tmp_path: Path
) -> Callable[..., Screen]:
    def make(
        view: Any = None,
        simulated: bool = True,
        setup: Any = None,
        project: str = "g",
        person: str = "Anna Rossi",
        clock: Any = None,
    ) -> Screen:
        fake = FakeFactory()
        first = view if view is not None else bench_fake.view()

        def prepare(live: FakeLive) -> None:
            live.current = first
            if setup is not None:
                setup(live)

        fake.setup = prepare
        shown = start_app(context=make_context(tmp_path, fake, simulated, clock))
        enter(shown, project, person)
        screen = Screen(shown, fake)
        shown.wait_until(
            lambda: shown.find("benchScreen").property("visible"), "the bench screen"
        )
        return screen

    return make
