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
from nanoapp.bridges.base import said
from nanoapp_sdk.problem import Problem
from tests.bridges_support import act

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.bench",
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
LISTED = (TRANSFER, RESISTANCE, BROKEN)


def build_refused(cause: str, detail: str = "") -> dict[str, Any]:
    """What `prepareFailed` carries when the build of the environment of "plug" fails."""
    return said(
        Problem("environment", {"plugin": "plug", "cause": cause, "detail": detail})
    )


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
        "Transfer curve",
        "Resistance over time",
        "old-tools",
    ]
    # no plugin code name or version on the card: they are in its tooltip
    for index in range(3):
        assert not shows_details(screen, index)
    for index, tip in enumerate(("transfer-curve 0.3.1", "resistance-over-time 0.2.0")):
        assert screen.card(index).property("details") == tip
    assert screen.card_texts("rolesLabel") == [
        "Needs a gate and a drain (Source meter)",
        "Needs a probe (Source meter)",
    ]
    assert screen.status(0) == "Ready"
    assert screen.status(1) == "probe needs a channel"
    for index in range(3):
        assert screen.part(index, "statusLine").shown()


def test_the_roles_are_grouped_by_kind_in_the_order_declared(
    experiments_screen: Make,
) -> None:
    mixed = offer(
        "Mixed",
        roles=(("gate", "SourceMeter"), ("scope", "Raw"), ("drain", "SourceMeter")),
    )
    nothing = offer("Nothing", roles=())
    screen = experiments_screen((mixed, nothing))
    assert screen.card_texts("rolesLabel") == [
        "Needs a gate and a drain (Source meter); a scope (Raw)",
        "Needs no instrument",
    ]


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


def test_the_header_counts_the_plugins_that_cannot_be_used_by_cause(
    experiments_screen: Make,
) -> None:
    unsynced = offer(
        "ghost",
        roles=(),
        problem=Problem(
            "not-generated", {"ref": "a:b", "file": "a.py", "folder": "/p"}
        ),
    )
    twice = offer(
        "dup", roles=(), problem=Problem("duplicate", {"name": "dup", "other": "/q"})
    )
    screen = experiments_screen((TRANSFER, BROKEN, unsynced, twice))
    subtitle = str(screen.visible("header").property("subtitle"))
    assert subtitle == (
        "1 experiment found · 1 plugin cannot be read"
        " · 1 plugin needs its manifest synced · 1 plugin found twice"
    )
    # the tag says "cannot be opened"; the line under it says why, once
    assert screen.says(2, "problemLabel") == "Manifest not synced"
    assert screen.says(3, "problemLabel") == "Duplicate plugin"
    assert screen.says(2, "tagLabel") == "Cannot be opened"


def _bad_plugins(n: int) -> tuple[Any, ...]:
    """Offers with n plugins whose manifest is not synced and n found twice."""
    out: list[Any] = [TRANSFER]
    for i in range(n):
        out.append(
            offer(
                f"g{i}",
                roles=(),
                problem=Problem(
                    "not-generated", {"ref": "a:b", "file": "a.py", "folder": "/p"}
                ),
            )
        )
        out.append(
            offer(
                f"d{i}",
                roles=(),
                problem=Problem("duplicate", {"name": f"d{i}", "other": "/q"}),
            )
        )
    return tuple(out)


@pytest.mark.parametrize(
    ("n", "en", "it"),
    [
        (
            1,
            ("1 plugin needs its manifest synced", "1 plugin found twice"),
            (
                "1\u00a0plugin ha il manifesto da sincronizzare",
                "1\u00a0plugin è presente due volte",
            ),
        ),
        (
            2,
            ("2 plugins need their manifest synced", "2 plugins found twice"),
            (
                "2\u00a0plugin hanno il manifesto da sincronizzare",
                "2\u00a0plugin sono presenti due volte",
            ),
        ),
    ],
)
def test_the_header_counts_read_in_both_languages_with_one_and_two(
    experiments_screen: Make, n: int, en: tuple[str, ...], it: tuple[str, ...]
) -> None:
    screen = experiments_screen(_bad_plugins(n))
    subtitle = str(screen.visible("header").property("subtitle"))
    for text in en:
        assert text in subtitle
    assert "(s)" not in subtitle
    act(screen.shown.bridges.language, "setLanguage", code="it")
    screen.wait(
        lambda: it[0] in str(screen.visible("header").property("subtitle")),
        "the header in Italian",
    )
    subtitle = str(screen.visible("header").property("subtitle"))
    for text in it:
        assert text in subtitle
    assert "(s)" not in subtitle


