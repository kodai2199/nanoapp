"""The example flow on the real live bench and the simulated source meter (M5 step 7, test 3).

From an empty data folder to a walk and back out, by keyboard only and by mouse only; then a new
start on the same folders where one Enter makes the bench ready again. Workers are real processes
(the repository's `plugins/` folder, the app's own live factory): waits are on properties.
"""

from __future__ import annotations

from dataclasses import replace
from collections.abc import Callable
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt

from nanoapp.bridges import AppContext
from nanoapp_core.names import SystemFolders
from nanoapp_core.settings import AppSettings
from tests.bridges_support import gone, worker_token  # noqa: F401
from tests.conftest import ShownApp
from tests.harness.screen import Screen
from tests.harness.items import ancestors, Handle, items_named, Missing, position, walk

pytest_plugins = ("tests.bridges_support",)

LIMITS = {"max_voltage": "10", "max_step": "0.5", "step_delay": "0.01"}
# The first run may build the plugin's environment.
SLOW = 400_000
Start = Callable[..., ShownApp]


def folders(tmp_path: Path) -> SystemFolders:
    return SystemFolders(tmp_path / "cfg", tmp_path / "logs", tmp_path / "docs")


def fresh_context(tmp_path: Path) -> AppContext:
    """Nothing in the data folder; the app's default live bench and the repository's plugins."""
    context = AppContext(folders(tmp_path), AppSettings(data_folder=tmp_path / "data"))
    assert context.live_factory is None and context.app_root is not None
    assert (context.app_root / "plugins" / "sim-source-meter").is_dir()
    return context


