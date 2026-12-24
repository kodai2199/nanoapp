"""The Experiments section (M6 step 9, part A): the cards, their states and blockers in words, the keys,
the first focus, the header's main action. Italian is not asserted (filled by a later part); the plural
of the count line is matched loosely for the same reason (`%n experiment(s)` before translation)."""

from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import Qt


from tests.harness.screen import TEXT_SLACK
from tests.harness.experiments import blocked, ExperimentsScreen, Make, offer
from tests.harness.items import walk
from nanoapp_sdk.problem import Problem

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.instruments",
    "tests.harness.experiments",
)

TRANSFER = offer("Transfer curve", version="0.3.1")
RESISTANCE = offer(
    "Resistance over time",
    version="0.2.0",
    roles=(("probe", "SourceMeter"),),
    blockers=(Problem("missing-role", {"role": "probe", "kind": "SourceMeter"}),),
)
BROKEN = offer(
    "old-tools",
    version="",
    roles=(),
    problem=Problem("manifest", {"detail": "line 14"}),
)
LISTED = (TRANSFER, RESISTANCE, BROKEN)  # shown by name, the damaged one last


def stays_in_screen(screen: ExperimentsScreen) -> None:
    assert screen.shown.focus_item() is not None
    assert screen.inside(), screen.shown.focus_names()


def shows_details(screen: ExperimentsScreen, index: int) -> bool:
    """Whether some text on card `index` besides its name says the plugin (and version)."""
    card = screen.card(index)
    says = [
        str(i.property("text"))
        for i in walk(card.item(), "the card")
        if i.isVisible() and isinstance(i.property("text"), str)
    ]
    name = screen.says(index, "nameLabel")
    if name in says:
        says.remove(name)  # an unreadable plugin is named by its folder
    return str(card.property("details")) in says


# The cards.


def test_a_card_says_the_name_the_plugin_the_roles_and_one_status_line(
    experiments_screen: Make,
) -> None:
    screen = experiments_screen(LISTED)
    assert screen.cards() == 3
    assert screen.card_texts("nameLabel") == [
        "Resistance over time",
        "Transfer curve",
        "old-tools",
    ]
    # no plugin code name or version on the card: they are in its tooltip
    for index in range(3):
        assert not shows_details(screen, index)
    for index, tip in enumerate(("resistance-over-time 0.2.0", "transfer-curve 0.3.1")):
        assert screen.card(index).property("details") == tip
    assert screen.card_texts("rolesLabel") == [
        "Needs a probe (Source meter)",
        "Needs a gate and a drain (Source meter)",
    ]
    assert screen.status(0) == "probe needs a channel"
    assert screen.status(1) == "Ready"
    for index in range(3):
        assert screen.part(index, "statusLine").shown()


def test_the_header_names_the_project_and_counts_what_it_found(
    experiments_screen: Make,
) -> None:
    screen = experiments_screen(LISTED)
    header = screen.visible("header")
    assert header.property("title") == "Experiments"
    assert re.fullmatch(
        r"2 experiments?(\(s\))? found · 1 plugins?(\(s\))? cannot be read",
        str(header.property("subtitle")),
    )
    crumbs = header.property("crumbs").toVariant()
    assert crumbs[-1] == "Project: g"


def test_a_plugin_folder_is_a_link_that_shows_it_by_mouse_and_by_keys(
    experiments_screen: Make, monkeypatch: pytest.MonkeyPatch
) -> None:
    from nanoapp.bridges import settings

    shown: list[str] = []
    monkeypatch.setattr(
        settings, "open_folder", lambda folder: shown.append(str(folder)) or True
    )
    screen = experiments_screen(LISTED)
    folders = list(screen.experiments.pluginFolders)
    screen.click(screen.folder_links()[1])
    assert shown == [folders[1]]
    # Tab: the cards, the two links, Refresh
    screen.to_list()
    screen.press(Qt.Key.Key_Tab)
    assert screen.shown.focus_item().property("text") == folders[0]
    screen.press(Qt.Key.Key_Tab)
    screen.press(Qt.Key.Key_Return)
    assert shown == [folders[1], folders[1]]
    screen.press(Qt.Key.Key_Tab)
    assert screen.shown.focus_names()[0] == "refreshButton"
    screen.press(Qt.Key.Key_Backtab)
    screen.press(Qt.Key.Key_Backtab)
    screen.press(Qt.Key.Key_Space)
    assert shown[-1] == folders[0]


