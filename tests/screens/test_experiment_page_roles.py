"""The form's roles (M6.4, step 7a): a row for a role of one channel, an optional role with "None", a list with
its picks, settings in the row, how a pick ends, what is kept on, "Add a ..." and the remove button, Alt+Up and
Alt+Down, the problems under a row, and the "Writes:" line. Drawn on the lock-in sweep's form (`lockin-form`:
a lock-in, a list of two sources with settings, an optional meter), by keys and by mouse."""

from __future__ import annotations

from dataclasses import replace

import pytest
from PySide6.QtCore import Qt

from nanoapp.bridges.base import said
from nanoapp_core.live.views import KeptChannel
from nanoapp_sdk.problem import Problem
from tools.fakes import instruments as instruments_fake
from tools.fakes import run as run_fake
from tests.harness.page import open_page, PageScreen
from tests.harness.experiments import ExperimentsScreen, Make
from tests.harness.items import Handle

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.instruments",
    "tests.harness.experiments",
)


def lockin(make: Make, saved: bool = True) -> tuple[ExperimentsScreen, PageScreen]:
    """The lock-in sweep's page; its sources list starts with its channels when the project saved
    it (`saved`), else empty."""
    screen = make(state="lockin-form", real_open=True, saved_lists=saved)
    return screen, open_page(screen, run_fake.LOCKIN, confirm=False)


def blocks(screen: ExperimentsScreen) -> list[Handle]:
    """The role blocks of the roles card."""
    return PageScreen(screen).handle("wiresCard.blocks").all()


def rows(screen: ExperimentsScreen, role: str) -> list[Handle]:
    block = PageScreen(screen).handle("wiresCard.blocks").where(roleName=role)
    found = block.part("pickRows").all() if block.exists() else []
    return [r for r in found if r.shown()]


def shown_of(found: list[Handle]) -> list[Handle]:
    return [h for h in found if h.shown()]


def add_buttons(screen: ExperimentsScreen) -> list[Handle]:
    return shown_of([b.part("addButton") for b in blocks(screen)])


def add_reason(screen: ExperimentsScreen) -> Handle:
    (found,) = shown_of([b.part("addReason") for b in blocks(screen)])
    return found


def pick_problems(screen: ExperimentsScreen) -> list[Handle]:
    """The problem lines of the picks, shown."""
    return shown_of(
        [
            r.part("problemLine")
            for b in blocks(screen)
            for r in b.part("pickRows").all()
        ]
    )


def list_problems(screen: ExperimentsScreen) -> list[Handle]:
    return shown_of([b.part("listProblem") for b in blocks(screen)])


def box(row: Handle) -> Handle:
    return row.part("channelBox.field")


def seen(row: Handle) -> set[str]:
    """The settings a row shows."""
    return {
        str(i.property("settingName")) for i in shown_of(row.part("settingViews").all())
    }


def setting(row: Handle, name: str) -> Handle:
    return row.part("settingViews").where(settingName=name)


def channels(page: PageScreen, role: str) -> list[str]:
    return [p["channel"] for p in page.run.picks[role]]


def wait_picks(page: PageScreen, role: str, want: list[str]) -> None:
    page.screen.shown.wait_until(
        lambda: (
            channels(page, role) == want
            and len(rows(page.screen, role))
            == max(len(want), 1 if role != "sources" else 0)
        ),
        f"the picks of {role}",
    )
    page.screen.shown.settle()


def segment(screen: ExperimentsScreen, control: Handle, across: float) -> None:
    screen.shown.click_at(control, across=across)
    screen.shown.settle()


# 1. the roles drawn


def test_a_role_of_one_channel_is_its_label_over_a_box_of_its_channel(
    experiments_screen: Make,
) -> None:
    screen, page = lockin(experiments_screen)
    assert PageScreen(screen).visible("wiresCard")
    (row,) = rows(screen, "lockin")
    assert row.part("roleLabel").property("text") == "Lock-in"
    assert box(row).property("currentText") == "lockin1 · ref"
    assert not row.part("removeButton").shown()  # one channel: nothing to remove


