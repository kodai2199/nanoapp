"""Helpers for the tests of the bench screen: the app on a fake live bench, items found by name."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from nanoapp import bench_fake
from nanoapp.bridges import AppContext
from nanoapp_core.names import SystemFolders
from nanoapp_core.settings import AppSettings
from tests.bridges_support import FakeFactory, FakeLive, until
from tests.conftest import ShownApp

pytest_plugins = ("tests.bridges_support",)


def make_context(tmp_path: Path, fake: Any, simulated: bool = True) -> AppContext:
    folders = SystemFolders(tmp_path / "cfg", tmp_path / "logs", tmp_path / "docs")
    settings = AppSettings(data_folder=tmp_path / "data")
    settings.simulated = simulated
    return AppContext(folders, settings, app_root=None, live_factory=fake)


def enter(shown: ShownApp, name: str = "g", person: str = "Anna Rossi") -> None:
    """Create a user and a group (when none) and open the group."""
    bridges = shown.bridges
    workspace = shown.context.workspace
    if not bridges.shell.user:
        known = workspace.users()
        folder = known[0].folder.name if known else bridges.users.create(person)
        assert bridges.shell.chooseUser(folder)
    user = workspace.user(bridges.shell.user)
    made = workspace.group_folder(user, name)
    bridges.groups.refresh()
    assert bridges.shell.chooseGroup(made.relative_to(user.folder).as_posix())
    until(lambda: bridges.bench.active or bridges.bench.opening, what="the bench")
    shown.settle()


class Screen:
    """The app in a group, with a fake live bench; `live` is the bench the screen shows."""

    def __init__(self, shown: ShownApp, fake: FakeFactory) -> None:
        self.shown = shown
        self.fake = fake

    @property
    def live(self) -> FakeLive:
        return self.fake.live

    @property
    def bench(self) -> Any:
        return self.shown.bridges.bench

    def show(self, view: Any) -> None:
        """The bench now says `view`."""
        self.live.current = view
        self.live.fire()
        until(
            lambda: (
                [r["name"] for r in self.bench.roles] == [r.name for r in view.roles]
                and self.bench.ready == view.ready
                and self.bench.nextStep == view.next
            ),
            what="the bench to show the new view",
        )
        self.shown.settle()

    def items(self, name: str) -> list[Any]:
        """Visible items called `name`, top to bottom, left to right."""
        found = []
        stack = [self.shown.window.contentItem()]
        while stack:
            item = stack.pop()
            if not hasattr(item, "childItems"):
                continue  # not an item (a popup's meta object)
            stack.extend(item.childItems())
            if item.objectName() == name and item.isVisible():
                found.append(item)

        def where(item: Any) -> tuple[float, float]:
            point = item.mapToScene(item.boundingRect().topLeft())
            return (round(point.y()), point.x())

        return sorted(found, key=where)

    def one(self, name: str) -> Any:
        found = self.items(name)
        assert len(found) == 1, f"{len(found)} items called {name!r}"
        return found[0]

    def prop(self, name: str, prop: str) -> Any:
        return self.one(name).property(prop)

    def card(self, role: str) -> Any:
        found = [c for c in self.items("channelCard") if c.property("title") == role]
        assert len(found) == 1, f"no card of {role!r}"
        return found[0]

    def instrument(self, name: str) -> Any:
        found = [c for c in self.items("instrumentCard") if c.property("name") == name]
        assert len(found) == 1, f"no card of {name!r}"
        return found[0]

    def limits(self, role: str) -> list[Any]:
        """The limit fields of a role's card, left to right."""
        return [f for f in self.items("limitField") if f.property("role") == role]

    def entries(self) -> list[tuple[str, str]]:
        """The right side of the status line: (status, text)."""
        found = self.shown.find("statusLine").property("entries").toVariant()
        return [(e["status"], e["text"]) for e in found]

    def open_sheet(self, name: str) -> Any:
        sheet = self.shown.find(name)
        self.shown.wait_until(lambda: sheet.property("opened"), f"{name} open")
        return sheet

    def key(self, key: Any, modifier: Any = None) -> None:
        self.shown.key(key, modifier)

    def ctrl(self, key: Any) -> None:
        from PySide6.QtCore import Qt

        self.shown.key(key, Qt.KeyboardModifier.ControlModifier)

    def field(self, item: Any) -> Any:
        """The TextField or ComboBox inside a bench component."""
        stack = [item]
        while stack:
            current = stack.pop()
            if current.metaObject().className().startswith(("TextField", "ComboBox")):
                return current
            stack.extend(current.childItems())
        raise AssertionError("no field inside")

    def type_into(self, item: Any, text: str, replace: bool = True) -> None:
        """Put the focus in the field of `item` and type `text` over what is there."""
        from PySide6.QtCore import Qt

        self.focus_on(self.field(item))
        if replace:
            self.shown.key(Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
        self.shown.type(text)

    def focus_on(self, item: Any) -> None:
        item.forceActiveFocus()
        self.shown.settle()


@pytest.fixture
def bench_screen(
    start_app: Callable[..., ShownApp], tmp_path: Path
) -> Callable[..., Screen]:
    def make(
        view: Any = None,
        simulated: bool = True,
        setup: Any = None,
        group: str = "g",
        person: str = "Anna Rossi",
    ) -> Screen:
        fake = FakeFactory()
        first = view if view is not None else bench_fake.view()

        def prepare(live: FakeLive) -> None:
            live.current = first
            if setup is not None:
                setup(live)

        fake.setup = prepare
        shown = start_app(context=make_context(tmp_path, fake, simulated))
        enter(shown, group, person)
        screen = Screen(shown, fake)
        shown.wait_until(
            lambda: shown.find("benchScreen").property("visible"), "the bench screen"
        )
        return screen

    return make