def fault_shown(screen: ExperimentsScreen) -> bool:
    return screen.part(2, "faultLabel").shown()


def test_a_damaged_plugin_says_so_and_has_details_by_mouse_and_by_keys(
    experiments_screen: Make,
) -> None:
    screen = experiments_screen(LISTED)
    # the tag says it cannot be opened; the line under it says why, once
    assert screen.says(2, "problemLabel") == "Manifest cannot be read"
    assert screen.says(2, "tagLabel") == "Cannot be opened"
    assert screen.status(2) == "Not listed as an experiment"
    assert screen.action(2) == "Details"
    assert not fault_shown(screen)
    screen.click(screen.part(2, "actionButton"))
    assert screen.action(2) == "Hide details"
    assert (
        screen.says(2, "faultLabel")
        == "Its manifest cannot be read. The manifest reader says: “line 14”"
    )
    assert screen.says(2, "fileLabel") == str(Path("/plugins/old-tools/pyproject.toml"))
    assert not screen.part(2, "problemLabel").shown()
    screen.click(screen.part(2, "actionButton"))
    assert screen.action(2) == "Details"
    # by keys: D on the focused card
    screen.press(Qt.Key.Key_End)
    screen.press(Qt.Key.Key_D)
    assert fault_shown(screen)
    screen.press(Qt.Key.Key_D)
    assert not fault_shown(screen)
    assert not shows_details(screen, 2)
    # it cannot be opened: Enter says so, and nothing is asked of the bridge
    screen.press(Qt.Key.Key_End)
    assert screen.current() == 2
    screen.press(Qt.Key.Key_Return)
    assert screen.opened == [] and screen.builds == []
    assert (
        screen.visible("messageBar").property("text")
        == "This experiment cannot be opened: its plugin is damaged"
    )
    assert not screen.visible("mainButton").property("enabled")
    stays_in_screen(screen)


# The first focus, the keys.


def test_the_first_focus_is_the_last_used_experiment_and_it_wears_the_tag(
    experiments_screen: Make,
) -> None:
    screen = experiments_screen(LISTED, last="Transfer curve")
    assert screen.experiments.lastUsed == TRANSFER.ref
    assert screen.current() == 0
    assert screen.card_texts("tagLabel") == ["Last run", "Cannot be opened"]
    assert screen.says(0, "tagLabel") == "Last run"
    assert screen.shown.focus_names()[0] == "experimentGrid"
    assert screen.main_text() == "Open Transfer curve"


def test_without_a_last_used_the_first_card_has_the_focus(
    experiments_screen: Make,
) -> None:
    screen = experiments_screen(LISTED)
    assert screen.current() == 0
    assert "Last run" not in screen.card_texts("tagLabel")
    assert screen.main_text() == "Open Resistance over time"


def test_enter_opens_the_experiment_and_a_blocked_one_still_opens(
    experiments_screen: Make,
) -> None:
    screen = experiments_screen(LISTED)
    screen.press(Qt.Key.Key_Return)  # blocked: its page says what stops Start
    assert screen.opened == [RESISTANCE.ref]
    screen.press(Qt.Key.Key_Right)
    screen.press(Qt.Key.Key_Return)
    assert screen.opened == [RESISTANCE.ref, TRANSFER.ref]
    assert screen.section() == "experiments"
    stays_in_screen(screen)


def test_the_header_action_opens_the_focused_experiment(
    experiments_screen: Make,
) -> None:
    screen = experiments_screen(LISTED, last="Resistance over time")
    screen.click(screen.visible("mainButton"))
    assert screen.opened == [RESISTANCE.ref]


def test_one_click_on_a_card_opens_the_experiment_and_the_card_has_no_open_link(
    experiments_screen: Make,
) -> None:
    screen = experiments_screen(LISTED)
    assert screen.action(1) == ""  # the card is the button
    assert screen.action(0) != ""  # a way out to the instruments stays
    screen.click(screen.card(0))
    assert screen.opened == [RESISTANCE.ref]
    assert screen.section() == "experiments"


