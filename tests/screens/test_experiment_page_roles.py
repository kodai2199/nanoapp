"""The form's roles (M6.4, step 7a): a row for a role of one channel, an optional role with "None", a list with
its picks, settings in the row, how a pick ends, what is kept on, "Add a ..." and the remove button, Alt+Up and
Alt+Down, the problems under a row, and the "Writes:" line. Drawn on the lock-in sweep's form (`lockin-form`:
a lock-in, a list of two sources with settings, an optional meter), by keys and by mouse."""

from __future__ import annotations

from dataclasses import replace
from PySide6.QtCore import Qt

from nanoapp.bridges.base import said
from nanoapp_sdk.problem import Problem
from tools.fakes import bench as bench_fake
from tools.fakes import run as run_fake
from tests.harness.page import FORM, open_page, PageScreen
from tests.harness.experiments import ExperimentsScreen, Make, offer
from tests.harness.items import Handle

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.bench",
    "tests.harness.experiments",
)


def lockin(make: Make) -> tuple[ExperimentsScreen, PageScreen]:
    screen = make(state="lockin-form", real_open=True)
    return screen, open_page(screen, run_fake.LOCKIN)


def blocks(screen: ExperimentsScreen) -> list[Handle]:
    """The role blocks of the roles card."""
    return PageScreen(screen).handle("rolesCard.blocks").all()


def rows(screen: ExperimentsScreen, role: str) -> list[Handle]:
    block = PageScreen(screen).handle("rolesCard.blocks").where(roleName=role)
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


def role_names(page: PageScreen) -> list[str]:
    """The role names the instruments card lists, in order."""
    found = [d.part("roleName") for d in page.handle("instrumentsCard.list").all()]
    return [str(h.property("text")) for h in shown_of(found)]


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
    assert PageScreen(screen).visible("rolesCard")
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
        for h in shown_of([b.part("heading") for b in blocks(screen)])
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


def test_a_box_goes_on_following_the_form_after_the_person_picked_in_it(
    experiments_screen: Make,
) -> None:
    screen, page = lockin(experiments_screen)
    (row,) = rows(screen, "meter")
    screen.focus_on(box(row))
    screen.shown.key(Qt.Key.Key_Up)  # None
    screen.shown.wait_until(lambda: page.run.picks["meter"] == [], "None")
    (row,) = rows(screen, "meter")
    assert box(row).property("currentText") == "None"
    page.run.addPick("meter", "lockin1:in1")  # the form puts the channel back
    screen.shown.wait_until(
        lambda: channels(page, "meter") == ["lockin1:in1"], "the channel back"
    )
    screen.shown.settle()
    (row,) = rows(screen, "meter")
    screen.shown.wait_until(
        lambda: box(row).property("currentText") == "lockin1 · in1", "the box follows"
    )


def test_a_pick_of_a_role_with_one_channel_has_no_remove_and_no_add(
    experiments_screen: Make,
) -> None:
    screen, _ = lockin(experiments_screen)
    for role in ("lockin", "meter"):
        (row,) = rows(screen, role)
        assert not row.part("removeButton").shown()
    assert len(add_buttons(screen)) == 1  # the list role's own: roles of one have none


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


def test_a_choice_setting_draws_its_labels_and_sends_its_values(
    experiments_screen: Make,
) -> None:
    screen, page = lockin(experiments_screen)
    first, _ = rows(screen, "sources")
    use = setting(first, "use").part("input")
    assert [m["text"] for m in use.property("model").toVariant()] == [
        "Fixed",
        "Inner",
        "Outer",
    ]
    segment(screen, use, 0.5)
    screen.shown.wait_until(
        lambda: page.run.picks["sources"][0]["settings"]["use"] == "inner", "inner"
    )


def test_a_choice_parameter_draws_its_labels(experiments_screen: Make) -> None:
    _, page = lockin(experiments_screen)
    models = [
        [m["text"] for m in item.property("model").toVariant()]
        for item in page.inputs()
        if item.property("model") is not None
    ]
    assert ["Internal", "External"] in models


