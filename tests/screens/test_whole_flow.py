"""F24, the milestone's acceptance test: the whole example flow by keys only, on the real
simulated source meter and the first-party `plugins/transfer-curve` (M6 step 10, part A).

Start screen, user, project, bench ready, section Experiments, open Transfer curve, type its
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
from tests.screens.test_bench_screen_flow import SLOW, Flow, Start, fresh_context

pytest_plugins = ("tests.bridges_support",)

POINTS = 5  # 0 to 2 V in 0.5 V steps


class Whole(Flow):
    """The bench's driver of the M5 test, with the Experiments pages added."""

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

    def open_transfer_curve(self) -> None:
        # A limit field has the focus and takes digits: a plain 2 stays in it (and is taken back),
        # Ctrl+2 changes the section from there.
        self.key(Qt.Key.Key_2)
        assert self.bridges.shell.section == "bench"
        self.key(Qt.Key.Key_Backspace)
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
        self.wait(
            lambda: any(o["canStart"] for o in self.bridges.experiments.offers),
            "the experiment startable (its environment built)",
            SLOW,
        )
        self.key(Qt.Key.Key_Return)
        self.wait(
            lambda: self.run.experiment.get("name") == "Transfer curve", "the page"
        )
        self.wait(lambda: self.prop("experimentPage", "visible"), "the page shows")
        self.wait(lambda: self.run.canStart, "the form checked")


def check_csv(path: Path) -> None:
    """The header has the VDS column, every point has its row, VDS holds what was typed."""
    with path.open(newline="", encoding="utf-8-sig") as handle:
        rows = list(csv.reader(handle))
    assert "vds [V]" in rows[0]
    assert len(rows) - 1 == POINTS
    assert {row[rows[0].index("vds [V]")] for row in rows[1:]} == {"0.2"}


def drive(start_app: Start, tmp_path: Path, again: bool) -> None:
    """The flow to a finished run and its exports; then, with `again`, Ctrl+E for a second CSV
    (and nothing more), else section Runs. Always leaves the project by keys."""
    seen: set[int] = set()
    shown: ShownApp = start_app(context=fresh_context(tmp_path))
    flow = Whole(shown, seen)
    try:
        flow.new_user_and_project(keys=True)
        flow.open_project(keys=True)
        flow.turn_on_simulated(keys=True)
        flow.add_instrument(keys=True)
        flow.bind("gate", keys=True)
        flow.bind("drain", keys=True)
        flow.set_limits("gate", keys=True)
        flow.set_limits("drain", keys=True)
        flow.wait(lambda: flow.bench.ready, "the bench ready", SLOW)
        assert shown.find("benchStatus").property("text").startswith("Ready")
        flow.track()
        flow.open_transfer_curve()
        flow.wait(
            lambda: flow.text("stateTag") == "Ready to configure",
            "Ready to configure",
        )
        # the plot is named from the plugin's column labels, in the app's language
        (chooser,) = flow.named("plotChooser")
        titles = [str(e["text"]) for e in chooser.property("model").toVariant()]
        assert len(titles) == 3 and titles[0] == "Ids against Vg"
        labels = [str(i.property("text")) for i in flow.named("parameterLabel")]
        assert labels[:4] == [  # the plugin's labels, in English
            "Drain voltage Vds",
            "Gate from",
            "Gate to",
            "Gate step",
        ]
        flow.tab_name("parameterInput")  # the first field: VDS
        for text in ("0.2", "0", "2", "0.5"):
            flow.type_over(text)
            flow.key(Qt.Key.Key_Tab)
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
        assert flow.run.view["points"] == POINTS and flow.text("verdict") == "Done"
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

        if again:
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
        else:
            # Section Runs: the run is there, with its experiment.
            flow.key(Qt.Key.Key_3)
            flow.wait(lambda: shown.bridges.shell.section == "runs", "the Runs section")
            flow.wait(lambda: len(flow.named("runRow")) == 1, "the run in Runs")
            assert "Transfer curve" in flow.text("experiment")
    finally:
        if shown.bridges.shell.project:
            flow.leave(keys=True)
        flow.track()
    assert seen, "the bench reported no worker"
    assert gone(sorted(seen)), f"workers left: {sorted(seen)}"
    assert shown.warnings == []
    shown.running.close()


def test_the_whole_flow_by_keys_on_the_simulated_source_meter(
    start_app: Start,
    tmp_path: Path,
    worker_token: str,  # noqa: F811
) -> None:
    drive(start_app, tmp_path, again=False)


def test_the_page_export_by_key_writes_a_second_csv(
    start_app: Start,
    tmp_path: Path,
    worker_token: str,  # noqa: F811
) -> None:
    drive(start_app, tmp_path, again=True)