class Flow:
    """Drives one app; remembers every worker pid the bench reported."""

    def __init__(self, shown: ShownApp, seen: set[int]) -> None:
        self.shown = shown
        self.seen = seen
        self.log: list[str] = []

    # --- waiting and looking ----------------------------------------------------------------

    @property
    def bridges(self) -> Any:
        return self.shown.bridges

    @property
    def bench(self) -> Any:
        return self.shown.bridges.bench

    def track(self) -> None:
        live = self.bench._life.live
        if live is not None:
            self.seen.update(live.pids())

    def wait(
        self, predicate: Callable[[], Any], what: str, timeout: int = 60_000
    ) -> None:
        self.log.append(what)

        def test() -> Any:
            self.track()
            return predicate()

        self.shown.wait_until(
            test,
            f"{what} (after: {' > '.join(self.log[-6:-1])}; focus {self.shown.focus_names()})",
            timeout,
        )

    def opened(self, name: str) -> bool:
        item = Handle.object(self.shown.window, name)
        return bool(item.property("opened")) and bool(item.property("visible"))

    def closed(self, name: str) -> bool:
        return not Handle.object(self.shown.window, name).property("visible")

    def focus_in(self, name: str) -> bool:
        return name in self.shown.focus_names()

    def up_prop(self, name: str, prop: str) -> Any:
        """`prop` of the nearest item called `name` from the focused item upwards; None when none."""
        item = self.shown.focus_item()
        if item is None:
            return None
        for current in ancestors(item, "the focus"):
            if current.objectName() == name:
                return current.property(prop)
        return None

    def card(self) -> str:
        found = self.up_prop("channelCard", "title")
        return found if found is not None else ""

    def limit(self) -> str:
        found = self.up_prop("limitField", "limit")
        return found if found is not None else ""

    def role(self, name: str) -> dict[str, Any]:
        (found,) = [r for r in self.bench.roles if r["name"] == name]
        return found

    def voltage(self, name: str) -> float | None:
        for reading in self.role(name)["readings"]:
            if reading["name"] == "voltage" and reading["value"] != "–":
                return float(reading["value"])
        return None

    # --- keys -------------------------------------------------------------------------------

    def key(self, key: Any, modifier: Any = None) -> None:
        self.shown.key(key, modifier)

    def ctrl(self, key: Any) -> None:
        self.shown.key(key, Qt.KeyboardModifier.ControlModifier)

    def tab_to(
        self, predicate: Callable[[], bool], what: str, key: Any = Qt.Key.Key_Tab
    ) -> None:
        for _ in range(80):
            if predicate():
                return
            self.key(key)
        raise AssertionError(
            f"Tab never reached {what}; focus {self.shown.focus_names()}"
        )

    def type_over(self, text: str) -> None:
        self.ctrl(Qt.Key.Key_A)
        self.shown.type(text)

    # --- mouse ------------------------------------------------------------------------------

    def click(self, name: str, index: int = 0) -> None:
        found = self.visible(name)
        assert found, f"nothing visible called {name!r}"
        self.shown.click(found[index])

    def visible(self, name: str) -> list[Handle]:
        """Handles to the visible items called `name` that have a width, top to bottom."""

        def wide(item: Any) -> bool:
            return item.width() > 0

        found = len(items_named(self.root(), name, where=wide))
        return [Handle.named(self.root, name, i, where=wide) for i in range(found)]

    def root(self) -> Any:
        return self.shown.window.contentItem()

    def click_text(self, text: str) -> None:
        """Click the visible item whose `text` is `text` (a button, a menu row)."""
        for item in walk(self.root(), f"looking for the text {text!r}"):
            if item.isVisible() and item.width() > 0 and item.property("text") == text:
                self.shown.click(item)
                return
        raise AssertionError(f"no visible text {text!r}")

    def card_item(self, role: str) -> Handle:
        return Handle.named(
            self.root, "channelCard", 0, ("title", role), unique=True,
            where=lambda c: c.width() > 0,
        )  # fmt: skip

    # --- the steps, in both ways ----------------------------------------------------------

    def new_user_and_project(self, keys: bool) -> None:
        shown = self.shown
        assert not self.bridges.shell.user
        if keys:
            self.ctrl(Qt.Key.Key_U)
        else:
            self.click("mainButton")
        self.wait(lambda: self.opened("newUserDialog"), "the new user dialog")
        shown.type("Anna Rossi")
        if keys:
            self.key(Qt.Key.Key_Return)
        else:
            self.click("newUserCreate")
        self.wait(
            lambda: self.bridges.shell.user != "" and self.closed("newUserDialog"),
            "the user",
        )
        if keys:
            self.ctrl(Qt.Key.Key_N)
        else:
            self.click("mainButton")
        self.wait(lambda: self.opened("newProjectDialog"), "the new project dialog")
        shown.type("Curves")
        if keys:
            self.key(Qt.Key.Key_Return)
        else:
            self.click("newProjectCreate")
        self.wait(
            lambda: self.closed("newProjectDialog") and self.visible("projectCard"),
            "the project",
        )

    def open_project(self, keys: bool) -> None:
        if keys:
            self.wait(
                lambda: self.focus_in("projectGrid") or self.focus_in("mainButton"),
                "the focus on the projects",
            )
            self.key(Qt.Key.Key_Return)
        else:
            self.click("mainButton")
        self.wait(lambda: self.bench.active, "the bench opens", SLOW)
        self.bridges.shell.setSection("bench")  # a project opens on its overview
        self.wait(
            lambda: Handle.object(self.shown.window, "benchScreen").property("visible"),
            "the bench screen",
        )

    def turn_on_simulated(self, keys: bool) -> None:
        assert not self.bridges.settings.showSimulated
        self.wait(
            lambda: (
                Screen(self.shown)
                .handle("shell.bench.banners.noDriverState")
                .property("visible")
            ),
            "no driver to choose",
        )
        if keys:
            self.ctrl(Qt.Key.Key_Comma)
        else:
            self.click("settingsRow")
        self.wait(lambda: self.opened("settingsSheet"), "the settings")
        if keys:
            self.tab_to(
                lambda: self.focus_in("settingsSimulated"), "the simulated switch"
            )
            self.key(Qt.Key.Key_Right)
        else:
            self.click_text("On")
        self.wait(lambda: self.bridges.settings.showSimulated, "simulated on")
        self.wait(
            lambda: self.bench.active and not self.bench.closing,
            "the bench again",
            SLOW,
        )
        self.wait(lambda: self.closed("zeroingSheet"), "the zeroing sheet gone")
        self.wait(
            lambda: self.focus_in("settingsSimulated"), "the focus back in the settings"
        )
        if keys:
            self.key(Qt.Key.Key_Escape)
        else:
            self.click("closeSettings")
        self.wait(lambda: self.closed("settingsSheet"), "the settings closed")

    def rows_in_order(self) -> bool:
        """Whether the found rows, top to bottom, are the ones `Bench.found` lists, in its order."""
        wanted = [(f["driver"], f["address"]) for f in self.bench.found]
        shown = [r.property("modelData") for r in self.visible("foundRow")]
        return wanted == [(m["driver"], m["address"]) for m in shown]

    def add_instrument(self, keys: bool) -> None:
        if keys:
            self.ctrl(Qt.Key.Key_I)
        else:
            self.click("addInstrumentCard")
        self.wait(lambda: self.opened("addInstrumentSheet"), "the add sheet")
        self.wait(
            lambda: (
                any(f["address"] == "SIM::1" for f in self.bench.found)
                and not self.bench.searching
            ),
            "SIM::1 found",
            SLOW,
        )
        self.shown.settle()
        # The rows are counted and clicked by where they sit, so wait until they sit in the order
        # found: rows that came in above one that was laid out are placed a frame later, and on a
        # slow machine a count taken before that sends the keys to the wrong control (Cancel).
        self.wait(self.rows_in_order, "the found rows laid out in the order found")
        # The rows come in the order the plugins answered, which varies from run to
        # run; only the source meter's SIM::1 can take the roles, so it is the one picked.
        row = [f["address"] for f in self.bench.found].index("SIM::1")
        if keys:
            self.tab_to(lambda: self.focus_in("foundRow"), "the found row")
            # The focus stays on the row that had it when the search finds more rows above
            # it, so it is not always on the first: count from the row that has it.
            focused = [
                i
                for i, r in enumerate(self.visible("foundRow"))
                if r.property("activeFocus")
            ]
            assert len(focused) == 1, focused
            # the rows take focus in the order they are listed
            back = row < focused[0]
            for _ in range(abs(row - focused[0])):
                if back:
                    self.key(Qt.Key.Key_Backtab, Qt.KeyboardModifier.ShiftModifier)
                else:
                    self.key(Qt.Key.Key_Tab)
            self.key(Qt.Key.Key_Space)
            self.tab_to(lambda: self.focus_in("instrumentNameInput"), "the name field")
            self.key(Qt.Key.Key_Return)
        else:
            self.click("foundRow", row)
            self.click("addConfirm")
        self.wait(lambda: len(self.bench.instruments) == 1, "the instrument is added")
        self.wait(lambda: self.closed("addInstrumentSheet"), "the sheet closed")
        # Binding a channel connects the instrument; the main action now says to choose channels.
        self.wait(
            lambda: self.bench.todo["code"] == "choose-channel",
            "the main action says Choose channels",
        )
        self.shown.settle()

    def wire(self) -> None:
        """Label the two channels and limit them through the bridge: the cards that did
        it by keys are rebuilt in M8.2 parts C and D."""
        bench = self.bench
        name = bench.instruments[0]["name"]
        bench.setChannelLabel(name, "a", "gate")
        bench.setChannelLabel(name, "b", "drain")
        found = self.bridges.experiments
        self.wait(
            lambda: any(o["name"] == "Transfer curve" for o in found.offers), "offers"
        )
        ref = next(o["ref"] for o in found.offers if o["name"] == "Transfer curve")
        connections = self.bridges.experimentconnections
        connections.open(ref)  # its roles bind by label, which connects the meter
        self.wait(lambda: bench.instruments[0]["state"] == "connected", "connected")
        for channel in ("a", "b"):
            for limit, text in LIMITS.items():
                bench.setChannelLimit(name, channel, limit, text)
        connections.close()

    def bind(self, role: str, keys: bool) -> None:
        if keys:
            self.tab_to_card(role, "channelChoice")
            self.key(Qt.Key.Key_Down)  # opens the list: an arrow never binds
            self.wait(lambda: self.popup_row(role).exists(), f"the choices of {role}")
            self.key(Qt.Key.Key_Down)
            self.key(Qt.Key.Key_Return)
        else:
            card = self.card_item(role)
            self.shown.click(card.part("choice"))
            self.wait(lambda: self.popup_row(role).exists(), f"the choices of {role}")
            self.shown.click(self.popup_row(role))
        self.wait(lambda: self.role(role)["channel"] != "", f"{role} bound")
        self.wait(
            lambda: not self.popup_row(role).exists(), f"the list of {role} closed"
        )

    def popup_row(self, role: str) -> Handle:
        """The first free choice row (not 'None', not taken) of the open combo box, as a handle."""

        def find() -> Any:
            rows = []
            for item in walk(self.root(), "looking for a choice"):
                text = item.property("text")
                if (
                    isinstance(text, str)
                    and " · channel " in text
                    and "(" not in text
                    and item.isVisible()
                    and item.width() > 0
                    and item.metaObject().className().startswith("QQuickText")
                    and self.in_list(item)
                ):
                    rows.append(item)
            if not rows:
                raise Missing(f"no free choice for {role}")
            return min(rows, key=position)

        return Handle(f"a free choice of {role}", find)

    @staticmethod
    def in_list(item: Any) -> bool:
        """Whether `item` sits in a row of an open list (the delegate has `highlighted`)."""
        return any(
            parent.property("highlighted") is not None
            for parent in ancestors(item, "a choice")
            if parent is not item
        )

    def tab_to_card(self, role: str, name: str) -> None:
        self.tab_to(
            lambda: self.card() == role and self.focus_in(name), f"{name} of {role}"
        )

    def set_limits(self, role: str, keys: bool) -> None:
        for limit, text in LIMITS.items():
            if keys:
                self.tab_to(
                    lambda: self.card() == role and self.limit() == limit,
                    f"{limit} of {role}",
                )
                self.type_over(text)
                self.key(Qt.Key.Key_Return)
            else:
                (field,) = [
                    f
                    for f in self.visible("limitField")
                    if f.property("role") == role and f.property("limit") == limit
                ]
                self.shown.click(field)
                self.type_over(text)
                # Leaving the field commits it: click another limit field of the same card.
                (other,) = [
                    f
                    for f in self.visible("limitField")
                    if f.property("role") == role
                    and f.property("limit")
                    == list(LIMITS)[(list(LIMITS).index(limit) + 1) % 3]
                ]
                self.shown.click(other)
            self.wait(
                lambda: (
                    {m["name"]: m["text"] for m in self.role(role)["limits"]}[limit]
                    != ""
                ),
                f"{limit} of {role} set",
            )
        self.wait(lambda: self.role(role)["limitsState"] == "set", f"{role} limits set")

    def set_gate(self, keys: bool) -> None:
        if keys:
            self.tab_to_card("gate", "setField")
            self.type_over("2")
            self.key(Qt.Key.Key_Return)
        else:
            card = self.card_item("gate")
            self.shown.click(card.part("setField"))
            self.type_over("2")
            self.shown.click(card.part("setButton"))
        self.wait(lambda: self.voltage("gate") == 2.0, "the gate reads 2 V", SLOW)
        self.wait(lambda: not self.role("gate")["walking"], "the walk ends")

    def leave(self, keys: bool) -> None:
        seen: list[bool] = []
        sheet = Handle.object(self.shown.window, "zeroingSheet")
        sheet.visibleChanged.connect(
            lambda: seen.append(bool(sheet.property("visible")))
        )
        closing: list[bool] = []
        self.bench.closingChanged.connect(lambda: closing.append(self.bench.closing))
        shell = self.bridges.shell
        if keys:
            # A field with unsaved text, an open page or a filter takes an Esc before the section does.
            for _ in range(3):
                if shell.section != "overview":
                    self.key(Qt.Key.Key_Escape)
            self.wait(lambda: shell.section == "overview", "back at the overview")
            self.key(Qt.Key.Key_Escape)
        else:
            self.click("backRow")
            self.wait(lambda: shell.section == "overview", "back at the overview")
            self.click("backRow")
        self.wait(
            lambda: self.bridges.shell.project == "", "back at the projects", SLOW
        )
        self.wait(lambda: self.closed("zeroingSheet"), "the zeroing sheet gone")
        assert True in closing, "the bench never said it was closing"
        assert True in seen, "the zeroing sheet never opened"
        self.wait(lambda: self.visible("projectGrid"), "the projects")
        self.track()