def test_the_plugin_folders_are_named_under_the_cards(
    experiments_screen: Make,
) -> None:
    screen = experiments_screen(LISTED)
    folders = list(screen.experiments.pluginFolders)
    assert len(folders) == 2
    assert screen.visible("foldersText").property("text") == "Plugins are looked for in"
    assert [str(h.property("text")) for h in screen.folder_links()] == folders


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
    screen = experiments_screen(LISTED, last="Resistance over time")
    assert screen.experiments.lastUsed == RESISTANCE.ref
    assert screen.current() == 1
    assert screen.card_texts("tagLabel") == ["Last run", "Cannot be opened"]
    assert screen.says(1, "tagLabel") == "Last run"
    assert screen.shown.focus_names()[0] == "experimentGrid"
    assert screen.main_text() == "Open Resistance over time"


def test_without_a_last_used_the_first_card_has_the_focus(
    experiments_screen: Make,
) -> None:
    screen = experiments_screen(LISTED)
    assert screen.current() == 0
    assert "Last run" not in screen.card_texts("tagLabel")
    assert screen.main_text() == "Open Transfer curve"


def test_the_arrows_move_and_the_header_action_follows_the_focus(
    experiments_screen: Make,
) -> None:
    screen = experiments_screen(
        (TRANSFER, RESISTANCE, offer("Third one"), offer("Fourth one"))
    )
    columns = screen.columns()
    assert columns >= 2
    screen.press(Qt.Key.Key_Right)
    assert screen.current() == 1 and screen.main_text() == "Open Resistance over time"
    screen.press(Qt.Key.Key_Left)
    assert screen.current() == 0
    screen.press(Qt.Key.Key_End)
    assert screen.current() == 3 and screen.main_text() == "Open Fourth one"
    screen.press(Qt.Key.Key_Up)
    assert screen.current() == 3 - columns
    screen.press(Qt.Key.Key_Home)
    assert screen.current() == 0
    screen.press(Qt.Key.Key_Down)
    assert screen.current() == min(columns, 3)
    stays_in_screen(screen)


def test_enter_opens_the_experiment_and_a_blocked_one_still_opens(
    experiments_screen: Make,
) -> None:
    screen = experiments_screen(LISTED)
    screen.press(Qt.Key.Key_Return)
    assert screen.opened == [TRANSFER.ref]
    screen.press(Qt.Key.Key_Right)
    screen.press(Qt.Key.Key_Return)  # blocked: its page says what stops Start
    assert screen.opened == [TRANSFER.ref, RESISTANCE.ref]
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
    assert screen.action(0) == ""  # the card is the button
    assert screen.action(1) != ""  # a way out to the bench stays
    screen.click(screen.card(1))
    assert screen.opened == [RESISTANCE.ref]
    assert screen.section() == "experiments"


def test_tab_goes_from_the_header_action_to_the_list_and_on_to_look_again(
    experiments_screen: Make,
) -> None:
    screen = experiments_screen(LISTED)
    screen.press(Qt.Key.Key_Tab)
    assert screen.shown.focus_names()[0] == "pluginFolderLink"
    screen.press(Qt.Key.Key_Tab, Qt.Key.Key_Tab)
    assert screen.shown.focus_names()[0] == "refreshButton"
    screen.press(Qt.Key.Key_Backtab, Qt.Key.Key_Backtab, Qt.Key.Key_Backtab)
    assert screen.shown.focus_names()[0] == "experimentGrid"
    screen.press(
        Qt.Key.Key_Backtab
    )  # the filter field sits between the list and the header action
    assert screen.shown.focus_names()[0] == "experimentsFindInput"
    screen.press(Qt.Key.Key_Backtab)
    assert screen.shown.focus_names()[0] == "mainButton"
    screen.press(Qt.Key.Key_Return)
    assert screen.opened == [TRANSFER.ref]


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
    before = screen.reads()
    screen.offer_now(LISTED)
    screen.press(Qt.Key.Key_Return)  # "Refresh" -> Experiments.reload()
    screen.wait(lambda: screen.reads() > before, "the offers read again")
    screen.wait(lambda: screen.cards() == 3, "the cards")
    assert screen.cards() == 3 and not screen.handle("emptyState").shown()
    screen.wait(lambda: screen.shown.focus_names()[:1] == ["experimentGrid"], "focus")
    stays_in_screen(screen)


def test_the_look_again_link_under_the_cards_reads_the_offers_again(
    experiments_screen: Make,
) -> None:
    screen = experiments_screen(LISTED)
    before = screen.reads()
    screen.click(screen.visible("refreshButton"))
    screen.wait(lambda: screen.reads() > before, "the offers read again")
    assert screen.cards() == 3
    assert screen.current() == 0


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
    "Fresh plugin", blockers=(Problem("preparing", {"plugin": "fresh-plugin"}),)
)


