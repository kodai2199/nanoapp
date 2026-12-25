"""F24, the milestone's acceptance test: the whole example flow by keys only, on the real
simulated source meter and the first-party `plugins/fet-sweeps` (M6 step 10, part A).

Start screen, user, project, instruments ready, section Experiments, open Transfer curve, type its
values, Ctrl+Enter, Done, the run's folder, section Runs, leave. No bridge slot is called by
the test and no mouse is used. Workers are real processes: waits are on properties."""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt

from tests.bridges_support import gone, worker_token  # noqa: F401
from tests.conftest import ShownApp
from tests.harness.items import items_named
from tests.screens.test_instruments_screen_flow import SLOW, Flow, Start, fresh_context

pytest_plugins = ("tests.bridges_support",)

POINTS = 5  # 0 to 2 V in 0.5 V steps


class Whole(Flow):
    """The instruments' driver of the M5 test, with the Experiments pages added."""

    @property
    def run(self) -> Any:
        return self.bridges.run

    def named(self, name: str) -> list[Any]:
        return items_named(self.root(), name, where=lambda i: i.width() > 0)

    def prop(self, name: str, prop: str) -> Any:
        found = self.named(name)
        return found[0].property(prop) if found else None

    def text(self, name: str) -> str:
        return str(self.prop(name, "text"))

    def tab_name(self, name: str) -> None:
        trail: list[str] = []
        for _ in range(80):
            if self.shown.focus_name() == name:
                return
            self.key(Qt.Key.Key_Tab)
            trail.append(self.shown.focus_name())
        raise AssertionError(f"Tab never reached {name}; focus {trail}")

    def type_fields(self, *texts: str) -> None:
        """Type each text over the next field. The headings are Tab stops too, so
        Tab alone would land on a heading's button."""
        for text in texts:
            self.tab_name("parameterInput")
            self.type_over(text)
            self.key(Qt.Key.Key_Tab)

    def open_transfer_curve(self) -> None:
        # Ctrl+2 changes the section from wherever the focus is.
        self.ctrl(Qt.Key.Key_2)
        self.wait(lambda: self.bridges.shell.section == "experiments", "Experiments")
        self.wait(lambda: self.focus_in("experimentGrid"), "the focus on the list")
        for _ in range(20):
            if "Transfer curve" in self.text("mainButton"):
                break
            before = self.text("mainButton")
            self.key(Qt.Key.Key_Right)
            if self.text("mainButton") == before:  # the end of a row: the next row
                self.key(Qt.Key.Key_Down)
        assert "Transfer curve" in self.text("mainButton")
        self.key(Qt.Key.Key_Return)
        self.wait(
            lambda: self.run.experiment.get("name") == "Transfer curve", "the page"
        )
        self.wait(lambda: self.prop("experimentPage", "visible"), "the page shows")
        self.wait(lambda: self.run.canStart, "the form checked")
        self.confirm_connections()

    def confirm_connections(self) -> None:
        """Press Confirm connections by keys when the page asks for it: Start is off until then."""
        asked = lambda: [  # noqa: E731
            i for i in self.named("confirmConnectionsButton") if i.isVisible()
        ]
        if asked():
            self.tab_name("confirmConnectionsButton")
            self.key(Qt.Key.Key_Return)
            self.wait(lambda: not asked(), "the connections confirmed")


def check_csv(path: Path) -> None:
    """The header has the VDS column, every point has its row, VDS holds what was typed."""
    with path.open(newline="", encoding="utf-8-sig") as handle:
        rows = list(csv.reader(handle))
    assert "vds [V]" in rows[0]
    assert len(rows) - 1 == POINTS
    assert {row[rows[0].index("vds [V]")] for row in rows[1:]} == {"0.2"}


