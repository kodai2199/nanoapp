"""The bench screen: the app in a project, on a fake live bench, with the bench's cards, limits
and status line found by handle. The mechanics are `tests/harness/screen.py`'s."""

from __future__ import annotations

from dataclasses import replace
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import Qt

from tools.fakes import bench as bench_fake
from nanoapp.bridges import AppContext
from nanoapp_core.names import SystemFolders
from nanoapp_core.settings import AppSettings
from tests.bridges_support import FakeFactory, until
from tools.fakes.bench import FakeLive
from tests.conftest import ShownApp
from tests.harness.items import Handle, position
from tests.harness.screen import Screen
from tests.bridges_support import make_user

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
        folder = known[0].folder.name if known else make_user(bridges, person)
        assert bridges.shell.chooseUser(folder)
    user = data_folder.user(bridges.shell.user)
    made = data_folder.project_folder(user, name)
    bridges.projects.refresh()
    assert bridges.shell.chooseProject(made.relative_to(user.folder).as_posix())
    assert bridges.shell.setSection("bench")  # a project opens on its overview
    until(lambda: bridges.bench.active or bridges.bench.opening, what="the bench")
    shown.settle()


class BenchScreen(Screen):
    """The app in a project, on a fake live bench; `live` is the bench the screen shows."""

    root_name = "benchScreen"

    def __init__(self, shown: ShownApp, fake: FakeFactory) -> None:
        super().__init__(shown)
        self.fake = fake

    @property
    def live(self) -> FakeLive:
        return self.fake.live

    @property
    def bench(self) -> Any:
        return self.shown.bridges.bench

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
        self.settle()
        if until_ is not None:
            self.wait(until_, what, timeout=30_000)

    def card(self, role: str) -> Handle:
        """The role card titled `role`; it may still be on its way, so wait."""
        card = self.handle("roles.roleCards").where(title=role)
        self.wait(card.exists, f"no card {role!r}", timeout=30_000)
        return card

    def instrument(self, name: str) -> Handle:
        """The instrument card called `name`; it may still be on its way, so wait."""
        card = self.handle("instruments.cards").where(name=name)
        self.wait(card.exists, f"no card {name!r}", timeout=30_000)
        return card

    def limits(self, role: str) -> list[Handle]:
        """The limit fields of the role's card (or list members), left to right."""
        return [h for h in self.each("limitField") if h.property("role") == role]

    # The parts a test reads on every card, list member and instrument row at once: the
    # names are the properties the QML declares, the same on a card and on a member.
    def _holders(self) -> list[Handle]:
        found = self.handle("roles.roleCards").all()
        for block in self.handle("roles.listBlocks").all():
            found += block.part("members").all()
        return found

    def each(self, part: str) -> list[Handle]:
        """The shown `part` of every role card and list member that has it, top to bottom;
        `limitField` is the delegates of the `limits` view (`limitRow` on a member)."""
        found = []
        for holder in self._holders():
            if part == "limitField":
                view = holder.part("limits")
                if not view.exists():
                    view = holder.part("limitRow")
                found += [h for h in view.all() if h.shown()]
            elif holder.part(part).shown():
                found.append(holder.part(part))
        return sorted(found, key=lambda h: position(h.item()))

    def shown_in(self, view: str) -> list[Handle]:
        """The shown delegates of the view at `view` (see `Screen.handle`), in model order."""
        return [h for h in self.handle(view).all() if h.shown()]

    def in_run_lines(self) -> list[Handle]:
        """The "in a run" badge of every shown role card and list block."""
        found = []
        for view in ("roles.roleCards", "roles.listBlocks"):
            found += [h.part("badgeTag") for h in self.shown_in(view)]
        return [h for h in found if h.shown()]

    def row_parts(self, part: str) -> list[Handle]:
        """The shown `part` of every channel row (`nameLabel`, `kindsLabel`, `roleLabel`,
        `readingLabel`, `readingTip`, `zeroKept`), top to bottom."""
        return [h.part(part) for h in self.rows() if h.part(part).shown()]

    def instrument_cards(self) -> list[Handle]:
        return [h for h in self.handle("instruments.cards").all() if h.shown()]

    def list_block(self) -> Handle:
        """The one shown list block (a role that takes a list of channels)."""
        (block,) = self.shown_in("roles.listBlocks")
        return block

    def block_parts(self, part: str) -> list[Handle]:
        """The shown `part` of each list block (`usedBy`, `shortLine`, `emptyLine`)."""
        return [
            h.part(part)
            for h in self.shown_in("roles.listBlocks")
            if h.part(part).shown()
        ]

    def shown_at(self, path: str) -> list[Handle]:
        """The handle at `path` when it is shown, else nothing: for a line that comes
        and goes (the message, the roles' need)."""
        found = self.handle(path)
        return [found] if found.shown() else []

    def row_readings(self, kept: bool) -> list[Handle]:
        """The shown reading line of each channel row that does (`kept`) or does not
        hold a kept value."""
        return self._reading_lines(self.rows(), "readingLabel", kept)

    def member_readings(self, kept: bool) -> list[Handle]:
        """The same for each list member's reading."""
        members = [h for h in self._holders() if h.part("memberReading").exists()]
        return self._reading_lines(members, "memberReading", kept)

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
        """Esc from the Bench: the project's overview, from where Esc leaves the project."""
        shell = self.shown.bridges.shell
        self.key(Qt.Key.Key_Escape)
        until(lambda: shell.section == "overview", what="the overview")

    def to_bench(self) -> None:
        """Key 1: back on the Bench from the overview (Stay in the leave sheet stays there)."""
        shell = self.shown.bridges.shell
        self.key(Qt.Key.Key_1)
        until(lambda: shell.section == "bench", what="the Bench")


Make = Callable[..., BenchScreen]


def texts(handles: list[Handle]) -> list[str]:
    """The `text` of each handle."""
    return [h.property("text") for h in handles]


def ready(make: Make, view: Any = None, **kwargs: Any) -> BenchScreen:
    """A screen on `view` (the ready bench when None), once the bench is open and settled."""
    screen = make(view if view is not None else bench_fake.view(), **kwargs)
    until(lambda: screen.bench.active, what="the bench")
    screen.shown.settle()
    return screen


def searches(screen: BenchScreen) -> int:
    """How many searches the fake bench was asked for."""
    return len([c for c in screen.live.calls if c[0] == "search"])


def open_add(screen: BenchScreen) -> Handle:
    """Open the add-instrument sheet by its shortcut."""
    screen.ctrl(Qt.Key.Key_I)
    return screen.open_at("popups.addSheet")


@pytest.fixture
def bench_screen(
    start_app: Callable[..., ShownApp], tmp_path: Path
) -> Callable[..., BenchScreen]:
    def make(
        view: Any = None,
        simulated: bool = True,
        setup: Any = None,
        project: str = "g",
        person: str = "Anna Rossi",
        clock: Any = None,
    ) -> BenchScreen:
        fake = FakeFactory()
        first = view if view is not None else bench_fake.view()

        def prepare(live: FakeLive) -> None:
            live.current = first
            if setup is not None:
                setup(live)

        fake.setup = prepare
        shown = start_app(context=make_context(tmp_path, fake, simulated, clock))
        enter(shown, project, person)
        screen = BenchScreen(shown, fake)
        screen.wait(
            lambda: screen.handle("").property("visible"),
            "the bench screen",
            timeout=30_000,
        )
        return screen

    return make