# Refresh, nothing found, loading.


def test_no_experiment_found_names_the_folders_and_looks_again(
    experiments_screen: Make,
) -> None:
    screen = experiments_screen(())
    empty = screen.visible("emptyState")
    assert empty.property("title") == "No experiments installed yet"
    folders = list(screen.experiments.pluginFolders)
    assert empty.property("text") == (
        "Experiments come in plugins: put them in {} and {}.".format(*folders)
    )
    assert screen.visible("emptyOpenFolder").property("text") == "Open folder"
    assert screen.visible("emptyRefresh").property("text") == "Refresh"
    assert screen.cards() == 0
    assert screen.shown.focus_names()[0] == "emptyRefresh"
    asked: list = []
    screen.shown.bridges.navigator.opening.connect(lambda *sheet: asked.append(sheet))
    screen.press(Qt.Key.Key_Backtab)
    screen.press(Qt.Key.Key_Backtab)  # past "Open folder" to "New plugin…"
    assert screen.shown.focus_names()[0] == "emptyNewPlugin"
    screen.press(Qt.Key.Key_Space)
    screen.wait(
        lambda: asked == [("settings", {"newPlugin": True})], "the dialog asked for"
    )
    screen.wait(
        lambda: screen.shown.focus_names()[0] == "newPluginNameInput", "the dialog"
    )
    screen.press(Qt.Key.Key_Escape)
    screen.wait(lambda: screen.shown.focus_names()[0] == "newPlugin", "the page")
    screen.press(Qt.Key.Key_Escape)
    screen.wait(lambda: screen.shown.focus_names()[0] == "emptyNewPlugin", "back")
    screen.press(Qt.Key.Key_Tab)
    screen.press(Qt.Key.Key_Tab)
    assert screen.shown.focus_names()[0] == "emptyRefresh"
    before = screen.reads()
    screen.offer_now(LISTED)
    screen.press(Qt.Key.Key_Return)  # "Refresh" -> Experiments.reload()
    screen.wait(lambda: screen.reads() > before, "the offers read again")
    screen.wait(lambda: screen.cards() == 3, "the cards")
    assert screen.cards() == 3 and not screen.handle("emptyState").shown()
    screen.wait(lambda: screen.shown.focus_names()[:1] == ["experimentGrid"], "focus")
    stays_in_screen(screen)


def test_loading_says_so_until_the_offers_arrive(experiments_screen: Make) -> None:
    screen = experiments_screen(LISTED, slow=True)
    screen.wait(lambda: screen.experiments.loading, "loading")
    assert screen.cards() == 0
    assert screen.visible("loadingLine").property("text") == "Reading experiments…"
    assert screen.visible("header").property("subtitle") == "Reading experiments…"
    assert not screen.handle("emptyState").shown()
    screen.release.set()
    screen.wait(lambda: screen.cards() == 3, "the cards")
    assert not screen.handle("loadingLine").shown()
    screen.wait(lambda: screen.shown.focus_names()[0] == "experimentGrid", "focus")


# Preparing.

NOT_PREPARED = offer(
    "Unused plugin", blockers=(Problem("preparing", {"plugin": "unused-plugin"}),)
)


def test_a_not_prepared_experiment_is_prepared_when_asked_to_open(
    experiments_screen: Make,
) -> None:
    screen = experiments_screen((TRANSFER, NOT_PREPARED))
    assert screen.status(1) == "Plugin not prepared yet (first time only)"
    assert screen.action(1) == "Prepare"
    screen.press(Qt.Key.Key_Right)
    assert screen.main_text() == "Prepare Unused plugin"
    screen.press(Qt.Key.Key_Return)
    screen.wait(lambda: screen.builds == ["unused-plugin"], "the build")
    assert screen.opened == []
    stays_in_screen(screen)


