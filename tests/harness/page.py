"""Helpers for the page of an experiment before a run (M6 step 9, part B): an offer with one parameter of
every kind, opening it through the bridge and reading the page's items by name. Built on
`tests/harness/experiments.py` (the fake control, the live instruments, the plugin folders)."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from PySide6.QtCore import QMetaObject, QPointF

from tools.fakes import run as run_fake
from nanoapp_core.experiments import Offer

from tests.bridges_support import until
from tests.harness.experiments import ExperimentsScreen, Make, offer
from tests.harness.items import Handle, address_of, in_rows
from tests.harness.screen import Screen
from nanoapp_sdk.problem import Problem

__all__ = [
    "FORM",
    "NAMES",
    "PageScreen",
    "form_offer",
    "go",
    "open_page",
    "open_run",
    "page",
    "queue_card",
    "ready_other",
]

PARAMETERS: tuple[dict[str, Any], ...] = (
    {"name": "vds", "label": "Drain voltage", "help": "Held while the gate sweeps", "type": "float",
     "unit": "V", "default": 0.1, "min": -1.0, "max": 1.0},
    {"name": "n", "label": "Repeats", "help": "", "type": "int", "default": 3},
    {"name": "mode", "label": "Mode", "help": "How the sweep goes", "type": "str",
     "choices": ["a", "b"], "default": "a"},
    {"name": "fast", "label": "Fast sweep", "help": "Skips the settle time", "type": "bool",
     "default": False},
    {"name": "tag", "label": "Tag", "help": "", "type": "str", "default": ""},
)  # fmt: skip
NAMES = tuple(p["name"] for p in PARAMETERS)


def form_offer(
    name: str = "Transfer curve",
    blockers: tuple[Problem, ...] = (),
    parameters: tuple[dict[str, Any], ...] = PARAMETERS,
    **more: Any,
) -> Offer:
    """An offer whose form has a number, an integer, a choice, a switch and a text."""
    base = offer(name, blockers=blockers)
    return replace(
        base, parameters=run_fake.specs(parameters), columns={"vg": "V", "ids": "A"}, plots=(("vg", "ids"),),
        in_name=("vds",), **more,
    )  # fmt: skip


FORM = form_offer()


class PageScreen(Screen):
    """A screen of the Experiments section, read as the page of one experiment."""

    root_name = "experimentPage"

    def __init__(
        self, screen: ExperimentsScreen, clock: list[float] | None = None
    ) -> None:
        super().__init__(screen.shown)
        self.screen = screen
        self._clock = clock if clock is not None else [1000.0]

    @property
    def run(self) -> Any:
        return self.screen.shown.bridges.run

    @property
    def clock(self) -> list[float]:
        """The bridge's clock, a list of one number the test moves (see `open_run`)."""
        return self._clock

    @property
    def calls(self) -> list[tuple[Any, ...]]:
        return self.screen.seams.controls[-1].calls

    def shows(self) -> bool:
        return len(self.items("experimentPage")) == 1

    def body(self) -> Handle:
        return self.one("experimentPage")

    def fields(self) -> list[Handle]:
        """Every parameter field of the card now, the loose ones first, then each heading's."""
        return card_fields(self, "paramsCard")

    def inputs(self) -> list[Handle]:
        """The shown inputs of the parameter fields, top to bottom, left to right."""
        return shown_in_order([f.part("input") for f in self.fields()])

    def input_focused(self) -> bool:
        """Whether the focus is on one of the parameter inputs."""
        item = self.shown.focus_item()
        return item is not None and any(
            h.address() == address_of(item) for h in self.inputs()
        )

    def role_parts(self, part: str) -> list[Handle]:
        """The shown `part` (`roleName`, `roleLimits`...) of each role of the instruments card."""
        found = [d.part(part) for d in self.handle("instrumentsCard.list").all()]
        return shown_in_order(found)

    def role_texts(self, part: str) -> list[str]:
        """What the shown `part` of each role says, top to bottom."""
        return [str(h.property("text")) for h in self.role_parts(part)]

    def parameter_parts(self, part: str) -> list[Handle]:
        """The shown `part` (`label`, `help`, `errorLine`...) of each field, in order."""
        found = [f.part(part) for f in self.fields()]
        if part == "errorLine":  # a text or number field draws its own as well
            found += [f.part("made.errorLine") for f in self.fields()]
        return shown_in_order(found)

    def parameter_texts(self, part: str) -> list[str]:
        """What the shown `part` of each field says, in order."""
        return [str(h.property("text")) for h in self.parameter_parts(part)]

    def text(self, name: str) -> str:
        return str(self.one(name).property("text"))

    def texts(self, name: str) -> list[str]:
        return self.screen.texts(name)

    def says(self, path: str) -> str:
        """What the shown item at `path` says."""
        return str(self.visible(path).property("text"))

    def texts_at(self, path: str) -> list[str]:
        """What the item at `path` says, `[]` when it is not shown (a line that comes and goes)."""
        return [str(found.property("text")) for found in self.present(path)]

    def roles(self) -> list[Handle]:
        """The instruments card's role rows now shown, top to bottom."""
        rows = self.handle("instrumentsCard.list").all()
        return [row for row in rows if row.exists() and row.shown()]

    def log_lines(self) -> list[Handle]:
        """The log card's line texts now drawn (a view draws only the lines on screen)."""
        rows = self.handle("logCard.view.list").all()
        found = [row.part("bodyLabel") for row in rows if row.exists()]
        return [line for line in found if line.shown()]

    def log_texts(self) -> list[str]:
        """What the log card's drawn lines say, top to bottom."""
        return [str(line.property("text")) for line in self.log_lines()]

    def fact_texts(self, part: str) -> list[str]:
        """What `part` of each fact line in the failure details says, top to bottom."""
        rows = self.handle("plotCard.factRows").all()
        found = [row.part(part) for row in rows if row.exists()]
        return [str(h.property("text")) for h in found if h.shown()]