def test_a_not_prepared_experiment_is_prepared_when_asked_to_open(
    experiments_screen: Make,
) -> None:
    screen = experiments_screen((TRANSFER, NOT_PREPARED))
    assert screen.status(1) == "Plugin not prepared yet (first time only)"
    assert screen.action(1) == "Prepare"
    screen.press(Qt.Key.Key_Right)
    assert screen.main_text() == "Prepare Fresh plugin"
    screen.press(Qt.Key.Key_Return)
    screen.wait(lambda: screen.builds == ["fresh-plugin"], "the build")
    assert screen.opened == []
    stays_in_screen(screen)


def test_preparing_shows_the_time_it_has_taken_and_cancel_stops_it(
    experiments_screen: Make,
) -> None:
    screen = experiments_screen((TRANSFER, NOT_PREPARED))
    screen.experiments.clock = lambda: time.time() - 42  # it began 42 s ago
    screen.press(Qt.Key.Key_Right)
    screen.press(Qt.Key.Key_Return)
    screen.wait(lambda: screen.builds == ["fresh-plugin"], "the build")
    head = "Preparing plugin (first time only) · 0:"
    screen.wait(lambda: screen.status(1).startswith(head), "the preparing line")
    first = int(screen.status(1)[len(head) :])
    assert first in (42, 43)
    assert screen.action(1) == "Cancel"
    assert screen.main_text() == "Preparing Fresh plugin…"
    assert not screen.visible("mainButton").property("enabled")
    # the clock ticks (the timer of the screen, one second)
    screen.wait(
        lambda: int(screen.status(1)[len(head) :]) > first, "the clock to tick", 4000
    )
    # Enter on it again does nothing more
    screen.press(Qt.Key.Key_Return)
    assert screen.builds == ["fresh-plugin"] and screen.opened == []
    done: list[tuple[Any, ...]] = []
    screen.experiments.done.connect(lambda *args: done.append(args))
    screen.click(screen.part(1, "actionButton"))
    screen.wait(lambda: done == [("cancelPrepare", NOT_PREPARED.ref)], "cancelled")
    screen.wait(
        lambda: screen.status(1) == "Plugin not prepared yet (first time only)",
        "the line back",
    )
    stays_in_screen(screen)


def test_the_prepare_link_prepares_without_moving_the_focus(
    experiments_screen: Make,
) -> None:
    screen = experiments_screen((TRANSFER, NOT_PREPARED))
    screen.click(screen.part(1, "actionButton"))
    screen.wait(lambda: screen.builds == ["fresh-plugin"], "the build")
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
            "wrong-kind",
            {"role": "gate", "kind": "SourceMeter", "bound": "Raw"},
            "gate needs this kind of instrument: Source meter (not Raw)",
        ),
        (
            "not-connected",
            {"role": "gate", "instrument": "smu1"},
            "smu1 is not connected",
        ),
        ("limits-incomplete", {"role": "gate"}, "gate has incomplete limits"),
        ("no-limits", {"role": "gate"}, "gate has no limits"),
        (
            "output-not-zero",
            {"role": "gate", "value": 2.0},
            "gate is at 2.000 V: bring outputs to zero first",
        ),
        ("bench-busy", {}, "The bench is busy"),
        (
            "not-safe",
            {"role": "gate", "channel": "smu1:a"},
            "NOT safe: gate may still be live",
        ),
    ],
)
def test_a_blocker_that_the_bench_can_clear_says_it_and_leads_to_the_bench(
    experiments_screen: Make, code: str, facts: dict[str, Any], text: str
) -> None:
    screen = experiments_screen((blocked(code, facts),))
    assert screen.status(0) == text
    assert screen.action(0) == "Go to the bench"
    screen.click(screen.part(0, "actionButton"))
    screen.wait(lambda: screen.section() == "bench", "the Bench section")


def test_a_run_going_leads_to_the_page_of_that_run(experiments_screen: Make) -> None:
    going = blocked("run-active", {"experiment": "Transfer curve"}, name="Other one")
    screen = experiments_screen((going, TRANSFER))
    assert screen.status(0) == "A run is going: Transfer curve"
    assert screen.action(0) == "Go to the run"
    screen.click(screen.part(0, "actionButton"))
    assert screen.opened == [TRANSFER.ref]


