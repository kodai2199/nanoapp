"""Helpers for the tests of the Experiments section (M6 step 9, part A): the app's window, off-screen, on
a fake control that offers the experiments a test chooses (`tools.fakes.run`), and a set of instruments that is ready.

`experiments_screen(offers, last=...)` makes the user and the project, writes one run of the experiment
named `last` (the list's "last used"), starts the app, opens the project and shows the section. What the
bridges were asked is read from Python-side seams, never by patching a slot: `opened` (the
`Experiments.on_open` hook), `builds` (the plugins whose environment was asked for; a build waits on
`release` or on being cancelled) and the control's recorded calls. Items are found by `Screen`
(see `tests/harness/screen.py`): handles, never a wrapper held across an event-loop turn.
"""

from __future__ import annotations

import html
import re
import threading
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from tools.fakes import instruments as instruments_fake
from tools.fakes import run as run_fake
from nanoapp.bridges import experiments as experiments_module
from nanoapp_core.environments import EnvironmentProblem
from nanoapp_core.experiments import Offer
from nanoapp_core import wiring
from nanoapp_core.wiring import Candidate
from nanoapp_sdk.problem import Problem

from nanoapp_core.datafolder import DataFolder
from tests.harness.instruments import InstrumentsScreen, enter, make_context
from tests.bridges_support import FakeFactory, until
from tools.fakes.instruments import FakeLive
from tests.conftest import ShownApp
from tests.harness.items import Handle, in_rows
from tests.runs_support import quick_run

pytest_plugins = ("tests.bridges_support",)

__all__ = ["ExperimentsScreen", "blocked", "experiments_screen", "offer"]

PERSON = "Anna Rossi"
PROJECT = "g"


def offer(
    name: str,
    *,
    plugin: str | None = None,
    version: str = "0.3.1",
    blockers: tuple[Problem, ...] = (),
    roles: tuple[tuple[str, str], ...] = (
        ("gate", "SourceMeter"),
        ("drain", "SourceMeter"),
    ),
    problem: Problem | None = None,
) -> Offer:
    """An offer the control could make: the plugin's name is `name`'s slug."""
    slug = plugin or name.lower().replace(" ", "-")
    return Offer(
        ref=f"{slug}:{slug}:{slug}",
        name=name,
        plugin=slug,
        version=version,
        folder=Path("/plugins") / slug,
        roles=roles,
        parameters=(),
        columns={},
        plots=(),
        in_name=(),
        blockers=blockers,
        problem=problem,
    )


def blocked(
    code: str, facts: dict[str, Any] | None = None, *, name: str | None = None
) -> Offer:
    """An offer whose only blocker is the problem `code` with `facts`."""
    return offer(name or f"Blocked by {code}", blockers=(Problem(code, facts or {}),))