def drive(start_app: Start, tmp_path: Path) -> None:
    """The flow to a finished run and its exports, Ctrl+E for a second CSV, then section Runs.
    Always leaves the project by keys."""
    seen: set[int] = set()
    shown: ShownApp = start_app(context=fresh_context(tmp_path))
    flow = Whole(shown, seen)
    try:
        flow.new_user_and_project(keys=True)
        flow.open_project(keys=True)
        flow.turn_on_simulated(keys=True)
        flow.add_instrument(keys=True)
        flow.wire()
        flow.wait(lambda: flow.instruments.ready, "the instruments ready", SLOW)
        assert shown.find("instrumentsStatus").property("text").startswith("Ready")
        flow.track()
        flow.open_transfer_curve()
        flow.wait(lambda: flow.prop("startButton", "enabled"), "Start allowed")
        # the plot is named from the plugin's column labels, in the app's language
        (chooser,) = flow.named("plotChooser")
        titles = [str(e["text"]) for e in chooser.property("model").toVariant()]
        assert (
            len(titles) == 3 and titles[0] == "i_ds against V_g"
        )  # the chooser draws its subscripts
        labels = [str(i.property("text")) for i in flow.named("parameterLabel")]
        assert labels[:5] == [  # the plugin's labels, in English
            "Drain voltage V<sub>ds</sub>",  # drawn rich
            "Settling time",
            "Gate from",
            "Gate to",
            "Gate step",
        ]
        # VDS, the settling time, over the Sweep back switch, then the gate's three
        flow.type_fields("0.2", "0")
        flow.tab_name("parameterInput")
        flow.key(Qt.Key.Key_Tab)
        flow.type_fields("0", "2", "0.5")
        flow.wait(lambda: flow.run.canStart, "the new values checked")
        assert flow.run.values["vds"] == "0.2"
        flow.ctrl(Qt.Key.Key_Return)
        flow.wait(
            lambda: (
                flow.run.view["state"] == "done" and flow.text("stateTag") == "Done"
            ),
            "Done",
            SLOW,
        )
        flow.wait(lambda: not flow.run.view["busy"], "the run over")
        assert flow.run.view["points"] == POINTS
        flow.wait(lambda: flow.text("verdict") == "Done", "the result said")
        folder = Path(flow.run.view["folder"])
        flow.track()

        # The user's defaults (CSV and PNG after a run) have written the files already; the page
        # says so a little after Done (the first picture of a fresh matplotlib is slow).
        flow.wait(
            lambda: "saved as CSV and PNG" in flow.text("detail"),
            "the automatic export told",
            SLOW,
        )
        exports = folder / "exports"
        assert sorted(p.name for p in exports.iterdir()) == [  # one picture per plot
            "points.csv",
            "vg-ids (2).png",
            "vg-ids.png",
            "vg-ig.png",
        ]
        check_csv(exports / "points.csv")

        # Ctrl+E opens the menu, its first entry is CSV: a second file.
        flow.ctrl(Qt.Key.Key_E)
        flow.wait(
            lambda: shown.find("pageExportMenu").property("opened"),
            "the export menu",
        )
        flow.key(Qt.Key.Key_Return)
        flow.wait(
            lambda: (exports / "points (2).csv").exists(),
            "the second CSV file",
            20_000,
        )
        check_csv(exports / "points (2).csv")

        # Section Runs: the run is there, with its experiment.
        flow.key(Qt.Key.Key_3)
        flow.wait(lambda: shown.bridges.shell.section == "runs", "the Runs section")
        flow.wait(lambda: len(flow.named("runRow")) == 1, "the run in Runs")
        assert "Transfer curve" in flow.text("experiment")

    finally:
        if shown.bridges.shell.project:
            flow.leave(keys=True)
        flow.track()
    assert seen, "the instruments reported no worker"
    assert gone(sorted(seen)), f"workers left: {sorted(seen)}"
    assert shown.warnings == []
    shown.running.close()


def test_the_whole_flow_by_keys_on_the_simulated_source_meter(
    start_app: Start,
    tmp_path: Path,
    worker_token: str,  # noqa: F811
) -> None:
    drive(start_app, tmp_path)