def test_a_list_has_its_heading_and_a_row_for_each_pick(
    experiments_screen: Make,
) -> None:
    screen, page = lockin(experiments_screen)
    assert [
        h.property("text")
        for h in shown_of([b.part("headingLabel") for b in blocks(screen)])
    ] == ["Sources (0 to 6)"]
    found = rows(screen, "sources")
    assert [box(r).property("currentText") for r in found] == [
        "lockin1 · aux1",
        "lockin1 · aux2",
    ]
    assert channels(page, "sources") == ["lockin1:aux1", "lockin1:aux2"]
    assert all(r.part("removeButton").isVisible() for r in found)
    # no free channel is left: "Add" stays, off, and says why
    (add,) = add_buttons(screen)
    assert add.isVisible() and not add.property("enabled")
    assert add_reason(screen).property("text") == "No free channel."


def test_an_optional_role_offers_none_first_and_leaves_the_pick_out(
    experiments_screen: Make,
) -> None:
    screen, page = lockin(experiments_screen)
    (row,) = rows(screen, "meter")
    assert box(row).property("currentText") == "lockin1 · in1"
    assert channels(page, "meter") == ["lockin1:in1"]
    screen.focus_on(box(row))
    screen.shown.key(Qt.Key.Key_Up)  # the first choice: None
    screen.shown.wait_until(lambda: page.run.picks["meter"] == [], "None")
    (row,) = rows(screen, "meter")
    assert box(row).property("currentText") == "None"
    assert seen(row) == set() and not row.part("atEndChoice").shown()
    screen.focus_on(box(row))
    screen.shown.key(Qt.Key.Key_Down)
    screen.shown.wait_until(
        lambda: channels(page, "meter") == ["lockin1:in1"], "the channel"
    )


# 2. settings in the row


def test_a_pick_shows_the_settings_its_use_leaves_visible(
    experiments_screen: Make,
) -> None:
    screen, page = lockin(experiments_screen)
    first, second = rows(screen, "sources")
    assert seen(first) == {"use", "value"} == seen(second)
    assert "sources[0].start" in page.run.hidden
    segment(screen, setting(first, "use").part("input"), 0.5)  # inner
    screen.shown.wait_until(
        lambda: page.run.picks["sources"][0]["settings"]["use"] == "inner", "inner"
    )
    first, second = rows(screen, "sources")
    assert seen(first) == {"use", "start", "stop", "points"}
    assert seen(second) == {"use", "value"}


# 3. how a pick ends, and what is kept on


def test_a_kept_channel_says_where_it_is_kept(experiments_screen: Make) -> None:
    screen, _ = lockin(experiments_screen)
    first, second = rows(screen, "sources")
    assert not first.part("keptLine").shown()
    screen.live.kept_channels = [
        KeptChannel("lockin1", "aux1", 0.5, "V", "r11", "sources[0]")
    ]
    screen.live.fire()
    screen.shown.wait_until(lambda: first.part("keptLine").shown(), "the kept line")
    assert first.part("keptLine").property("text") == "kept on at 0.500 V"
    assert not second.part("keptLine").shown()


# 4. adding, removing, moving


def test_remove_by_mouse_then_add_by_enter(experiments_screen: Make) -> None:
    screen, page = lockin(experiments_screen)
    screen.click(rows(screen, "sources")[1].part("removeButton"))
    wait_picks(page, "sources", ["lockin1:aux1"])
    (add,) = add_buttons(screen)
    assert add.property("text") == "Add a DC source"
    screen.focus_on(add)
    screen.shown.key(Qt.Key.Key_Return)
    wait_picks(page, "sources", ["lockin1:aux1", "lockin1:aux2"])
    screen.shown.wait_until(lambda: not add.property("enabled"), "Add off")
    assert add_reason(screen).property("text") == "No free channel."
    # the new row takes focus
    screen.shown.wait_until(
        lambda: screen.focus_name() == "pickChannel", "the new row's box"
    )
    assert screen.shown.focus_item().property("currentText") == "lockin1 · aux2"