class ExperimentsScreen(InstrumentsScreen):
    """The app in a project, on the Experiments section."""

    root_name = "experimentsScreen"

    def __init__(
        self,
        shown: ShownApp,
        fake: FakeFactory,
        seams: run_fake.Seams,
        offers: tuple[Offer, ...],
        opened: list[str],
        builds: list[str],
        release: threading.Event,
    ) -> None:
        super().__init__(shown, fake)
        self.seams = seams
        self.offers = offers
        self.opened = opened
        self.builds = builds
        self.release = release

    @property
    def experiments(self) -> Any:
        return self.shown.bridges.experiments

    def reads(self) -> int:
        """How many times the control was asked for the offers."""
        return len([c for c in self.seams.controls[-1].calls if c[0] == "offers"])

    def offer_now(self, offers: tuple[Offer, ...]) -> None:
        """The control offers `offers` from the next read on."""
        self.seams.scene = replace(self.seams.scene, offers=offers)
        for control in self.seams.controls:
            control.scene = self.seams.scene

    def card(self, index: int) -> Handle:
        """The `index`-th card of the grid (a delegate of its repeater)."""
        return self.handle("grid.cards").at(index)

    def cards(self) -> int:
        """How many cards the list shows now (none while another page covers it)."""
        grid = self.handle("grid")
        return grid.count() if grid.shown() else 0

    def card_texts(self, part: str, prop: str = "text") -> list[str]:
        """What `part` of each card says, card by card (a card where it is hidden has none)."""
        found = [self.card(i).part(part) for i in range(self.cards())]
        return [str(h.property(prop)) for h in found if h.shown()]

    def texts(self, name: str, prop: str = "text") -> list[str]:
        """What the visible items called `name` say (the page's lines, by name)."""
        return [str(h.property(prop)) for h in self.items(name)]

    def reading_lines(self) -> list[Handle]:
        """The Live section's readings, one label per role (the roles' groups are set apart)."""
        return in_rows(self.items("liveReading"))

    def reading_rows(self) -> list[str]:
        """The readings, role by role (the numbers in `<b>`)."""
        return [str(line.property("text")) for line in self.reading_lines()]

    def leg(self) -> str:
        """The leg line under the plot ("gate going up · leg 1 of 2"), "" when it is not shown."""
        return " ".join(self.texts("liveLeg"))

    def readings(self) -> list[str]:
        """What the readings line says, a channel by channel, read: "gate set 2.792 V · measured 1.00 nA"."""
        return [html.unescape(re.sub(r"</?b>", "", row)) for row in self.reading_rows()]

    def part(self, index: int, name: str) -> Handle:
        """The part `name` (a declared property: `nameLabel`, `actionButton`...) of card `index`."""
        return self.card(index).part(name)

    def says(self, index: int, name: str) -> str:
        """What part `name` of card `index` says; the part must be shown."""
        found = self.part(index, name)
        assert found.shown(), f"{name!r} of card {index} is not shown"
        return str(found.property("text"))

    def status(self, index: int) -> str:
        """The one status line of card `index`."""
        return self.says(index, "statusLine")

    def action(self, index: int) -> str:
        """The text of the way out on card `index` ("" when it has none)."""
        found = self.part(index, "actionButton")
        return str(found.property("text")) if found.shown() else ""

    def folder_links(self) -> list[Handle]:
        """The plugin folder links shown under the cards, left to right."""
        return [h for h in self.handle("folderLinks").all() if h.shown()]

    def current(self) -> int:
        return int(self.visible("grid").property("currentIndex"))

    def main_text(self) -> str:
        return str(self.visible("mainButton").property("text"))

    def to_list(self) -> None:
        """Take the focus into the list the way a person does: Tab from the side bar."""
        self.handle("grid").forceActiveFocus()
        self.settle()

    def columns(self) -> int:
        return int(self.visible("grid").property("columns"))

    def click(self, handle: Handle) -> None:
        """A left click on the item, on a drawn frame and scrolled into view (`ShownWindow.click`).
        The handle goes as it is: each use finds the item afresh."""
        self.shown.click(handle)

    def inside(self) -> bool:
        """The focus is on this screen."""
        return "experimentsScreen" in self.shown.focus_names()


Make = Callable[..., ExperimentsScreen]