def test_preparing_shows_the_time_it_has_taken_and_cancel_stops_it(
    experiments_screen: Make,
) -> None:
    screen = experiments_screen((TRANSFER, NOT_PREPARED))
    screen.experiments.clock = lambda: time.time() - 42  # it began 42 s ago
    screen.press(Qt.Key.Key_Right)
    screen.press(Qt.Key.Key_Return)
    screen.wait(lambda: screen.builds == ["unused-plugin"], "the build")
    head = "Preparing plugin (first time only) · 0:"
    screen.wait(lambda: screen.status(1).startswith(head), "the preparing line")
    first = int(screen.status(1)[len(head) :])
    assert first in (42, 43)
    assert screen.action(1) == "Cancel"
    assert screen.main_text() == "Preparing Unused plugin…"
    assert not screen.visible("mainButton").property("enabled")
    # the clock ticks (the timer of the screen, one second)
    screen.wait(
        lambda: int(screen.status(1)[len(head) :]) > first, "the clock to tick", 4000
    )
    # Enter on it again does nothing more
    screen.press(Qt.Key.Key_Return)
    assert screen.builds == ["unused-plugin"] and screen.opened == []
    done: list[tuple[Any, ...]] = []
    screen.experiments.done.connect(lambda *args: done.append(args))
    screen.click(screen.part(1, "actionButton"))
    screen.wait(lambda: done == [("cancelPrepare", NOT_PREPARED.ref)], "cancelled")
    screen.wait(
        lambda: screen.status(1) == "Plugin not prepared yet (first time only)",
        "the line back",
    )
    stays_in_screen(screen)


def test_preparing_says_what_uv_is_doing(experiments_screen: Make) -> None:
    from nanoapp_core.uvprogress import Progress

    screen = experiments_screen((TRANSFER, NOT_PREPARED))
    screen.press(Qt.Key.Key_Right)
    screen.press(Qt.Key.Key_Return)
    screen.wait(lambda: screen.builds == ["unused-plugin"], "the build")
    head = "Preparing plugin (first time only) · "
    for event, line in (
        (Progress("resolving"), "Resolving packages…"),
        (Progress("python", "cpython-3.14", "31.5MiB"), "Downloading Python (31.5MiB)"),
        (
            Progress("downloading", "numpy", "12.3MiB", 1, 4),
            "Downloading numpy (12.3MiB) · 1 of 4 done",
        ),
        (Progress("installing", done=4), "Installing packages…"),
    ):
        screen.experiments.on_progress("unused-plugin", event)
        screen.wait(lambda: screen.status(1).startswith(head + line + " · 0:"), line)


def test_the_prepare_link_prepares_without_moving_the_focus(
    experiments_screen: Make,
) -> None:
    screen = experiments_screen((TRANSFER, NOT_PREPARED))
    screen.click(screen.part(1, "actionButton"))
    screen.wait(lambda: screen.builds == ["unused-plugin"], "the build")
    assert screen.opened == []
    stays_in_screen(screen)


@pytest.mark.parametrize(
    ("code", "facts", "text"),
    [
        (
            "missing-role",
            {"role": "drain", "kind": "SourceMeter"},
            "drain needs a channel",
        ),
        (
            "output-not-zero",
            {"role": "gate", "value": 2.0},
            "gate is at 2.000 V: bring outputs to zero first",
        ),
        (
            "not-safe",
            {"role": "gate", "channel": "smu1:a"},
            "NOT safe: gate may still be live",
        ),
    ],
)
def test_a_blocker_that_the_instruments_can_clear_says_it_and_leads_to_the_instruments(
    experiments_screen: Make, code: str, facts: dict[str, Any], text: str
) -> None:
    screen = experiments_screen((blocked(code, facts),))
    assert screen.status(0) == text
    assert screen.action(0) == "Go to the instruments"
    screen.click(screen.part(0, "actionButton"))
    screen.wait(lambda: screen.section() == "instruments", "the Instruments section")


def test_a_run_going_leads_to_the_page_of_that_run(experiments_screen: Make) -> None:
    going = blocked("run-active", {"experiment": "Transfer curve"}, name="Other one")
    screen = experiments_screen((going, TRANSFER))
    assert screen.status(0) == "A run is going: Transfer curve"
    assert screen.action(0) == "Go to the run"
    screen.click(screen.part(0, "actionButton"))
    assert screen.opened == [TRANSFER.ref]


# Geometry.