def test_add_by_mouse(experiments_screen: Make) -> None:
    screen, page = lockin(experiments_screen)
    screen.click(rows(screen, "sources")[0].part("removeButton"))
    wait_picks(page, "sources", ["lockin1:aux2"])
    screen.click(add_buttons(screen)[0])
    wait_picks(page, "sources", ["lockin1:aux2", "lockin1:aux1"])


def test_delete_on_a_focused_row_removes_it_and_focus_stays_in_the_list(
    experiments_screen: Make,
) -> None:
    screen, page = lockin(experiments_screen)
    screen.focus_on(box(rows(screen, "sources")[0]))
    screen.shown.key(Qt.Key.Key_Delete)
    wait_picks(page, "sources", ["lockin1:aux2"])
    screen.shown.wait_until(
        lambda: screen.focus_name() == "pickChannel", "focus in the list"
    )
    assert screen.shown.focus_item().property("currentText") == "lockin1 · aux2"


def test_alt_up_and_alt_down_move_a_pick(experiments_screen: Make) -> None:
    screen, page = lockin(experiments_screen)
    screen.focus_on(box(rows(screen, "sources")[0]))
    screen.shown.key(Qt.Key.Key_Down, Qt.KeyboardModifier.AltModifier)
    wait_picks(page, "sources", ["lockin1:aux2", "lockin1:aux1"])
    # focus went with the pick
    screen.shown.wait_until(
        lambda: screen.shown.focus_item().property("currentText") == "lockin1 · aux1",
        "focus",
    )
    screen.shown.key(Qt.Key.Key_Up, Qt.KeyboardModifier.AltModifier)
    wait_picks(page, "sources", ["lockin1:aux1", "lockin1:aux2"])
    # at the ends there is nowhere to go
    screen.shown.key(Qt.Key.Key_Up, Qt.KeyboardModifier.AltModifier)
    assert channels(page, "sources") == ["lockin1:aux1", "lockin1:aux2"]


# 5. what is wrong, and what is refused


def test_a_problem_of_a_pick_and_of_a_list_shows_under_it(
    experiments_screen: Make,
) -> None:
    screen, page = lockin(experiments_screen)
    long = "Sweep something, or hold every source where it is and sweep nothing at all."
    page.run._set(
        problems={
            "sources[1]": said(
                Problem("plugin-said", {"message": "Both sources on one axis."})
            ),
            "sources": said(Problem("too-many", {"max": 6})),
            "sources[0].use": said(Problem("plugin-said", {"message": long})),
        }
    )
    screen.shown.wait_until(lambda: pick_problems(screen), "the problem")
    use = setting(rows(screen, "sources")[0], "use")
    line = use.part("errorLine")
    assert (line.shown(), line.property("text")) == (True, long)
    screen.shown.wait_until(
        lambda: line.property("width") <= use.property("width") + 1, "wrapped in it"
    )
    assert [p.property("text") for p in list_problems(screen)] == ["pick at most 6"]


def test_a_pick_the_instruments_lost_says_it_is_not_on_the_instruments(
    experiments_screen: Make,
) -> None:
    screen, page = lockin(experiments_screen, saved=False)
    for channel in (
        "lockin1:aux1",
        "lockin1:aux2",
    ):  # picks made by hand: none is saved
        page.run.addPick("sources", channel)
    wait_picks(page, "sources", ["lockin1:aux1", "lockin1:aux2"])
    first, _ = rows(screen, "sources")
    segment(screen, setting(first, "use").part("input"), 0.5)
    view = instruments_fake.lockin_form_view()
    kept = tuple(r for r in view.roles if r.name != "sources[1]")
    fits = screen.live.fits["DCSource"]
    fits[:] = [c for c in fits if c.channel != "lockin1:aux2"]
    screen.show(replace(view, roles=kept), lambda: len(rows(screen, "sources")) == 2)
    screen.shown.bridges.instruments.instrumentsChanged.emit()  # the instruments were read again
    second = rows(screen, "sources")[1]
    screen.shown.wait_until(
        lambda: second.part("problemLine").isVisible(), "the problem"
    )
    assert (
        second.part("problemLine").property("text")
        == "lockin1 · aux2 is not on the instruments"
    )
    assert box(second).property("currentText") == "lockin1 · aux2"
    assert [p.property("text") for p in list_problems(screen)] == []
    screen.shown.wait_until(lambda: not page.run.canStart, "Start off")