@pytest.fixture
def experiments_screen(
    start_app: Callable[..., ShownApp],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Make:
    made: list[ExperimentsScreen] = []

    def make(
        offers: tuple[Offer, ...] | None = None,
        last: str = "",
        instruments: str = "ready",
        section: str | None = "experiments",
        size: tuple[int, int] | None = None,
        slow: bool = False,
        real_open: bool = False,
        state: str = "",
        saved_lists: bool = False,
    ) -> ExperimentsScreen:
        if state:  # one of the fake's states, as `run_fake.seams(state)` builds it
            scene = run_fake.STATES[state]()
            instruments = scene.instruments
        else:
            scene = run_fake.Scene(
                tuple(offers)
                if offers is not None
                else run_fake.STATES["list"]().offers,
                instruments=instruments,
            )
        seams = run_fake.Seams(state or "list", scene)
        data_folder = DataFolder(tmp_path / "data")
        user = data_folder.create_user(PERSON)
        project = data_folder.project_folder(user, PROJECT)
        if last:
            quick_run(project / "run000", experiment=last)
            # a project that ran has confirmed its connections: they are saved
            wired = {
                r.name: r.channel for r in instruments_fake.STATES[instruments]().roles
            }
            for offer in scene.offers:
                if table := {r: wired[r] for r, _ in offer.roles if wired.get(r)}:
                    path = data_folder.connections_path(user, PROJECT)
                    wiring.save(path, offer.ref, table)
        if (
            saved_lists
        ):  # the project saved each list role's channels: the form starts with them
            path = data_folder.connections_path(user, PROJECT)
            roles = instruments_fake.STATES[instruments]().roles
            for offer in scene.offers:
                table = wiring.load_connections(path).get(offer.ref, {})
                for role, _kind in offer.roles:
                    kept = [
                        r.channel
                        for r in roles
                        if r.role == role
                        and r.channel
                        and r.name.startswith(role + "[")
                    ]
                    if kept:
                        table[role] = kept
                if table:
                    wiring.save(path, offer.ref, table)

        builds: list[str] = []
        release = threading.Event()
        # the control answers `offers()` only when `release` is set (the list is "loading")
        if slow:
            original = run_fake.StillControl.offers

            def offers_late(self: Any, picks: Any = None) -> Any:
                release.wait(20)
                return original(self, picks)

            monkeypatch.setattr(run_fake.StillControl, "offers", offers_late)
        for folder in (tmp_path / "app" / "plugins", tmp_path / "cfg" / "plugins"):
            folder.mkdir(parents=True)

        def ensure(
            plugin: str,
            folder: Path,
            stop: threading.Event | None = None,
            progress: object = None,
        ) -> None:
            builds.append(plugin)
            while not release.is_set():
                if stop is not None and stop.is_set():
                    raise EnvironmentProblem(plugin, "cancelled", "cancelled")
                release.wait(0.01)

        monkeypatch.setattr(experiments_module.environments, "ensure", ensure)

        fake = FakeFactory()

        def prepare(live: FakeLive) -> None:
            live.current = instruments_fake.STATES[instruments]()
            # the channels that fit each kind: the ones the view's roles hold
            for role in live.current.roles:
                if role.channel and role.kind:
                    live.fits.setdefault(role.kind, []).append(
                        Candidate(role.channel, "", role.at_ends)
                    )

        fake.setup = prepare
        context = make_context(tmp_path, fake)
        context.app_root = tmp_path / "app"
        context.control_factory = seams.control_factory
        context.queue_factory = seams.queue_factory
        shown = start_app(context=context)
        if size is not None:
            shown.window.resize(*size)
            shown.wait_until(lambda: shown.window.width() == size[0], "the size")
        opened: list[str] = []
        screen = ExperimentsScreen(
            shown, fake, seams, tuple(scene.offers), opened, builds, release
        )
        enter(shown, PROJECT, PERSON)
        screen.wait_shown("instrumentsScreen", "the instruments screen")
        run_fake.used_before(context, shown.bridges.shell, scene.offers, fake.live.fits)
        experiments = shown.bridges.experiments
        previous = (
            experiments.on_open
        )  # the Run bridge's: kept only when a page is wanted
        experiments.on_open = lambda found: (
            opened.append(found.ref),
            previous(found) if real_open and previous else None,
        )
        if not slow:
            until(
                lambda: (
                    not experiments.loading
                    and len(experiments.offers) == len(scene.offers)
                ),
                what="the offers",
            )
        if section is not None:
            screen.open_section(section)
        screen.settle()
        made.append(screen)
        return screen

    yield make
    for screen in made:  # a build still waiting must end before the app is closed
        screen.release.set()