def card_fields(screen: Screen, card: str) -> list[Handle]:
    """Every parameter field of the card at `card` (the page's `paramsCard`, a run's
    `view.parametersCard`): the loose ones first, then each heading's."""
    return fields_of(screen.handle(card))


def fields_of(card: Handle) -> list[Handle]:
    """Every parameter field of a parameters card handle: the loose ones, then each heading's."""
    found = card.part("looseFields").all()
    for heading in card.part("headingViews").all():
        found += heading.part("fields").all()
    return found


def shown_in_order(found: list[Handle]) -> list[Handle]:
    """The handles of `found` that are shown, top to bottom, left to right."""
    return in_rows([h for h in found if h.shown()])


def page(screen: ExperimentsScreen) -> PageScreen:
    return PageScreen(screen)


def open_page(
    screen: ExperimentsScreen, ref: str, *, confirm: bool = True
) -> PageScreen:
    """Open `ref` the way the list does and wait for the page to be up with its first check done.
    `confirm`: press Confirm connections when the page asks for it (Start stays off until then),
    as a person does before the run; `confirm=False` leaves the page as it opens."""
    screen.experiments.open(ref)
    screen.wait(
        lambda: screen.shown.bridges.run.experiment.get("ref") == ref,
        "the experiment open",
        timeout=30_000,
    )
    screen.wait(
        lambda: screen.shown.bridges.run.folderName != "",
        "the first check",
        timeout=30_000,
    )
    screen.wait(lambda: page(screen).shows(), "the page", timeout=30_000)
    screen.settle()
    found = page(screen)
    asked = found.present("form.confirmButton")
    if confirm and asked and asked[0].property("enabled"):
        screen.click(asked[0])
        screen.settle()
        # the click took the focus: the page puts it back where it opens (the first field)
        QMetaObject.invokeMethod(screen.shown.window, "focusMain")
        screen.settle()
    return found


def open_picked(
    screen: ExperimentsScreen, ref: str, role: str, channel: str
) -> PageScreen:
    """`open_page` of an experiment whose `role` nothing suggests: pick `channel`, confirm."""
    found = open_page(screen, ref, confirm=False)
    screen.shown.bridges.run.addPick(role, channel)
    screen.settle()
    screen.click(found.visible("form.confirmButton"))
    screen.settle()
    QMetaObject.invokeMethod(screen.shown.window, "focusMain")
    screen.settle()
    return found


def drawn(page_: PageScreen) -> bool:
    plots = page_.run.plots
    want = page_.screen.seams.scene.view.points

    def has(plot: Any) -> bool:  # a family's curves hold the points between them
        series = plot["series"]
        if series and all(c["value"] is not None or c["others"] for c in series):
            return sum(c["feed"].count for c in series) == want
        if plot["kind"] == "map":  # one cell for each point
            return plot["feed"].filled == want
        return plot["feed"].count == want

    return all(has(p) for p in plots)


def open_run(make: Make, state: str, **more: Any) -> PageScreen:
    """The page of the fake's state `state` (`running`, `paused`...), the run replayed: the page is open
    first (as a person opens it), then the control tells the bridges the run, its points and its log.
    The bridge's clock is a list of one number (`page.clock`) the test moves, then `page.run._tick()`."""
    screen = make(state=state, real_open=True, **more)
    clock = [1000.0]
    screen.shown.bridges.run.clock = lambda: clock[0]
    found = open_page(screen, screen.seams.scene.opened)
    found._clock = clock
    seen = screen.seams.scene.view.state
    screen.seams.replay()
    run = found.run
    screen.wait(
        lambda: run.view["state"] == seen, f"the run to say {seen}", timeout=30_000
    )
    screen.wait(
        lambda: run.log.rowCount() == len(screen.seams.scene.log),
        "the log",
        timeout=30_000,
    )
    screen.wait(lambda: drawn(found), "the points", timeout=30_000)
    # The page asks its plan in the background (after a debounce): its preview box grows the page when the
    # answer lands, so a test that measures the page waits for it first, as a person's eyes do.
    screen.wait(lambda: planned(found), "the page's plan", timeout=30_000)
    screen.settle()
    return found


