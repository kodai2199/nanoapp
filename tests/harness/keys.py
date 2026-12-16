"""The page of a real run, driven by keys alone (M6 step 9, part C): a `Screen` on the
Experiments section that reaches the page and the list by declared handles, waits with the
run's state in the failure message and moves focus by Tab. Used by the real-run tests,
which start a real worker and pass only through the bridges and the keys."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import Qt

from tests.harness.items import Handle, position
from tests.harness.screen import Screen

__all__ = ["Keys", "SLOW"]

SLOW = 120_000


class Keys(Screen):
    """The experiment page of a real run: handles by path, keys, waits (`SLOW` by default)."""

    root_name = "experimentPage"

    @property
    def bridges(self) -> Any:
        return self.shown.bridges

    @property
    def run(self) -> Any:
        return self.shown.bridges.run

    def wait(self, test: Callable[[], Any], what: str, timeout: int = SLOW) -> None:
        self.shown.wait_until(
            test,
            f"{what} (state {self.run.view['state']}; focus {self.shown.focus_names()})",
            timeout,
        )

    def confirm_connections(self) -> None:
        """Press Confirm connections by keys when the page asks for it: Start is off until then."""
        if self.present("form.confirmButton"):
            self.tab_to("form.confirmButton")
            self.key(Qt.Key.Key_Return)
            self.wait(lambda: not self.present("form.confirmButton"), "confirmed")

    def page_shown(self) -> bool:
        return self.handle("").shown()

    def said(self, path: str) -> str:
        """What the shown item `path` says ("" when it is not shown)."""
        return "".join(str(found.property("text")) for found in self.present(path))

    def reading(self, path: str, prop: str) -> Any:
        found = self.present(path)
        return found[0].property(prop) if found else None

    def focus_in(self, path: str) -> bool:
        return self.has_focus(path)

    def inputs(self) -> list[Handle]:
        """The parameter inputs now shown, top to bottom."""
        views = [self.handle("paramsCard.looseFields")]
        for heading in self.handle("paramsCard.headingViews").all():
            if heading.exists():
                views.append(heading.part("fields"))
        found = [
            row.part("input")
            for view in views
            if view.exists()
            for row in view.all()
            if row.exists()
        ]
        return sorted((h for h in found if h.shown()), key=lambda h: position(h.item()))

    def on_input(self) -> bool:
        return any(self.has_focus_on(h) for h in self.inputs())

    def has_focus_on(self, found: Handle) -> bool:
        item = self.shown.focus_item()
        return item is not None and found.contains(item)

    def tab_to(self, path: str) -> None:
        """Tab until the focus is on item `path`."""
        self._tab_until(lambda: self.has_focus(path), path)

    def tab_to_input(self) -> None:
        """Tab until the focus is on a parameter input."""
        self._tab_until(self.on_input, "a parameter input")

    def _tab_until(self, reached: Callable[[], bool], what: str) -> None:
        trail: list[str] = []
        for _ in range(60):
            if reached():
                return
            self.key(Qt.Key.Key_Tab)
            trail.append(self.shown.focus_name())
        raise AssertionError(f"Tab never reached {what}; focus {trail}")

    def type_over(self, text: str) -> None:
        self.ctrl(Qt.Key.Key_A)
        self.shown.type(text)

    def points(self) -> int:
        found = self.present("plotCard.runPlot")
        feed = found[0].property("feed") if found else None
        return int(feed.property("count")) if feed is not None else 0