@pytest.mark.parametrize(
    ("code", "facts", "text"),
    [
        ("unknown-experiment", {}, "This experiment is not there any more"),
        ("closed", {}, "The bench is not open."),
        ("unavailable", {"detail": "No uv here"}, "No uv here"),
        ("unavailable", {}, "Runs are not available"),
    ],
)
def test_a_blocker_with_no_way_out_says_it_and_offers_none(
    experiments_screen: Make, code: str, facts: dict[str, Any], text: str
) -> None:
    screen = experiments_screen((blocked(code, facts),))
    assert screen.status(0) == text
    assert screen.action(0) == ""  # the card is the way in: one click opens its page


def test_only_the_first_blocker_is_said(experiments_screen: Make) -> None:
    many = offer(
        "Many",
        blockers=(
            Problem("not-connected", {"role": "gate", "instrument": "smu1"}),
            Problem("no-limits", {"role": "gate"}),
        ),
    )
    screen = experiments_screen((many,))
    assert screen.status(0) == "smu1 is not connected"


def test_the_status_tone_follows_what_stops_the_experiment(
    experiments_screen: Make,
) -> None:
    screen = experiments_screen(
        (
            TRANSFER,
            RESISTANCE,
            blocked("not-safe", {"role": "gate", "channel": "smu1:a"}),
            BROKEN,
        )
    )
    tones = [str(screen.part(i, "statusLine").property("status")) for i in range(4)]
    assert tones == ["ok", "warn", "bad", "bad"]


def test_a_refusal_of_the_bridge_is_said_on_the_screen(
    experiments_screen: Make,
) -> None:
    screen = experiments_screen(LISTED)
    screen.experiments.prepareFailed.emit("plug", build_refused("uv-missing"))
    screen.wait(
        lambda: (
            screen.visible("messageBar").property("text")
            == "The plugin “plug” could not be prepared. uv is not installed, and NanoApp needs it to prepare a plugin."
        ),
        "the refusal",
    )
    screen.experiments.prepareFailed.emit(
        "plug", build_refused("build-failed", "no network")
    )
    screen.wait(
        lambda: (
            screen.visible("messageBar").property("text")
            == "The plugin “plug” could not be prepared. The plugin’s environment could not be built. uv says: “no network”"
        ),
        "the second refusal",
    )
    screen.experiments.refusedProblem.emit(
        "open", said(Problem("unknown-experiment", {"experiment": "x"}))
    )
    screen.wait(
        lambda: (
            screen.visible("messageBar").property("text")
            == "This experiment is not there any more"
        ),
        "the third",
    )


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
    assert screen.current() == 2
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


@pytest.mark.parametrize("size", [(960, 600), (1400, 800)])
def test_the_focus_stays_on_the_screen_after_each_action(
    experiments_screen: Make, size: tuple[int, int]
) -> None:
    screen = experiments_screen((TRANSFER, NOT_PREPARED, BROKEN), size=size)
    for key in (Qt.Key.Key_Right, Qt.Key.Key_Return, Qt.Key.Key_End, Qt.Key.Key_Return):
        screen.press(key)
        stays_in_screen(screen)
    screen.click(screen.visible("refreshButton"))
    screen.wait(lambda: screen.reads() > 1, "reload")
    stays_in_screen(screen)
    screen.click(screen.part(1, "actionButton"))
    screen.wait(lambda: screen.builds == ["fresh-plugin"], "the build")
    screen.shown.settle()
    assert screen.shown.focus_item() is not None


# F3b item 7: nothing false in the list's lines.


def test_no_folder_list_known_gives_no_line_about_folders(
    experiments_screen: Make, monkeypatch: pytest.MonkeyPatch
) -> None:
    from nanoapp.bridges.experiments import Experiments

    monkeypatch.setattr(Experiments, "_plugin_places", lambda self: [])
    screen = experiments_screen(LISTED)
    assert screen.cards() == 3
    assert not screen.handle("foldersLine").shown()
    assert screen.visible("refreshButton").property("visible")


def test_the_header_does_not_repeat_the_empty_states_sentence(
    experiments_screen: Make,
) -> None:
    from tests.harness.items import walk

    screen = experiments_screen(())
    assert (
        screen.visible("emptyState").property("title") == "No experiments installed yet"
    )
    said = [
        i
        for i in walk(screen.root(), "the screen")
        if i.isVisible() and i.property("text") == "No experiments installed yet"
    ]
    assert len(said) == 1  # the empty state's own title, not the header's subtitle


