"""The bench screen, the last round: what a driver needs, the elapsed time of a preparing driver, looking
again, the bench commands of the finder, "set to 2 V" and the Simulated tag everywhere, the wording of an
accepted role, incomplete limits, and the hints of the status line packed at the left."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import pytest
from tools.fakes import bench as bench_fake
from PySide6.QtCore import Qt

from tests.harness.bench import BenchScreen, Make, open_add, ready, searches
from tests.harness.screen import accessible
from tests.bridges_support import until

pytest_plugins = ("tests.bridges_support", "tests.harness.bench")


NEED = "NI-VISA: the vendor driver https://www.ni.com/visa"
TOKEN = (
    16 + 4
)  # the gap between two hints, and the status line's side margin: Theme.space4 + Theme.space1


def language(screen: BenchScreen, code: str) -> None:
    screen.handle("shell.nav.languageSwitch").activated.emit(code)
    until(lambda: screen.shown.bridges.language.snapshot["language"] == code, what=code)
    screen.shown.settle()


def live_line(screen: BenchScreen, role: str) -> str:
    return screen.card(role).part("liveLine").property("text")


def row_tags(screen: BenchScreen, index: int) -> list[str]:
    """The texts of the visible tags of the `index`-th found row (plain data, found just now)."""
    row = screen.shown_in("popups.addSheet.found")[index]
    tag = row.part("simulatedTag")
    return [tag.property("text")] if tag.shown() else []


# --- what a driver needs -----------------------------------------------------------------------------


def choose_driver(screen: BenchScreen, driver: str) -> None:
    """Choose `driver` in the sheet's box with the keyboard, as a user does (Down through the list)."""
    box = screen.field(screen.visible("popups.addSheet.driverChoice"))
    screen.focus_on(box)

    def chosen() -> Any:
        return screen.handle("popups.addSheet").property("driver")

    for key in (Qt.Key.Key_Down, Qt.Key.Key_Up):  # down the list, then back up it
        for _ in range(len(screen.bench.drivers)):
            if chosen() == driver:
                return
            screen.key(key)
    assert chosen() == driver, driver


def test_a_driver_chosen_in_the_add_sheet_says_what_it_needs(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, bench_fake.needs_view())
    sheet = open_add(screen)
    assert sheet.property("driver") == "visa-raw"
    assert (
        screen.handle("popups.addSheet.driverNeeds").property("text") == f"Needs {NEED}"
    )
    choose_driver(screen, "sim-source-meter")  # a driver that needs nothing
    screen.shown.settle()
    assert not screen.handle("popups.addSheet.driverNeeds").shown()
    choose_driver(screen, "visa-raw")
    screen.shown.settle()
    language(screen, "it")
    assert (
        screen.handle("popups.addSheet.driverNeeds").property("text")
        == f"Richiede {NEED}"
    )
    assert screen.shown.warnings == []


def test_an_instrument_that_is_not_reachable_says_what_its_driver_needs(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, bench_fake.needs_view())
    card = screen.instrument("smu2")
    assert card.property("statusText") == "Not reachable: NI-VISA is not installed"
    assert card.property("statusNote") == f"Needs {NEED}"
    description = accessible(card, "Description")
    assert "Not reachable: NI-VISA is not installed" in description
    assert f"Needs {NEED}" in description
    assert screen.instrument("smu1").property("statusNote") == ""  # needs nothing
    language(screen, "it")
    assert screen.instrument("smu2").property("statusNote") == f"Richiede {NEED}"


def test_a_reachable_instrument_does_not_show_what_its_driver_needs(
    bench_screen: Make,
) -> None:
    base = bench_fake.needs_view()
    lost = replace(base.instruments[1], state="connected", reason=None, channels=())
    screen = ready(bench_screen, replace(base, instruments=(base.instruments[0], lost)))
    assert screen.instrument("smu2").property("statusNote") == ""


def test_an_instrument_that_is_not_reachable_and_needs_nothing_adds_nothing(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, bench_fake.attention_view())
    assert screen.instrument("smu2").property("statusNote") == ""


# --- the elapsed time of a preparing driver ----------------------------------------------------------


def test_a_preparing_driver_shows_the_elapsed_time_and_the_timer_runs_only_then(
    bench_screen: Make,
) -> None:
    now = [1000.0]
    screen = ready(bench_screen, bench_fake.preparing_view(), clock=lambda: now[0])
    card = screen.instrument("smu1")
    timer = screen.handle("preparingTimer")
    assert timer.property("running") is True
    assert card.property("statusText") == "Preparing (first time only) · 0:00"
    now[0] = 1042.0
    screen.shown.wait_until(
        lambda: card.property("statusText").endswith("· 0:42"), "the elapsed time", 8000
    )
    now[0] = 1125.0
    screen.shown.wait_until(
        lambda: card.property("statusText").endswith("· 2:05"), "two minutes", 8000
    )
    language(screen, "it")
    assert card.property("statusText").startswith("Preparazione (solo la prima volta)")
    screen.show(bench_fake.view())  # connected: nothing counts any more
    assert timer.property("running") is False
    assert screen.instrument("smu1").property("statusText") == "Connesso"
    assert screen.shown.warnings == []


