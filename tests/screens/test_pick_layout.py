"""The connections card draws the picks' plan (M9.1 J5, spec form_layout.html): picks of a list role
sit side by side when their plans are half, a pick's settings are drawn on its heading's lines,
and choosing a value moves nothing beside it. A role of one channel and no settings is one line."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QRectF

from tests.bridges_support import enter_project, until, worker_token  # noqa: F401
from tests.conftest import ShownApp
from tests.harness.experiments import ExperimentsScreen, Make
from tests.harness.items import Handle
from tests.harness.keys import Keys
from tests.harness.page import PageScreen, open_page
from tools.fakes import run as run_fake
from tests.screens.test_experiment_page_layout import draw, scene_rect
from tests.screens.test_experiment_page_real import focus_card, make_context
from tests.screens.test_experiment_page_roles import rows, seen, setting, wait_picks
from PySide6.QtCore import Qt

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.instruments",
    "tests.harness.experiments",
)
Start = Callable[..., ShownApp]
SPACE3, SPACE7 = 12, 48
WINDOW = (1280, 900)  # a card of 952 px, with no side panel
REF = "lock-in:lock_in.form:LockinMeasurement"


def card_width(page: PageScreen) -> float:
    return page.handle("wiresCard").property("width")


def rect(handle: Handle) -> QRectF:
    return scene_rect(handle.item())


def wide(experiments_screen: Make) -> tuple[ExperimentsScreen, PageScreen]:
    screen = experiments_screen(
        state="lockin-form", real_open=True, size=WINDOW, saved_lists=True
    )
    page = open_page(screen, run_fake.LOCKIN, confirm=False)
    draw(page)
    return screen, page


def test_aux_outs_side_by_side(experiments_screen: Make) -> None:
    screen, page = wide(experiments_screen)
    first, second = rows(screen, "sources")
    width = int(page.handle("wiresCard").property("width"))
    run = page.run
    plan = run.picksLayout(width, run.picks, run.hidden, run.experiment["roles"])
    assert [h["half"] for r in plan["rows"] for h in r] == [True, True]
    # three cells a half, as the spec's mockup at 952 px: the boxes' padding leaves room for them
    assert [h["cells"] for r in plan["rows"] for h in r] == [3, 3]
    a, b = rect(first), rect(second)
    assert a.top() == pytest.approx(b.top(), abs=1)
    assert a.width() == pytest.approx(b.width(), abs=1)
    assert b.left() - a.right() == pytest.approx(SPACE7, abs=1)
    # the settings of both start on one line
    use = [rect(setting(r, "use").part("input")) for r in (first, second)]
    assert use[0].top() == pytest.approx(use[1].top(), abs=1)
    # nothing sticks out of its pick
    for row in (first, second):
        for view in row.part("settingViews").all():
            if view.shown():
                assert rect(view).right() <= rect(row).right() + 1


def test_use_choice_moves_nothing_beside_it(experiments_screen: Make) -> None:
    screen, page = wide(experiments_screen)
    first, second = rows(screen, "sources")

    def places() -> dict[str, QRectF]:
        found = {
            "box": rect(first.part("channelBox")),
        }
        found["other box"] = rect(second.part("channelBox"))
        found["other row"] = rect(second)
        for view in second.part("settingViews").all():
            found["other " + str(view.property("settingName"))] = rect(view)
        return found

    before = places()
    use_left = rect(setting(first, "use")).left()
    assert seen(first) >= {"use", "value"} and "start" not in seen(first)
    page.run.setPickSetting("sources", 0, "use", "inner")
    screen.shown.wait_until(
        lambda: "sources[0].value" in page.run.hidden, "Inner chosen"
    )
    draw(page)
    assert seen(first) >= {"use", "start", "stop", "points"} and "value" not in seen(
        first
    )
    after = places()
    assert after == before
    # Use itself keeps its column (its line's feet are level with the numbers beside it, so no more)
    assert rect(setting(first, "use")).left() == use_left
    # the block grows under Use, in its own pick
    assert rect(setting(first, "start")).top() >= rect(setting(first, "use")).bottom()


def test_one_line_role_unchanged(experiments_screen: Make) -> None:
    screen, page = wide(experiments_screen)
    (row,) = rows(screen, "lockin")
    assert not row.part("settingViews").all()
    label, box = rect(row.part("roleLabel")), rect(row.part("channelBox"))
    assert label.center().y() == pytest.approx(box.center().y(), abs=2)
    assert box.left() >= label.right()
    assert rect(row).top() == pytest.approx(box.top(), abs=1)  # nothing above the line


def open_lockin(start_app: Start, tmp_path: Path) -> tuple[ShownApp, Keys]:
    """The lock-in measurement's page, real core, on the simulated lock-in and source meter."""
    ctx = make_context(tmp_path)
    shown = start_app(context=ctx)
    shown.window.resize(*WINDOW)
    bridges = shown.bridges
    enter_project(
        SimpleNamespace(
            context=ctx,
            shell=bridges.shell,
            users=bridges.users,
            projects=bridges.projects,
        )  # type: ignore[arg-type]
    )
    instruments = bridges.instruments
    until(
        lambda: instruments.active and instruments.hub.control is not None,
        what="the instruments",
    )
    instruments.addInstrument("lockin1", "sim-lock-in", "SIM830::1")
    instruments.addInstrument("smu1", "sim-source-meter", "SIM2400::1")
    until(
        lambda: any(o["ref"] == REF for o in bridges.experiments.offers),
        what="the experiment",
    )
    keys = Keys(shown)
    keys.key(Qt.Key.Key_2)
    keys.wait(lambda: bridges.shell.section == "experiments", "the Experiments section")
    keys.wait(lambda: keys.focus_in("shell.experiments.grid"), "the focus on the list")
    focus_card(keys, "Lock-in measurement")
    keys.key(Qt.Key.Key_Return)
    keys.wait(lambda: keys.run.experiment.get("ref") == REF, "the page opens")
    keys.wait(lambda: keys.page_shown(), "the page")
    keys.shown.settle()
    return shown, keys