def test_the_empty_state_opens_the_plugin_folder_by_mouse_and_by_keys(
    experiments_screen: Make, monkeypatch: pytest.MonkeyPatch
) -> None:
    from nanoapp.bridges import settings

    shown: list[str] = []
    monkeypatch.setattr(
        settings, "open_folder", lambda folder: shown.append(str(folder)) or True
    )
    screen = experiments_screen(())
    first = list(screen.experiments.pluginFolders)[0]
    screen.click(screen.visible("emptyOpenFolder"))
    assert shown == [first]
    screen.press(Qt.Key.Key_Tab)
    assert screen.shown.focus_names()[0] == "emptyRefresh"
    screen.press(Qt.Key.Key_Backtab)
    assert screen.shown.focus_names()[0] == "emptyOpenFolder"
    screen.press(Qt.Key.Key_Return)
    assert shown == [first, first]


def test_the_empty_state_says_plainly_when_no_folder_is_known(
    experiments_screen: Make, monkeypatch: pytest.MonkeyPatch
) -> None:
    from nanoapp.bridges.experiments import Experiments

    monkeypatch.setattr(Experiments, "_plugin_places", lambda self: [])
    screen = experiments_screen(())
    assert screen.visible("emptyState").property("text") == (
        "Experiments come in plugins, and no plugins folder exists yet."
    )
    assert not screen.handle("emptyOpenFolder").shown()  # nothing to open
    assert screen.visible("emptyRefresh").property("visible")


def test_a_refusal_is_worded_again_when_the_language_changes(
    experiments_screen: Make,
) -> None:
    """The message keeps the refusal's words in every language, not one sentence."""
    screen = experiments_screen(LISTED)
    language = screen.shown.bridges.language
    screen.experiments.prepareFailed.emit(
        "plug", build_refused("build-failed", "no network")
    )
    screen.wait(
        lambda: (
            screen.visible("messageBar").property("text")
            == "The plugin “plug” could not be prepared. The plugin’s environment could not be built. uv says: “no network”"
        ),
        "the refusal in English",
    )
    act(language, "setLanguage", code="it")
    screen.wait(
        lambda: (
            screen.visible("messageBar").property("text")
            == "Il plugin “plug” non si è potuto preparare. Non si è potuto costruire l’ambiente del plugin. uv riporta: “no network”"
        ),
        "the refusal in Italian",
    )
    act(language, "setLanguage", code="en")
    screen.wait(
        lambda: str(screen.visible("messageBar").property("text")).startswith(
            "The plugin “plug” could not"
        ),
        "and back",
    )


def test_the_lock_file_has_one_name_in_italian(experiments_screen: Make) -> None:
    screen = experiments_screen(LISTED)
    act(screen.shown.bridges.language, "setLanguage", code="it")
    screen.experiments.prepareFailed.emit("plug", build_refused("lock-outdated"))
    screen.wait(
        lambda: (
            screen.visible("messageBar").property("text")
            == "Il plugin “plug” non si è potuto preparare. Il file di blocco del plugin non è aggiornato. Chiederne uno nuovo al suo autore, oppure eseguire “uv lock” nella sua cartella, poi prepararlo di nuovo."
        ),
        "the outdated lock",
    )
    screen.experiments.prepareFailed.emit("plug", build_refused("lock-missing"))
    screen.wait(
        lambda: (
            screen.visible("messageBar").property("text")
            == "Il plugin “plug” non si è potuto preparare. Il plugin non ha un file di blocco. Chiederlo al suo autore, oppure eseguire “uv lock” nella sua cartella, poi prepararlo di nuovo."
        ),
        "the missing lock",
    )


@pytest.mark.parametrize("size", [(1120, 720), (960, 600)])
@pytest.mark.parametrize("lang", ["en", "it"])
def test_the_header_reads_every_cause_whole_at_both_sizes(
    experiments_screen: Make, size: tuple[int, int], lang: str
) -> None:
    other = offer(
        "elsewhere",
        roles=(),
        problem=Problem(
            "wrong-system",
            {"plugin": "elsewhere", "system": "win32", "systems": ["linux"]},
        ),
    )
    screen = experiments_screen((*_bad_plugins(12), BROKEN, other), size=size)
    if lang == "it":
        act(screen.shown.bridges.language, "setLanguage", code="it")
        screen.wait(
            lambda: "trovato" in str(screen.visible("header").property("subtitle")),
            "Italian",
        )
    for _ in range(2):
        screen.shown.settle()
    subtitle = str(screen.visible("header").property("subtitle"))
    label = screen.visible("header.subtitleHead")
    assert label.property("text") == subtitle
    assert label.property("truncated") is False  # no cause is cut, or lost
    assert label.property("contentHeight") > 0
    assert label.property("contentWidth") <= label.property("width") + TEXT_SLACK
    assert subtitle.count(" · ") >= 4  # the found line and all four causes