def test_the_elapsed_time_counts_from_when_the_state_began(bench_screen: Make) -> None:
    now = [500.0]
    screen = ready(bench_screen, bench_fake.view(), clock=lambda: now[0])
    now[0] = 530.0
    screen.show(bench_fake.preparing_view())  # preparing begins now, at 530
    now[0] = 545.0
    card = screen.instrument("smu1")
    screen.shown.wait_until(
        lambda: card.property("statusText").endswith("· 0:15"), "15 seconds", 8000
    )


@pytest.mark.parametrize(
    ("seconds", "text"), [(9.9, "0:09"), (60, "1:00"), (125, "2:05"), (3600, "60:00")]
)
def test_the_elapsed_time_is_minutes_and_seconds(
    bench_screen: Make, seconds: float, text: str
) -> None:
    now = [1000.0]
    screen = ready(bench_screen, bench_fake.preparing_view(), clock=lambda: now[0])
    now[0] = 1000.0 + seconds
    card = screen.instrument("smu1")
    screen.shown.wait_until(
        lambda: card.property("statusText").endswith(f"· {text}"), text, 8000
    )


# --- looking again, and the finder ------------------------------------------------------------------


def test_look_again_reads_the_plugin_folders_again(bench_screen: Make) -> None:
    screen = ready(bench_screen, bench_fake.nodriver_view(), simulated=False)
    assert len(screen.fake.made) == 1
    first = screen.live
    screen.shown.click(screen.handle("banners.refreshButton"))
    until(
        lambda: len(screen.fake.made) == 2 and screen.bench.active, what="a new bench"
    )
    assert first.closed.is_set() and screen.live is not first
    assert screen.shown.bridges.shell.project != ""  # the project was not left
    assert screen.shown.warnings == []


def test_look_again_is_there_only_when_there_is_no_driver(bench_screen: Make) -> None:
    screen = ready(bench_screen, bench_fake.empty_view())
    assert not screen.handle("banners.refreshButton").shown()
    screen.show(bench_fake.nodriver_view())
    assert screen.handle("banners.refreshButton").shown()
    language(screen, "it")
    assert screen.handle("banners.refreshButton").property("text") == "Aggiorna"


COMMANDS = [
    ("Add instrument", "bench-add"),
    ("Search for instruments", "bench-search"),
    ("Connect all", "bench-connect"),
    ("Disconnect all", "bench-disconnect"),
    ("All outputs to 0 V", "bench-zero"),
]


def run_command(screen: BenchScreen, title: str) -> None:
    """Run a command of the finder as a person does: open it, type the title, Enter."""
    screen.ctrl(Qt.Key.Key_F)
    screen.open_at("shell.finder")
    screen.shown.type(title)
    screen.shown.settle()
    screen.key(Qt.Key.Key_Return)


@pytest.mark.parametrize(
    ("title", "call"),
    [
        ("Connect all", ("connect", None)),
        ("Disconnect all", ("disconnect", None)),
        ("All outputs to 0 V", ("zero",)),
    ],
)
def test_the_finder_commands_that_act_on_the_instruments_reach_the_bench(
    bench_screen: Make, title: str, call: tuple[Any, ...]
) -> None:
    screen = ready(bench_screen, bench_fake.attention_view())
    run_command(screen, title)
    until(lambda: call in screen.live.calls, what=f"{call} from {title!r}")
    assert screen.shown.warnings == []


def test_the_finder_command_add_instrument_opens_the_sheet(bench_screen: Make) -> None:
    screen = ready(bench_screen, bench_fake.attention_view())
    assert screen.handle("popups.addSheet").property("opened") is False
    run_command(screen, "Add instrument")
    screen.open_at("popups.addSheet")
    assert screen.shown.warnings == []


def test_the_finder_command_search_opens_the_sheet_and_searches(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, bench_fake.attention_view())
    assert searches(screen) == 0
    run_command(screen, "Search for instruments")
    screen.open_at("popups.addSheet")
    until(lambda: searches(screen) >= 1, what="the search")


