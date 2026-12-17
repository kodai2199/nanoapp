"""The instruments screen: the app in a project, on a fake live instruments, with the instruments' cards, limits
and status line found by handle. The mechanics are `tests/harness/screen.py`'s."""

from __future__ import annotations

from dataclasses import replace
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import Qt

from tools.fakes import instruments as instruments_fake
from nanoapp.bridges import AppContext
from nanoapp_core.names import SystemFolders
from nanoapp_core.settings import AppSettings
from tests.bridges_support import FakeFactory, until
from tools.fakes.instruments import FakeLive
from tests.conftest import ShownApp
from tests.harness.items import Handle, position
from tests.harness.screen import Screen

pytest_plugins = ("tests.bridges_support",)


def make_context(
    tmp_path: Path, fake: Any, simulated: bool = True, clock: Any = None
) -> AppContext:
    folders = SystemFolders(tmp_path / "cfg", tmp_path / "logs", tmp_path / "docs")
    settings = AppSettings(data_folder=tmp_path / "data")
    settings = replace(settings, simulated=simulated)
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
    assert bridges.shell.setSection("instruments")  # a project opens on its overview
    until(
        lambda: bridges.instruments.active or bridges.instruments.opening,
        what="the instruments",
    )
    shown.settle()


class InstrumentsScreen(Screen):
    """The app in a project, on a fake live instruments; `live` is the instruments the screen shows."""

    root_name = "instrumentsScreen"

    def __init__(self, shown: ShownApp, fake: FakeFactory) -> None:
        super().__init__(shown)
        self.fake = fake

    @property
    def live(self) -> FakeLive:
        return self.fake.live

    @property
    def instruments(self) -> Any:
        return self.shown.bridges.instruments

    def applied(self) -> bool:
        """The bridge has taken the view the live instruments say now (not just its names or flags)."""
        # `_view` is the last view the bridge read: the one point at which "applied" is exact.
        return self.instruments._feed.view == self.live.view()

    def show(
        self,
        view: Any,
        until_: Callable[[], Any] | None = None,
        what: str = "the new view on the screen",
    ) -> None:
        """The instruments now says `view`: return once the bridge has applied exactly that view, the
        events it set going are delivered and, when given, `until_()` (the thing the caller will
        assert on, as a test of the items) is true."""
        self.live.current = view
        self.live.fire()
        until(self.applied, what="the bridge to take the new view")
        self.settle()
        if until_ is not None:
            self.wait(until_, what, timeout=30_000)

    def instrument(self, name: str) -> Handle:
        """The instrument card called `name`; it may still be on its way, so wait."""
        card = self.handle("instruments.cards").where(name=name)
        self.wait(card.exists, f"no card {name!r}", timeout=30_000)
        return card

    def row(self, key: str) -> Handle:
        """The channel row of "smu1:a", with its parts (`wired`, `limitFields`, `confirm`, ...)."""

        def find() -> Handle | None:
            return next((h for h in self.rows() if h.property("value") == key), None)

        self.wait(lambda: find() is not None, f"no channel row {key!r}", timeout=30_000)
        found = find()
        assert found is not None
        return found

    def limits(self, key: str) -> list[Handle]:
        """The limit fields of the channel "smu1:a", left to right."""
        return [h for h in self.row(key).part("limitFields").all() if h.shown()]

    def switches(self, key: str) -> list[Handle]:
        """The switches of channel "smu1:a" (`toggle`, `note`), top to bottom."""
        return self.row(key).part("switchRows").all()

    def wired(self, key: str) -> Handle:
        """The "Wired to" box of the channel "smu1:a"."""
        return self.row(key).part("wired")

    def each(self, part: str) -> list[Handle]:
        """The shown `part` of every channel row, top to bottom; `limitField` is every field."""
        found = []
        for line in self.rows():
            if part == "limitField":
                found += [h for h in line.part("limitFields").all() if h.shown()]
            elif line.part(part).shown():
                found.append(line.part(part))
        return sorted(found, key=lambda h: position(h.item()))

    def shown_in(self, view: str) -> list[Handle]:
        """The shown delegates of the view at `view` (see `Screen.handle`), in model order."""
        return [h for h in self.handle(view).all() if h.shown()]

    def row_parts(self, part: str) -> list[Handle]:
        """The shown `part` of every channel row (`nameLabel`, `kindsLabel`, `roleLabel`,
        `readingLabel`, `readingTip`, `zeroKept`), top to bottom."""
        return [h.part(part) for h in self.rows() if h.part(part).shown()]

    def instrument_cards(self) -> list[Handle]:
        return [h for h in self.handle("instruments.cards").all() if h.shown()]

    def shown_at(self, path: str) -> list[Handle]:
        """The handle at `path` when it is shown, else nothing: for a line that comes
        and goes (the message, the roles' need)."""
        found = self.handle(path)
        return [found] if found.shown() else []

    def row_readings(self, kept: bool) -> list[Handle]:
        """The shown reading line of each channel row that does (`kept`) or does not
        hold a kept value."""
        return self._reading_lines(self.rows(), "readingLabel", kept)

    @staticmethod
    def _reading_lines(holders: list[Handle], part: str, kept: bool) -> list[Handle]:
        """The shown `part` of each holder that does (`kept`) or does not hold a kept
        value."""
        return [
            h.part(part)
            for h in holders
            if bool(h.property("holdsKept")) == kept and h.part(part).shown()
        ]

    def instrument_tags(self) -> list[Handle]:
        """The "in a run" tag of every shown instrument card."""
        return [
            h.part("inRunTag")
            for h in self.instrument_cards()
            if h.part("inRunTag").shown()
        ]

    def rows(self) -> list[Handle]:
        """The shown channel rows of every instrument card, top to bottom."""
        found = []
        for card in self.instrument_cards():
            lines = card.part("rowsItem.lines")
            if lines.exists():
                found += [h for h in lines.all() if h.shown()]
        return found

    def entries(self) -> list[tuple[str, str]]:
        """The right side of the status line: (status, text)."""
        found = self.handle("shell.statusLine").property("entries").toVariant()
        return [(e["status"], e["text"]) for e in found]

    def to_overview(self) -> None:
        """Esc from the Instruments: the project's overview, from where Esc leaves the project."""
        shell = self.shown.bridges.shell
        self.key(Qt.Key.Key_Escape)
        until(lambda: shell.section == "overview", what="the overview")

    def to_instruments(self) -> None:
        """Key 1: back on the Instruments from the overview (Stay in the leave sheet stays there)."""
        shell = self.shown.bridges.shell
        self.key(Qt.Key.Key_1)
        until(lambda: shell.section == "instruments", what="the Instruments")