def run_flow(start_app: Start, tmp_path: Path, keys: bool) -> set[int]:
    seen: set[int] = set()
    shown = start_app(context=fresh_context(tmp_path))
    flow = Flow(shown, seen)
    flow.new_user_and_project(keys)
    flow.open_project(keys)
    flow.turn_on_simulated(keys)
    flow.add_instrument(keys)
    flow.bind("gate", keys)
    flow.bind("drain", keys)
    flow.set_limits("gate", keys)
    flow.set_limits("drain", keys)
    flow.wait(lambda: flow.bench.ready, "Ready", SLOW)
    assert (
        Screen(shown)
        .handle("shell.bench.header.status")
        .property("text")
        .startswith("Ready")
    )
    flow.set_gate(keys)
    flow.leave(keys)
    assert seen, "the bench reported no worker"
    assert gone(sorted(seen)), f"workers left: {sorted(seen)}"
    assert shown.warnings == []
    shown.running.close()
    return seen


def test_the_whole_example_by_keyboard_only(
    start_app: Start,
    tmp_path: Path,
    worker_token: str,  # noqa: F811
) -> None:
    run_flow(start_app, tmp_path, keys=True)


def test_the_same_by_mouse_only(
    start_app: Start,
    tmp_path: Path,
    worker_token: str,  # noqa: F811
) -> None:
    run_flow(start_app, tmp_path, keys=False)


def test_a_new_start_on_the_same_folders_is_ready_after_one_enter(
    start_app: Start,
    tmp_path: Path,
    worker_token: str,  # noqa: F811
) -> None:
    first = run_flow(start_app, tmp_path, keys=True)
    context = AppContext.load(folders(tmp_path))
    context.settings = replace(
        context.settings, data_folder=context.settings.data_folder or tmp_path / "data"
    )
    assert context.settings.data_folder == tmp_path / "data"
    shown = start_app(context=context)
    flow = Flow(shown, set())
    flow.wait(
        lambda: flow.focus_in("projectGrid") or flow.focus_in("mainButton"),
        "the projects",
    )
    flow.key(Qt.Key.Key_Return)
    flow.wait(lambda: flow.bench.active, "the bench opens", SLOW)
    flow.wait(lambda: flow.bench.ready, "Ready again", SLOW)
    assert (
        Screen(shown)
        .handle("shell.bench.header.status")
        .property("text")
        .startswith("Ready")
    )
    assert not first & flow.seen  # new workers, not the old ones
    flow.leave(keys=True)
    assert gone(sorted(flow.seen))
    shown.running.close()
