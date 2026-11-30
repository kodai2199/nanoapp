"""Helpers for the page of an experiment before a run (M6 step 9, part B): an offer with one parameter of
every kind, opening it through the bridge and reading the page's items by name. Built on
`tests/experiments_screen_support.py` (the fake control, the live bench, the plugin folders)."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from nanoapp_core.experiments import Blocker, Offer
from tests.experiments_screen_support import ExperimentsScreen, offer
from tests.item_walk import Handle, items_named

__all__ = ["FORM", "NAMES", "PageScreen", "form_offer", "open_page", "page"]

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
    blockers: tuple[Blocker, ...] = (),
    parameters: tuple[dict[str, Any], ...] = PARAMETERS,
    **more: Any,
) -> Offer:
    """An offer whose form has a number, an integer, a choice, a switch and a text."""
    base = offer(name, blockers=blockers)
    return replace(
        base, parameters=parameters, columns={"vg": "V", "ids": "A"}, plots=(("vg", "ids"),),
        in_name=("vds",), **more,
    )  # fmt: skip


FORM = form_offer()


class PageScreen:
    """A screen of the Experiments section, read as the page of one experiment."""

    def __init__(self, screen: ExperimentsScreen) -> None:
        self.screen = screen

    @property
    def run(self) -> Any:
        return self.screen.shown.bridges.run

    @property
    def calls(self) -> list[tuple[Any, ...]]:
        return self.screen.seams.controls[-1].calls

    def shows(self) -> bool:
        found = items_named(self.screen.root(), "experimentPage")
        return len(found) == 1

    def root(self) -> Handle:
        return self.screen.one("experimentPage")

    def inputs(self) -> list[Handle]:
        return self.screen.items("parameterInput")

    def text(self, name: str) -> str:
        return str(self.screen.one(name).property("text"))

    def texts(self, name: str) -> list[str]:
        return self.screen.texts(name)


def page(screen: ExperimentsScreen) -> PageScreen:
    return PageScreen(screen)


def open_page(screen: ExperimentsScreen, ref: str) -> PageScreen:
    """Open `ref` the way the list does and wait for the page to be up with its first check done."""
    shown = screen.shown
    screen.experiments.open(ref)
    shown.wait_until(
        lambda: shown.bridges.run.experiment.get("ref") == ref, "the experiment open"
    )
    shown.wait_until(lambda: shown.bridges.run.folderName != "", "the first check")
    shown.wait_until(lambda: page(screen).shows(), "the page")
    shown.settle()
    return page(screen)