Make = Callable[..., InstrumentsScreen]


def texts(handles: list[Handle]) -> list[str]:
    """The `text` of each handle."""
    return [h.property("text") for h in handles]


def ready(make: Make, view: Any = None, **kwargs: Any) -> InstrumentsScreen:
    """A screen on `view` (the ready instruments when None), once the instruments are open and settled."""
    screen = make(view if view is not None else instruments_fake.view(), **kwargs)
    until(lambda: screen.instruments.active, what="the instruments")
    screen.shown.settle()
    return screen


def searches(screen: InstrumentsScreen) -> int:
    """How many searches the fake instruments were asked for."""
    return len([c for c in screen.live.calls if c[0] == "search"])


def open_add(screen: InstrumentsScreen) -> Handle:
    """Open the add-instrument sheet by its shortcut."""
    screen.ctrl(Qt.Key.Key_I)
    return screen.open_at("popups.addSheet")


@pytest.fixture
def instruments_screen(
    start_app: Callable[..., ShownApp], tmp_path: Path
) -> Callable[..., InstrumentsScreen]:
    def make(
        view: Any = None,
        simulated: bool = True,
        setup: Any = None,
        project: str = "g",
        person: str = "Anna Rossi",
        clock: Any = None,
    ) -> InstrumentsScreen:
        fake = FakeFactory()
        first = view if view is not None else instruments_fake.view()

        def prepare(live: FakeLive) -> None:
            live.current = first
            if setup is not None:
                setup(live)

        fake.setup = prepare
        shown = start_app(context=make_context(tmp_path, fake, simulated, clock))
        enter(shown, project, person)
        screen = InstrumentsScreen(shown, fake)
        screen.wait(
            lambda: screen.handle("").property("visible"),
            "the instruments screen",
            timeout=30_000,
        )
        return screen

    return make