def test_a_saved_list_channel_the_instruments_lack_is_said_and_can_be_removed(
    experiments_screen: Make,
) -> None:
    screen = experiments_screen(state="lockin-form", real_open=True, saved_lists=True)
    fits = screen.live.fits["DCSource"]
    fits[:] = [c for c in fits if c.channel != "lockin1:aux2"]
    page = open_page(screen, run_fake.LOCKIN)  # Confirm is pressed where it is on
    first, second = rows(screen, "sources")
    said_ = second.part("problemLine")
    assert said_.property("text") == "lockin1 · aux2 is not on the instruments"
    assert not page.handle("form").property("confirmed")  # though it is the saved one
    assert not page.visible("form.confirmButton").property("enabled")
    assert not page.visible("form.startButton").property("enabled")
    assert not page.visible("form.addToQueueButton").property("enabled")  # nor queued
    sent = page.run.present_request().roles["sources"]
    assert [pick.channel for pick in sent] == ["lockin1:aux1"]
    screen.shown.click(second.part("removeButton"))
    wait_picks(page, "sources", ["lockin1:aux1"])
    screen.shown.click(page.visible("form.confirmButton"))
    screen.shown.wait_until(lambda: page.run.canStart, "Start on")
    assert page.visible("form.startButton").property("enabled")


def test_a_channel_dropped_from_a_run_taken_back_is_said_under_its_list(
    experiments_screen: Make,
) -> None:
    screen, page = lockin(experiments_screen)
    screen.shown.click(page.visible("form.confirmButton"))
    screen.shown.settle()
    request = page.run.present_request()
    gone = replace(request.roles["sources"][0], channel="smu9:a")
    sources = (*request.roles["sources"], gone)
    asked = replace(request, roles={**request.roles, "sources": sources})
    assert page.run.fill_form(asked) is None
    screen.shown.wait_until(lambda: list_problems(screen), "said under the list")
    assert [p.property("text") for p in list_problems(screen)] == [
        "smu9 · a is not on the instruments"
    ]
    # pressed, it takes the list as shown
    screen.shown.click(page.visible("form.confirmButton"))
    screen.shown.wait_until(lambda: page.run.canStart, "Start on")
    assert list_problems(screen) == []


@pytest.mark.parametrize(
    ("role", "saved"), [("sources", False), ("meter", True)], ids=["list", "optional"]
)
def test_confirm_clears_a_dropped_channel_when_no_pick_of_its_role_is_left(
    experiments_screen: Make, role: str, saved: bool
) -> None:
    screen, page = lockin(experiments_screen, saved=saved)
    screen.shown.click(page.visible("form.confirmButton"))
    screen.shown.settle()
    request = page.run.present_request()
    had = request.roles["lockin"]
    gone = replace(had, channel="smu9:a", settings={})
    roles = {**request.roles, role: (gone,) if role == "sources" else gone}
    assert page.run.fill_form(replace(request, roles=roles)) is None
    screen.shown.wait_until(lambda: role in page.run.problems, "the check")
    assert not page.run.canStart
    screen.shown.click(page.visible("form.confirmButton"))
    screen.shown.wait_until(lambda: page.run.canStart, "Start on")


def test_the_row_is_locked_while_the_form_is(experiments_screen: Make) -> None:
    screen, page = lockin(experiments_screen)
    page.run._set(locked=True)
    screen.shown.wait_until(
        lambda: not box(rows(screen, "sources")[0]).property("enabled"), "locked"
    )
    assert not rows(screen, "sources")[0].part("removeButton").property("enabled")
    screen.shown.key(Qt.Key.Key_Delete)
    assert len(channels(page, "sources")) == 2


# 6. the columns line, and the form that has nothing to choose


def test_the_run_says_the_columns_it_writes(experiments_screen: Make) -> None:
    screen, _ = lockin(experiments_screen)
    assert (
        PageScreen(screen).visible("form.writesLine").property("text")
        == "Writes: gate, X, Y"
    )