def add_first(keys: Keys, role: str) -> None:
    """Add the first channel offered to a list role, as a user does with Add."""
    (decl,) = [r for r in keys.run.experiment["roles"] if r["name"] == role]
    keys.run.addPick(role, decl["offered"][0]["channel"])
    keys.wait(lambda: keys.run.picks.get(role), f"a pick of {role}")


def test_switch_and_name_share_a_line(
    start_app: Start,
    tmp_path: Path,
    worker_token: str,  # noqa: F811
) -> None:
    shown, keys = open_lockin(start_app, tmp_path)
    run = keys.run
    add_first(keys, "keithley_sources")
    # an instrument that fails to connect adds a reason to the card's head: not between the two looks
    instruments = keys.bridges.instruments
    keys.wait(
        lambda: all(
            # "not connected": no role of the form holds a channel of it
            i["state"] in ("connected", "not reachable", "not connected")
            for i in instruments.instruments
        ),
        "the instruments settled",
    )
    keys.shown.settle()

    def line() -> tuple[QRectF, QRectF | None]:
        for _ in range(3):
            shown.window.grabWindow()
            shown.settle()
        block = keys.handle("wiresCard.blocks").where(roleName="keithley_sources")
        row = block.part("pickRows").all()[0]
        switch = rect(setting(row, "read_i").part("input"))
        name = setting(row, "i_name")
        return switch, (rect(name.part("input")) if name.shown() else None)

    on, named = line()
    assert named is not None
    assert named.center().y() == pytest.approx(on.center().y(), abs=4)
    assert named.left() == pytest.approx(on.left() + 136 + SPACE3, abs=1)
    run.setPickSetting("keithley_sources", 0, "read_i", False)
    keys.wait(lambda: "keithley_sources[0].i_name" in run.hidden, "the name hidden")
    off, named = line()
    assert named is None  # off: its cell stays empty
    assert off == on  # nothing shifts
    keys.bridges.shell.leaveProject()  # no worker is left for the next test
    until(lambda: not keys.bridges.instruments.active, what="the project left")


def test_a_half_pick_alone_keeps_half_the_width(experiments_screen: Make) -> None:
    # L3: a half heading is half the card even with nothing beside it
    screen, page = wide(experiments_screen)
    first, second = rows(screen, "sources")
    width = rect(first).width()
    screen.click(second.part("removeButton"))
    wait_picks(page, "sources", ["lockin1:aux1"])
    draw(page)
    assert rect(rows(screen, "sources")[0]).width() == pytest.approx(width, abs=1)


def test_a_pick_label_past_its_cell_wraps_and_is_not_cut(
    experiments_screen: Make,
) -> None:
    # L1: a label longer than its cells wraps onto a second line (Italian "Tempo di assestamento")
    screen = experiments_screen(state="lockin-real", real_open=True, size=WINDOW)
    page = open_page(screen, run_fake.REAL_LOCKIN, confirm=False)
    page.run.addPick("aux", "lockin1:aux1")
    wait_picks(page, "aux", ["lockin1:aux1"])
    page.handle("shell.nav.languageSwitch").activated.emit("it")
    draw(page)
    label = setting(rows(screen, "aux")[0], "settle").part("label")
    assert label.property("text") == "Tempo di assestamento"
    assert label.property("lineCount") > 1
    assert label.property("truncated") is False


def test_a_list_with_no_largest_count_offers_add(experiments_screen: Make) -> None:
    # "0 or more" has no largest count: the bridge leaves `max` out, and Add must still show
    from tests.screens.test_experiment_page_roles import blocks

    screen = experiments_screen(state="lockin-real", real_open=True, size=WINDOW)
    page = open_page(screen, run_fake.REAL_LOCKIN, confirm=False)
    draw(page)
    for role in ("keithley_sources", "keithley_meters", "multimeters"):
        (block,) = [b for b in blocks(screen) if b.property("roleName") == role]
        assert block.part("addButton").property("visible"), role
    # with no channel of its kind, a role still names the kind, never its code name
    texts = [
        b.part("addButton").property("text")
        for b in blocks(screen)
        if b.property("listed")
    ]
    assert "Add a Source meter" in texts and "Add a DC meter" in texts, texts


def test_a_list_starts_empty_until_channels_are_added(experiments_screen: Make) -> None:
    # Giulio, 17 December: a list role starts with no pick unless the project saved its list;
    # a channel is driven only once someone added it
    screen = experiments_screen(state="lockin-real", real_open=True, size=WINDOW)
    page = open_page(screen, run_fake.REAL_LOCKIN, confirm=False)
    draw(page)
    assert rows(screen, "aux") == [] and rows(screen, "aux_in") == []
    assert rows(screen, "lockin")  # a role of one still takes its channel