LONG = "Transfer curve of a field effect transistor measured at low temperature"[:60]
LONG_PROBLEM = Problem(
    "manifest",
    {
        "detail": "line 14, expected a comma or a closing brace after the value of the entry "
        "called experiments. This plugin cannot be opened until it is fixed."
    },
)
LONG_BLOCK = blocked(
    "not-connected",
    {
        "role": "a very long role name",
        "instrument": "SIM::instrument-with-a-long-address",
    },
    name=LONG + "!",
)


def rect(
    screen: ExperimentsScreen, handle: Any, base: Any
) -> tuple[float, float, float, float]:
    box = handle.rect_in(base)
    return (box.left(), box.top(), box.right(), box.bottom())


def apart(a: tuple[float, ...], b: tuple[float, ...]) -> bool:
    return a[2] <= b[0] + 1 or b[2] <= a[0] + 1 or a[3] <= b[1] + 1 or b[3] <= a[1] + 1


@pytest.mark.parametrize("size", [(960, 600), (1120, 700), (1400, 800)])
def test_long_names_and_sentences_overlap_and_clip_nothing(
    experiments_screen: Make, size: tuple[int, int]
) -> None:
    long_roles = offer(
        "Many roles",
        roles=tuple((f"channel{n}", "SourceMeter") for n in range(1, 9)),
    )
    screen = experiments_screen(
        (
            offer(
                LONG,
                plugin="a-plugin-with-a-rather-long-name-indeed",
                version="12.345.6789",
            ),
            LONG_BLOCK,
            long_roles,
            offer("Broken with a long problem", problem=LONG_PROBLEM),
            TRANSFER,
        ),
        size=size,
        last="Many roles",
    )
    assert screen.current() == 0  # the last used
    for _ in range(2):
        screen.shown.settle()
        screen.shown.window.grabWindow()  # layouts are polished by the next frame
    for index in range(screen.cards()):
        card = screen.card(index)
        box = rect(screen, card, screen.card(index))
        parts = []
        for name in (
            "nameLabel",
            "tagLabel",
            "faultLabel",
            "rolesLabel",
            "problemLabel",
            "fileLabel",
            "statusLine",
            "actionButton",
        ):
            handle = card.part(name)
            if handle.shown():
                parts.append((name, handle))
        assert parts
        placed = []
        for name, handle in parts:
            mine = rect(screen, handle, card)
            assert mine[0] >= -1 and mine[1] >= -1, (index, name, mine)
            assert mine[2] <= box[2] + 1 and mine[3] <= box[3] + 1, (
                index,
                name,
                mine,
                box,
            )
            width, shown = handle.property("contentWidth"), handle.property("truncated")
            if width is not None and name != "statusLine":
                assert shown or width <= handle.width() + TEXT_SLACK, (index, name)
            high = handle.property("contentHeight")
            if high is not None and name != "statusLine":
                assert high <= handle.height() + TEXT_SLACK, (index, name)
            placed.append((name, mine))
        for first in range(len(placed)):
            for second in range(first + 1, len(placed)):
                assert apart(placed[first][1], placed[second][1]), (
                    index,
                    placed[first],
                    placed[second],
                )
    # the cards do not overlap each other
    grid = screen.visible("grid")
    boxes = [rect(screen, screen.card(i), grid) for i in range(screen.cards())]
    for first in range(len(boxes)):
        for second in range(first + 1, len(boxes)):
            assert apart(boxes[first], boxes[second]), (boxes[first], boxes[second])
    # the main action stays whole in the header
    main = screen.visible("mainButton")
    assert main.property("implicitWidth") <= main.width() + TEXT_SLACK
    stays_in_screen(screen)


# F3b item 7: nothing false in the list's lines.


def test_a_plugin_that_did_not_load_is_read_again_from_its_card(
    experiments_screen: Make,
) -> None:
    screen = experiments_screen([BROKEN])
    screen.experiments.shown = [dict(screen.experiments.shown[0], again=True)]
    asked = []
    screen.experiments.refusedProblem.connect(lambda name, _: asked.append(name))
    button = screen.part(0, "againButton")
    screen.wait(lambda: button.property("visible"), "the button")
    assert button.property("text") == "Prepare again"
    screen.shown.click(button)
    screen.wait(lambda: asked == ["prepare"], "the press")
    screen.press(Qt.Key.Key_Return)  # the keyboard's way, on the current card
    screen.wait(lambda: asked == ["prepare", "prepare"], "Enter")