def planned(page_: PageScreen) -> bool:
    """The plan the page asks has landed (or the page asks none)."""
    run = page_.screen.shown.bridges.run
    going = run.view[
        "busy"
    ]  # then the page shows the run's own plan, asked once it goes
    return bool(run.runPlan if going else run.plan) or not run._declares_plan()


def go(found: PageScreen, state: str) -> None:
    """The run changes to the fake's state `state` as the core would tell it (same run, same points)."""
    control = found.screen.seams.controls[-1]
    scene = run_fake.STATES[state]()
    view = scene.view
    # the core's check says what the end of a run lets through (no more run-active)
    control.scene = replace(control.scene, view=view, offers=scene.offers)
    control.on_change()
    until(
        lambda: found.run.view["state"] == view.state,
        what=f"the run to say {view.state}",
    )
    found.settle()


def ready_other(found: PageScreen) -> None:
    """While a run goes, the other experiment has a channel for each role: only the run is in its way
    (`Resistance over time` is otherwise blocked by a role without a channel)."""
    control = found.screen.seams.controls[-1]
    running = (Problem("run-active", {"experiment": "Transfer curve"}),)
    offers = tuple(
        replace(o, blockers=running) if o.ref == run_fake.RESISTANCE else o
        for o in control.scene.offers
    )
    control.scene = replace(control.scene, offers=offers)
    control.on_change()


def press(page: PageScreen, path: str) -> None:
    """Click a control of the one-column page: focus brings it into view, as Tab does."""
    page.screen.focus_on(page.visible(path))
    body = page.visible("body")

    def in_view() -> bool:
        rect = page.visible(path).rect_in(body)
        return rect.top() >= -1 and rect.bottom() <= body.height() + 1

    # the page reveals the focused item once, when focus moves; a layout that was still
    # growing then (a note line just added) leaves it short of the item: finish the scroll
    page.screen.shown.settle()
    if not in_view():
        reveal(page, page.visible(path))
    page.screen.shown.wait_until(in_view, f"{path} in view")
    page.screen.click(page.visible(path))


def reveal(page: PageScreen, item: Any) -> None:
    """Scroll the page so that `item` (a Handle or an item) is in the window: a click
    outside it goes nowhere (the queue card is far down the one column)."""
    body = page.visible("body").item()
    target = item.item() if hasattr(item, "item") else item
    top = target.mapToItem(body, QPointF(0, 0)).y()
    if top < 0 or top + target.height() > body.height():
        body.setProperty("contentY", max(0.0, body.property("contentY") + top - 40))
    page.screen.shown.settle()


def unfold(page: PageScreen) -> None:
    """Open the sections a run going has folded (read-only), by their Show buttons."""
    for name in ("connections", "setup"):
        section = page.handle(f"form.{name}")
        if section.property("folded") and not section.property("opened"):
            press(page, f"form.{name}.toggle")
            page.screen.shown.wait_until(
                lambda s=section: bool(s.property("opened")), f"{name} open"
            )


def queue_chips(screen: Any) -> list[Any]:
    """The title line's runs-queue chips (none while nothing waits and no run goes)."""
    return screen.items("queueChip")


def queue_cards(screen: Any) -> list[Any]:
    """The runs-queue cards in the window (the list's, while it is built)."""
    return screen.items("queueCard")


def queue_popup(screen: Any) -> Any:
    """The drop-down list of the runs queue."""
    return screen.find("queueList")


def foot_row(screen: Any) -> Any:
    """The settings row at the foot of the side bar."""
    return screen.find("settingsRow")


def queue_card(page_: PageScreen, part: str = "") -> Handle:
    """The runs queue's card (or its `part`) in the list the title-line chip opens: the list
    is opened as a person opens it, by a click on the chip, if it is not open."""
    found = queue_popup(page_.screen)
    if not found.property("opened"):
        chip = queue_chips(page_.screen)
        assert len(chip) == 1, "no chip: nothing waits and no run goes"
        for _ in range(3):  # the chip sits where the layout put it only once drawn
            page_.screen.shown.window.grabWindow()
            page_.screen.shown.settle()
        page_.screen.click(chip[0])
        until(lambda: bool(found.property("opened")), what="the queue list opened")
        page_.screen.shown.settle()
    return found.part("card" + (f".{part}" if part else ""))