def test_bench_commands_exist_only_while_a_bench_is_active(bench_screen: Make) -> None:
    screen = ready(bench_screen, bench_fake.attention_view())
    finder = screen.shown.bridges.finder
    titles = [t for t, _ in COMMANDS]

    def ids() -> dict[str, str]:
        found = {}
        for title in titles:
            for entry in finder.find(title):
                if entry["kind"] == "command" and entry["title"] == title:
                    found[title] = entry["command"]
        return found

    assert sorted(ids()) == sorted(titles)
    assert set(ids().values()) == {
        "bench-add",
        "bench-search",
        "bench-connect",
        "bench-disconnect",
        "bench-zero",
    }
    left: list[int] = []
    screen.bench.left.connect(lambda: left.append(1))
    screen.bench.leave()
    until(lambda: left, what="left")
    screen.shown.settle()
    assert ids() == {}


# --- "set to 2 V" -------------------------------------------------------------------------------------


def test_a_channel_away_from_zero_says_set_to_and_one_at_zero_says_live(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, bench_fake.away_view())
    assert live_line(screen, "gate") == "set to 2.000 V"
    assert live_line(screen, "drain") == "live · 13:02:14"  # nothing was set by hand
    language(screen, "it")
    assert live_line(screen, "gate") == "impostato a 2.000 V"
    assert live_line(screen, "drain") == "in diretta · 13:02:14"


def test_away_is_the_cores_word_not_the_text_of_the_number(bench_screen: Make) -> None:
    base = bench_fake.view()
    gate, drain = base.roles
    tiny = replace(
        gate, output=0.0004
    )  # the text reads "0.000", and the channel is away from zero
    screen = ready(bench_screen, replace(base, roles=(tiny, drain)))
    assert live_line(screen, "gate") == "set to 0.000 V"
    screen.show(
        replace(base, roles=(replace(gate, output=0.0), drain)),
        lambda: live_line(screen, "gate").startswith("live"),
        "the gate line to say live",
    )
    screen.show(
        replace(base, roles=(replace(gate, output=None), drain)),
        lambda: live_line(screen, "gate").startswith("live"),
        "the gate line to say live again",
    )


def test_a_walking_channel_says_where_it_goes_not_set_to(bench_screen: Make) -> None:
    screen = ready(bench_screen, bench_fake.walking_view())
    assert live_line(screen, "gate") == "going to 2 V · about 4 s"


def test_the_zero_button_follows_the_bridge(bench_screen: Make) -> None:
    screen = ready(bench_screen)
    assert screen.handle("header.zeroButton").property("enabled") is True
    base = bench_fake.view()
    gone = replace(base.instruments[0], state="not reachable", channels=())
    screen.show(replace(base, instruments=(gone,), ready=False, next="connect"))
    assert screen.shown.bridges.bench.canZero is False
    assert screen.handle("header.zeroButton").property("enabled") is False


# --- the Simulated tag everywhere ------------------------------------------------------------------


def choice_texts(screen: BenchScreen, role: str) -> list[str]:
    card = screen.card(role)
    return [c["text"] for c in card.property("choices").toVariant()]


def test_the_channel_choices_of_a_simulated_instrument_end_with_the_tag(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen)
    assert choice_texts(screen, "gate") == [
        "None",
        "smu1 · channel a · Simulated",
        "smu1 · channel b (drain) · Simulated",
    ]
    language(screen, "it")
    assert choice_texts(screen, "gate")[1] == "smu1 · canale a · Simulato"


def test_the_channel_choices_of_a_real_instrument_have_no_tag(
    bench_screen: Make,
) -> None:
    base = bench_fake.view()
    real = replace(base.instruments[0], simulated=False)
    screen = ready(bench_screen, replace(base, instruments=(real,)))
    assert choice_texts(screen, "gate") == [
        "None",
        "smu1 · channel a",
        "smu1 · channel b (drain)",
    ]
    assert screen.instrument("smu1").property("tag") == ""


def test_the_found_rows_and_the_driver_choices_of_the_add_sheet_carry_the_tag(
    bench_screen: Make,
) -> None:
    base = bench_fake.add_view()
    found = (base.search.found[0], replace(base.search.found[1], simulated=False))
    view = replace(base, search=replace(base.search, found=found))
    screen = ready(bench_screen, view)
    open_add(screen)
    assert [row_tags(screen, i) for i in range(2)] == [["Simulated"], []]
    model = screen.handle("popups.addSheet.driverChoice").property("model").toVariant()
    assert [m["text"] for m in model] == [
        "Simulated source meter · Simulated",
        "VISA instrument",
    ]
    language(screen, "it")
    assert row_tags(screen, 0) == ["Simulato"]
    model = screen.handle("popups.addSheet.driverChoice").property("model").toVariant()
    assert model[0]["text"] == "Simulated source meter · Simulato"


