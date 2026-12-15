"""Walk test for the user guide: a newcomer who knows only the guide's "Using nanoapp"
pages does the example flow in the real window (off screen), by mouse and keys, finding
controls by the visible words the guide quotes. Real workers on the simulated source
meter; the data and settings folders are temporary."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt

from tests.bridges_support import gone, worker_token  # noqa: F401
from tests.harness.items import walk
from tests.screens.test_bench_screen_flow import SLOW, Flow, Start, fresh_context

pytest_plugins = ("tests.bridges_support",)


def on_a_role_card(item: Any) -> bool:
    """The item sits in a role's card. The instrument's channel rows name the role that holds a
    channel too (a tag), but that is not the card the guide says to look at."""
    while item is not None:
        if item.property("objectName") == "channelCard":
            return True
        item = item.parentItem()
    return False


class Walker(Flow):
    """A person at the window: sees texts, clicks them, types."""

    def seen_texts(self) -> list[str]:
        found: list[str] = []
        for item in walk(self.root(), "the visible texts"):
            if item.isVisible() and item.width() > 0:
                text = item.property("text")
                if isinstance(text, str) and text.strip():
                    found.append(text)
        return found

    def sees(self, text: str) -> bool:
        return any(text in seen for seen in self.seen_texts())

    def see(self, text: str, what: str = "", timeout: int = 60_000) -> None:
        self.wait(lambda: self.sees(text), what or f"{text!r} on screen", timeout)

    def press(self, text: str) -> None:
        """Click the visible item whose text is exactly `text`."""
        self.see(text)
        self.click_text(text)

    def focus_prop(self, prop: str) -> Any:
        item = self.shown.focus_item()
        return None if item is None else item.property(prop)

    def items_with(self, text: str) -> list[Any]:
        """Visible items with this exact text, left to right within rows, top to bottom."""
        from PySide6.QtCore import QPointF

        found = [
            i
            for i in walk(self.root(), f"items {text!r}")
            if i.isVisible() and i.width() > 0 and i.property("text") == text
        ]

        def at(i: Any) -> tuple[float, float]:
            p = i.mapToScene(QPointF(0, 0))
            return (round(p.y() / 20), p.x())

        return sorted(found, key=at)

    def below(self, role: str, text: str) -> Any:
        """The item `text` nearest under the card titled `role` (same column)."""
        from PySide6.QtCore import QPointF

        (title,) = [t for t in self.items_with(role) if on_a_role_card(t)][:1]
        top = title.mapToScene(QPointF(0, 0))
        best = None
        for item in self.items_with(text):
            at = item.mapToScene(QPointF(0, 0))
            near = -40 < at.x() - top.x() < 380 and at.y() > top.y()
            if near and (best is None or at.y() < best[0]):
                best = (at.y(), item)
        assert best is not None, f"no {text!r} under the card {role!r}"
        return best[1]

    def pick_channel(self, role: str, choice: str) -> None:
        """Open the Channel list (the box that says None) of `role`; choose `choice`."""
        self.wait(
            lambda: self.items_with(role) and self.items_with("None"), "the role card"
        )
        it = self.below(role, "None")
        # the box around the word None is the list; click the word, as a person would
        self.shown.click(it)
        self.see(choice, f"the entry {choice!r}")
        self.shown.click(self.items_with(choice)[-1])
        self.wait(lambda: self.sees(choice.split(" · ", 1)[1]), "the choice shown")

    def set_limit(self, role: str, field: str, value: str) -> None:
        """Click the box under the label `field` on the card of `role`, type, press Enter."""
        label = self.below(role, field)
        from PySide6.QtCore import QPointF

        top = label.mapToScene(QPointF(0, 0))
        best = None
        # an empty box shows a dash, or the default its kind uses (the maximum voltage: 200 V)
        for item in self.items_with("–") + self.items_with("200 V"):
            at = item.mapToScene(QPointF(0, 0))
            if 0 < at.y() - top.y() < 60 and abs(at.x() - top.x()) < 40:
                best = item
        assert best is not None, f"no box under {field!r} of {role!r}"
        self.shown.click(best)
        self.type_over(value)
        self.key(Qt.Key.Key_Return)

    def dump(self) -> str:
        return " | ".join(self.seen_texts())


def test_the_guide_walk(
    start_app: Start,
    tmp_path: Path,
    worker_token: str,  # noqa: F811
) -> None:
    assert os.environ.get("NANOAPP_REQUIRE_DRAW") == "1"
    seen: set[int] = set()
    shown = start_app(context=fresh_context(tmp_path))
    me = Walker(shown, seen)
    try:
        # Choose or make a user: "Press New user, or press Ctrl U."
        me.press("New user")
        me.see("Create", "the Create button")
        me.shown.settle()
        me.wait(
            lambda: me.focus_prop("placeholderText") is not None,
            "the cursor in Name",
            30_000,
        )
        # "Type your name in Name."
        shown.type("Anna Rossi")
        me.press("Create")
        me.wait(lambda: shown.bridges.shell.user != "", "the user chosen")
        me.wait(lambda: not me.sees("Create"), "the dialog closed")
        # Make a project: "Press New project, or press Ctrl N."
        me.press("New project")
        me.see("Create", "the Create button")
        me.wait(
            lambda: me.focus_prop("placeholderText") is not None,
            "the cursor in Name",
            30_000,
        )
        shown.type("Transfer curves")
        me.press("Create")
        me.wait(lambda: not me.sees("Create"), "the dialog closed")
        # Open project: "Click the project's card".
        me.press("Transfer curves")
        me.wait(lambda: bool(shown.bridges.shell.project), "the project open")
        # It opens on its overview: "press Bench in the side bar, or press 1."
        me.wait(lambda: shown.bridges.shell.section == "overview", "the overview")
        me.press("Bench")
        me.wait(lambda: shown.bridges.shell.section == "bench", "the Bench")
        # Turn on simulated instruments: "press Show simulated instruments on empty bench".
        me.press("Show simulated instruments")
        me.wait(
            lambda: (
                me.sees("Add instrument") and not me.sees("Show simulated instruments")
            ),
            "the switch on",
        )
        # Add an instrument: "Press Add instrument (Ctrl I)."
        me.press("Add instrument")
        me.see("Found")
        # "Each instrument it finds appears under Found... SIM::1 and SIM::2. Choose one."
        me.see("SIM::1", "the found meter SIM::1", 30_000)
        me.press("SIM::1")
        me.wait(lambda: me.focus_prop("text") is not None or True, "settled")
        me.press("Add")
        me.wait(lambda: not me.sees("Cancel"), "the sheet gone")
        me.wait(
            lambda: me.sees("Not connected") or me.sees("Connected"),
            "the instrument card",
        )
        # Give roles channels: "set gate smu1 · channel a and drain smu1 · channel b".
        me.pick_channel("gate", "smu1 · channel a · Simulated")
        me.pick_channel("drain", "smu1 · channel b · Simulated")
        me.see("Connected", "the instrument Connected", 60_000)
        # Set safety limits (the guide's table).
        for role, limits in (
            ("gate", ("25", "1", "0.01")),
            ("drain", ("1", "0.1", "0.01")),
        ):
            for field, value in zip(
                ("Maximum voltage", "Largest jump", "Wait between steps"), limits
            ):
                me.set_limit(role, field, value)
        me.wait(lambda: me.sees("Limits set"), "Limits set")
        # Choose experiment: "Press Experiments in the side bar, or press 2."
        me.press("Experiments")
        me.see("Transfer curve", "the Transfer curve card")
        me.shown.settle()
        me.wait(
            lambda: me.sees("Ready") or me.sees("Prepare"), "the card state", 60_000
        )
        me.press("Transfer curve")
        me.see("Start", "the Start button")
        me.see("Ready to configure", "the tag Ready to configure", 60_000)
        # (the form is checked for a moment first: Start does nothing until then)
        me.wait(lambda: shown.bridges.run.canStart, "the Start button live", 30_000)
        me.press("Start")
        me.wait(lambda: bool(me.items_with("Done")), "the run Done", SLOW)
        me.wait(lambda: not me.sees("Exporting…"), "the page quiet", 60_000)
        # After a run: "Export as… (Ctrl E): writes the data as Export CSV, ..."
        me.press("Export as…")
        me.see("Export as CSV", "the entry Export as CSV")
        me.press("Export as CSV")
        me.wait(lambda: me.sees("Exported"), "the message Exported:", 60_000)
        shown_name = [t for t in me.seen_texts() if "_transfer-curve_" in t][0]
        # "Data folder shows the path": read it in Settings ("Press Settings in the side bar").
        me.press("Settings")
        me.press("Data folder")  # Settings is in sections now: the path is on this page
        me.wait(
            lambda: any(t.startswith(str(tmp_path)) for t in me.seen_texts()),
            "the path",
        )
        paths = [t for t in me.seen_texts() if t.startswith(str(tmp_path))]
        me.press("Close")
        me.wait(lambda: not me.sees("Data folder"), "Settings closed")
        data = Path(paths[0])
        found = sorted(data.glob("**/exports/*"))
        csvs = [f for f in found if f.name == "points.csv"]
        assert csvs, "no points.csv under the data folder"
        assert [f.name for f in found if f.suffix == ".csv"] == [
            "points (2).csv",
            "points.csv",
        ]
        run_folder = csvs[0].parent.parent
        assert run_folder.name.split("_", 2)[2] == shown_name.split("_", 2)[2]
        assert (
            csvs[0].stat().st_size > 0
            and len(csvs[0].read_text(encoding="utf-8-sig").splitlines()) == 402
        )
        # "To go back to the projects, press Overview, then All projects."
        me.press("Overview")
        me.wait(lambda: shown.bridges.shell.section == "overview", "the overview")
        me.press("All projects")
        me.wait(lambda: not shown.bridges.shell.project, "back to the projects", 60_000)
    finally:
        if shown.bridges.shell.project:
            me.key(Qt.Key.Key_Escape)
            me.wait(lambda: not shown.bridges.shell.project, "back to the projects")
        me.track()
        assert gone(sorted(seen))
        shown.running.close()