def test_typing_a_setting_reaches_the_form_and_keeps_the_caret(
    experiments_screen: Make,
) -> None:
    screen, page = lockin(experiments_screen)
    first, _ = rows(screen, "sources")
    field = setting(first, "value").part("input")
    screen.focus_on(field)
    screen.shown.key(Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
    focus = screen.focus_id()
    typed = ""
    for char in "-0.5":
        typed += char
        screen.shown.type(char)
        screen.shown.wait_until(
            lambda: page.run.picks["sources"][0]["settings"]["value"] == typed, typed
        )
        field = setting(rows(screen, "sources")[0], "value").part("input")
        assert field.property("text") == typed and field.property(
            "cursorPosition"
        ) == len(typed)
        assert screen.focus_id() == focus


def test_a_wrong_setting_says_why_under_it(experiments_screen: Make) -> None:
    screen, page = lockin(experiments_screen)
    first, _ = rows(screen, "sources")
    segment(screen, setting(first, "use").part("input"), 0.5)
    first = rows(screen, "sources")[0]
    field = setting(first, "points").part("input")
    screen.focus_on(field)
    screen.shown.key(Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
    screen.shown.type("1")
    screen.shown.wait_until(
        lambda: "sources[0].points" in page.run.problems, "the problem"
    )
    screen.shown.wait_until(
        lambda: (
            setting(rows(screen, "sources")[0], "points").property("problem")
            == "at least 2"
        ),
        "the words",
    )
    screen.shown.wait_until(lambda: not page.run.canStart, "Start off")


# 3. how a pick ends, and what is kept on


def test_a_pick_that_can_end_two_ways_asks_and_a_keep_only_one_does_not(
    experiments_screen: Make,
) -> None:
    screen, page = lockin(experiments_screen)
    (lock,) = rows(screen, "lockin")
    assert not lock.part("atEndChoice").shown()  # a reference only keeps (R10)
    first, second = rows(screen, "sources")
    at_end = first.part("atEndChoice")
    assert (
        at_end.property("currentValue") == "zero"
    )  # the default while the form says nothing
    segment(screen, at_end, 0.75)
    screen.shown.wait_until(
        lambda: page.run.picks["sources"][0]["atEnd"] == "keep", "keep"
    )
    assert (
        rows(screen, "sources")[0].part("atEndChoice").property("currentValue")
        == "keep"
    )
    assert second.part("atEndChoice").property("currentValue") == "zero"
    # keys: Left on the focused row goes back to Zero
    screen.focus_on(rows(screen, "sources")[0].part("atEndChoice"))
    screen.shown.key(Qt.Key.Key_Left)
    screen.shown.wait_until(
        lambda: page.run.picks["sources"][0]["atEnd"] == "zero", "zero"
    )


def test_a_kept_channel_says_where_it_is_kept(experiments_screen: Make) -> None:
    screen, _ = lockin(experiments_screen)
    first, second = rows(screen, "sources")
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


def test_tab_goes_through_every_control_of_a_row_in_order(
    experiments_screen: Make,
) -> None:
    screen, _ = lockin(experiments_screen)
    screen.focus_on(box(rows(screen, "sources")[0]))
    names = [screen.focus_name()]
    for _ in range(5):
        screen.shown.tab()
        names.append(screen.focus_name())
    assert names == [
        "pickChannel",
        "pickRemove",
        "pickInput",  # use
        "pickInput",  # value
        "pickAtEnd",
        "pickChannel",  # the next pick
    ]


# 5. what is wrong, and what is refused


def test_a_problem_of_a_pick_and_of_a_list_shows_under_it(
    experiments_screen: Make,
) -> None:
    screen, page = lockin(experiments_screen)
    page.run._set(
        problems={
            "sources[1]": said(
                Problem("plugin-said", {"message": "Both sources on one axis."})
            ),
            "sources": said(Problem("too-many", {"max": 6})),
        }
    )
    screen.shown.wait_until(lambda: pick_problems(screen), "the problem")
    assert [p.property("text") for p in pick_problems(screen)] == [
        "Both sources on one axis."
    ]
    assert [p.property("text") for p in list_problems(screen)] == ["pick at most 6"]


def test_a_pick_the_bench_lost_says_it_is_not_on_the_bench(
    experiments_screen: Make,
) -> None:
    screen, page = lockin(experiments_screen)
    first, _ = rows(screen, "sources")
    segment(screen, setting(first, "use").part("input"), 0.5)  # a pick was made by hand
    view = bench_fake.lockin_form_view()
    kept = tuple(r for r in view.roles if r.name != "sources[1]")
    screen.show(replace(view, roles=kept), lambda: len(rows(screen, "sources")) == 2)
    second = rows(screen, "sources")[1]
    screen.shown.wait_until(
        lambda: second.part("problemLine").isVisible(), "the problem"
    )
    assert (
        second.part("problemLine").property("text")
        == "lockin1 · aux2 is not on the bench"
    )
    assert box(second).property("currentText") == "lockin1 · aux2"
    assert [p.property("text") for p in list_problems(screen)] == []
    screen.shown.wait_until(lambda: not page.run.canStart, "Start off")


def test_a_refused_pick_says_why_on_the_page(experiments_screen: Make) -> None:
    screen, page = lockin(experiments_screen)
    page.run.addPick("sources", "nowhere:x")
    screen.shown.wait_until(
        lambda: PageScreen(screen).handle("messageLine").shown(), "the message"
    )
    assert (
        PageScreen(screen).visible("messageLine").property("text")
        == "nowhere · x is not on the bench"
    )


def test_the_row_is_locked_while_the_form_is(experiments_screen: Make) -> None:
    screen, page = lockin(experiments_screen)
    page.run._set(locked=True)
    screen.shown.wait_until(
        lambda: not box(rows(screen, "sources")[0]).property("enabled"), "locked"
    )
    assert not rows(screen, "sources")[0].part("removeButton").property("enabled")
    screen.shown.key(Qt.Key.Key_Delete)
    assert len(channels(page, "sources")) == 2


def test_the_instruments_card_lists_only_the_channels_the_form_picks(
    experiments_screen: Make,
) -> None:
    screen, page = lockin(experiments_screen)
    assert role_names(page) == ["Lock-in", "Sources 1", "Sources 2", "Meter"]
    page.run.setPickChannel("meter", 0, "")
    screen.shown.wait_until(
        lambda: role_names(page) == ["Lock-in", "Sources 1", "Sources 2"],
        "no Meter",
    )
    page.run.removePick("sources", 0)
    screen.shown.wait_until(
        lambda: role_names(page) == ["Lock-in", "Sources 2"], "one source"
    )
    page.run.removePick("sources", 0)
    screen.shown.wait_until(lambda: role_names(page) == ["Lock-in"], "none")
    page.run.addPick("sources", "lockin1:aux2")
    screen.shown.wait_until(
        lambda: role_names(page) == ["Lock-in", "Sources 2"], "a source back"
    )


def test_the_paused_line_names_only_the_channels_the_form_picks(
    experiments_screen: Make,
) -> None:
    screen, page = lockin(experiments_screen)
    first = PageScreen(screen).visible("").property("pausedRoles").toVariant()
    assert {"Meter", "Sources 1"} <= {h["role"] for h in first}  # a reading each
    page.run.setPickChannel("meter", 0, "")
    for _ in range(2):
        page.run.removePick("sources", 0)
    screen.shown.wait_until(lambda: role_names(page) == ["Lock-in"], "none")
    paused = PageScreen(screen).visible("").property("pausedRoles")
    names = [h["role"] for h in paused.toVariant()]
    assert "Meter" not in names and not any(n.startswith("Sources") for n in names)


# 6. the columns line, and the form that has nothing to choose


def test_the_run_says_the_columns_it_writes(experiments_screen: Make) -> None:
    screen, _ = lockin(experiments_screen)
    assert (
        PageScreen(screen).visible("form.writesLine").property("text")
        == "Writes: gate, X, Y"
    )


def test_a_form_with_one_channel_roles_has_no_roles_card(
    experiments_screen: Make,
) -> None:
    screen = experiments_screen((FORM, offer("Resistance over time")), real_open=True)
    open_page(screen, FORM.ref)
    assert PageScreen(screen).present("rolesCard") == []
    assert not [
        r for b in blocks(screen) for r in b.part("pickRows").all() if r.shown()
    ]
    assert PageScreen(screen).present("form.writesLine") == []


def test_the_instruments_card_words_a_reading_channel_with_the_kinds_labels(
    experiments_screen: Make,
) -> None:
    screen, page = lockin(experiments_screen)
    names = role_names(page)
    lines = dict(zip(names, screen.readings(), strict=True))
    assert lines["Lock-in"] == "X 1.20 mV · Y 300 µV · R 1.20 mV · Phase 14.0 deg"
    assert lines["Sources 1"] == "set 0.500 V"  # a channel that is set keeps its words