def test_the_status_line_tags_simulated_instruments_only(bench_screen: Make) -> None:
    base = bench_fake.attention_view()
    real = replace(base.instruments[1], simulated=False)
    screen = ready(bench_screen, replace(base, instruments=(base.instruments[0], real)))
    assert screen.entries() == [
        ("ok", "smu1 connected · Simulated"),
        ("bad", "smu2 not reachable"),
    ]
    language(screen, "it")
    assert screen.entries()[0] == ("ok", "smu1: connessione attiva · Simulato")


# --- an accepted role, in the status line -----------------------------------------------------------


def test_an_accepted_role_reads_no_limits_accepted_in_the_status_line(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, bench_fake.accepted_view())
    assert ("warn", "gate: no limits, accepted") in screen.entries()
    language(screen, "it")
    assert ("warn", "gate: senza limiti (accettato)") in screen.entries()


# --- incomplete limits -----------------------------------------------------------------------------


def test_incomplete_limits_show_the_amber_tag_and_offer_to_work_without_them(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, bench_fake.incomplete_view())
    gate, drain = screen.card("gate"), screen.card("drain")
    assert gate.property("tag") == "Limits incomplete"
    assert gate.property("tagTone") == "warning"
    assert drain.property("tag") == "Limits set"
    buttons = [b for b in screen.each("warnButton")]
    assert [b.property("text") for b in buttons] == ["Work without limits…"]
    assert gate.contains(buttons[0])
    fields = screen.limits("gate")
    assert [f.property("warn") for f in fields] == [
        False,
        True,
        True,
    ]  # the missing ones are marked
    assert (
        screen.handle("header.status").property("text")
        == "Not ready · gate: limits incomplete"
    )
    screen.shown.click(buttons[0])
    screen.open_at("popups.warning")
    assert ("warn", "gate") in screen.live.calls
    language(screen, "it")
    assert screen.card("gate").property("tag") == "Limiti incompleti"
    assert screen.shown.warnings == []


# --- the hints of the status line sit together at the left -------------------------------------------


def hint_boxes(screen: BenchScreen) -> list[tuple[float, float]]:
    """(left, right) of each hint of the status line, left to right."""
    boxes = []
    for item in screen.shown_in("shell.statusLine.hintViews"):
        point = item.mapToScene(item.boundingRect().topLeft())
        boxes.append((point.x(), point.x() + item.width()))
    return sorted(boxes)


def check_packed(screen: BenchScreen, where: str) -> None:
    from PySide6.QtCore import QCoreApplication, QEvent

    screen.shown.settle()
    # the hints of the state before are destroyed later: let them go
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    screen.shown.settle()
    screen.shown.window.grabWindow()  # lays out what is waiting to be polished
    boxes = hint_boxes(screen)
    assert len(boxes) >= 2, where
    assert abs(boxes[0][0] - TOKEN) <= 1, (where, boxes)
    gaps = [b[0] - a[1] for a, b in zip(boxes, boxes[1:], strict=False)]
    assert all(abs(gap - TOKEN) <= 1 for gap in gaps), (where, gaps, boxes)
    entries = screen.handle("shell.statusLine.entryBox")
    if entries.shown():  # the right side stays right-aligned
        right = entries.item().mapToScene(entries.item().boundingRect().topRight()).x()
        assert abs(right - (screen.shown.window.width() - TOKEN)) <= 1, (where, right)
        assert right >= boxes[-1][1] + TOKEN - 1, (where, "the hints reach the entries")


FOCUS = ["none", "grid", "card", "sheet"]


@pytest.mark.parametrize("code", ["en", "it"])
@pytest.mark.parametrize(
    "state", ["ready", "attention", "empty", "nodriver", "missing"]
)
def test_the_hints_are_packed_at_the_left_a_token_apart_in_every_state_and_language(
    bench_screen: Make, state: str, code: str
) -> None:
    screen = ready(bench_screen, bench_fake.STATES[state]())
    language(screen, code)
    check_packed(screen, f"{state} {code} none")
    grid = screen.handle("grid")
    if grid.shown():
        screen.focus_on(grid.item())
        check_packed(screen, f"{state} {code} grid")
    boxes = screen.each("choice")
    if boxes:
        screen.focus_on(screen.field(boxes[0]))
        check_packed(screen, f"{state} {code} card")
    if state != "nodriver":
        open_add(screen)
        check_packed(screen, f"{state} {code} sheet")
    assert screen.shown.warnings == []


def test_the_gap_between_two_hints_is_the_same_in_both_languages(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen)
    screen.focus_on(screen.handle("instruments.grid"))
    gaps = {}
    for code in ("en", "it"):
        language(screen, code)
        boxes = hint_boxes(screen)
        gaps[code] = [
            round(b[0] - a[1], 1) for a, b in zip(boxes, boxes[1:], strict=False)
        ]
    assert len(gaps["en"]) == len(gaps["it"]) >= 4
    assert all(abs(g - TOKEN) <= 1 for g in gaps["en"] + gaps["it"]), gaps
