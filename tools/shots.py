"""Draw named views off-screen and save them as pictures (M4 spec, F11).

    python -m tools.shots OUT_DIR [--only NAME ...] [--size WIDTHxHEIGHT]

One PNG per view, scheme (light, dark) and language: `<name>-<scheme>-<language>.png`. Later steps add
views to VIEWS. Nothing here touches the user's folders: the home folder and the XDG folders point to a
temporary one for the run. Returns 1 when a view does not load or a picture is one flat colour.
"""

import argparse
import contextlib
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path
from typing import Any

SCHEMES = ("light", "dark")
# Seconds a view may take to become ready; a slow runner sets NANOAPP_SHOTS_TIMEOUT higher.
READY_TIMEOUT = float(os.environ.get("NANOAPP_SHOTS_TIMEOUT", "30"))


@dataclass(frozen=True)
class AppView:
    """The whole app on a sample data folder, driven by `steps` (see `_step`) like a person.

    `sample` is "full" (three users, projects, records) or "empty". `dialog` names the
    dialog that must be open before the picture is taken.
    """

    sample: str
    steps: tuple[str, ...] = ()
    dialog: str = ""
    width: int = 1120
    height: int = 720
    instruments: str = (
        ""  # a fake live instruments (`instruments_fake`) the project opens with
    )
    runs: str = (
        ""  # fake runs (`tools.fakes.runs`) written in the project the person opens
    )
    run: str = ""  # a state of `tools.fakes.run` (its instruments go with it unless `instruments` is given)
    simulated: bool = True  # the setting "show simulated instruments"
    ready: str = (
        "opened"  # the property of the dialog that must be true before the picture
    )
    update: str = ""  # a state of the Health bridge (`_UPDATES`): the line, the note
    # The Settings page shown ("plugins" or "health"): the Plugins and Health
    # bridges then answer from fakes (see `_fake_settings`): no network, no real plugin.
    settings: str = ""
    # Stay on the screen of users the app opens on; else the last user is chosen first, so the steps
    # start on the Projects as they always did.
    select: bool = False
    # The section the project shows once opened: the views are of the instruments unless they say otherwise.
    section: str = "instruments"


VIEWS: dict[str, AppView] = {
    "users": AppView("full", select=True),
    "start": AppView("full"),
    "start-empty": AppView("empty"),
    "start-noprojects": AppView("noprojects"),
    "start-filter-none": AppView("full", ("f3", "set:findInput=zzz")),
    "project": AppView("full", ("enter",)),
    "finder": AppView("full", ("ctrl+f",), "finder"),
    "card-menu": AppView("full", ("menu",), "menu"),
    "user-menu": AppView("full", ("focus:userRow", "menu"), "menu"),
    "section-menu": AppView(
        "full", ("enter", "focus:experimentsRow", "menu"), "menu", section="overview"
    ),
    "settings": AppView("full", ("ctrl+,",), "settingsSheet"),
    "settings-landing": AppView("full", ("ctrl+,",), "settingsSheet"),
    "help": AppView("full", ("f1",), "helpSheet"),
    "help-project": AppView("full", ("enter", "f1"), "helpSheet", instruments="ready"),
    "new-project": AppView(
        "full", ("ctrl+n", "set:newProjectNameInput=Hall bars"), "newProjectDialog"
    ),
    "remove-project": AppView("full", ("delete",), "removeProjectDialog"),
    "new-user": AppView(
        "full", ("ctrl+u", "set:newUserNameInput=Dana Moretti"), "newUserDialog"
    ),
    "remove-user": AppView("full", ("left", "delete"), "removeUserDialog"),
    "finder-query": AppView("full", ("type:n",), "finder"),
    "finder-runs": AppView(
        "full", ("ctrl+f", "wait:finder", "type:S19"), "finder", runs="list"
    ),
    "rename-project": AppView(
        "full",
        ("f2", "set:renameProjectNameInput=Graphene FETs"),
        "renameProjectDialog",
    ),
    "rename-project-error": AppView(
        "full",
        (
            "f2",
            "wait:renameProjectDialog",
            "set:renameProjectNameInput=MoS₂ pilot",
            "press:renameProjectNameInput",
        ),
        "renameProjectDialog",
    ),
    "settings-message": AppView("full", ("ctrl+,", "refuse-folder"), "settingsSheet"),
    "settings-data": AppView("full", ("ctrl+,", "section:data"), "settingsSheet"),
    "settings-plugins": AppView(
        "full",
        ("ctrl+,", "section:plugins"),
        "settingsSheet",
        height=800,
        settings="plugins",
    ),
    "settings-browse": AppView(
        "full",
        ("ctrl+,", "section:plugins", "press:browseIndex"),
        "indexDialog",
        height=800,
        settings="plugins",
    ),
    "settings-plugin-menu": AppView(
        "full",
        ("ctrl+,", "section:plugins", "focus:pluginRow", "menu"),
        "pluginMenu",
        height=800,
        settings="plugins",
    ),
    "new-plugin": AppView(
        "full",
        (
            "ctrl+,",
            "section:plugins",
            "press:newPlugin",
            "wait:newPluginDialog",
            "type:Diode test",
        ),
        "newPluginDialog",
        settings="plugins",
    ),
    "new-plugin-failed": AppView(
        "full",
        (
            "ctrl+,",
            "section:plugins",
            "press:newPlugin",
            "wait:newPluginDialog",
            "type:Diode test",
            "disk-full",
        ),
        "newPluginDialog",
        settings="plugins",
    ),
    "plugin-rows": AppView(
        "full", ("ctrl+,", "section:plugins"), "settingsSheet", settings="rows"
    ),
    "plugin-remove": AppView(
        "full",
        ("ctrl+,", "section:plugins", "focus:pluginRow", "menu", "down", "enter"),
        "removePluginDialog",
        settings="rows",
    ),
    "settings-health": AppView(
        "full",
        ("ctrl+,", "section:health"),
        "settingsSheet",
        height=1700,
        settings="health",
    ),
    "warning": AppView("warning"),
    "instruments": AppView("full", ("enter",), instruments="ready"),
    "instruments-walking": AppView("full", ("enter",), instruments="walking"),
    "instruments-attention": AppView("full", ("enter",), instruments="attention"),
    "instruments-empty": AppView("full", ("enter",), instruments="empty"),
    "instruments-nodriver": AppView("full", ("enter",), instruments="nodriver"),
    "instruments-opening": AppView("full", ("enter",), instruments="opening"),
    "instruments-add": AppView(  # the first Found row chosen, as Enter or a click does: it fills Model and Address
        "full",
        ("enter", "ctrl+i", "press:foundRow"),
        "addInstrumentSheet",
        instruments="add",
    ),
    "search-details": AppView(
        "full",
        ("enter", "ctrl+i", "press:searchDetails"),
        "searchDetailsDialog",
        instruments="search-details",
    ),
    "instruments-menu": AppView(
        "full", ("enter", "enter"), "instrumentMenu", instruments="ready"
    ),
    "instruments-zeroing": AppView(
        "full", ("enter", "escape", "escape"), "zeroingSheet", instruments="zeroing"
    ),
    "instruments-zeroing-long": AppView(
        "full",
        ("enter", "escape", "escape", "late"),
        "zeroingSheet",
        instruments="zeroing-long",
    ),
    "instruments-stuck": AppView(
        "full",
        ("enter", "escape", "escape"),
        "zeroingSheet",
        instruments="stuck",
        ready="stuck",
    ),
    "instruments-problem": AppView("full", ("enter",), instruments="problem"),
    "instruments-incomplete": AppView("full", ("enter",), instruments="incomplete"),
    "instruments-preparing": AppView("full", ("enter",), instruments="preparing"),
    "instruments-connecting": AppView("full", ("enter",), instruments="connecting"),
    "instruments-failed": AppView("full", ("enter",), instruments="failed"),
    "instruments-disconnected": AppView("full", ("enter",), instruments="disconnected"),
    "instruments-notsafe": AppView(
        "full", ("enter",), instruments="notsafe", height=800
    ),
    "instruments-back": AppView("full", ("enter",), instruments="back", height=800),
    "instruments-needs": AppView(
        "full", ("enter", "ctrl+i"), "addInstrumentSheet", instruments="needs"
    ),
    "instruments-lists": AppView("full", ("enter",), instruments="lists", height=1300),
    "instruments-lists-empty": AppView(
        "full", ("enter",), instruments="lists-empty", height=1200
    ),
    "instruments-lockin-form": AppView(
        "full", ("enter",), instruments="lockin-form", height=1300
    ),
    "instruments-lockin": AppView(
        "full", ("enter",), instruments="lockin", height=2200
    ),
    "runs": AppView("full", ("enter", "3"), runs="list"),
    "runs-empty": AppView("full", ("enter", "3"), runs="empty"),
    "runs-loading": AppView("full", ("enter", "3"), runs="loading"),
    "runs-filter-none": AppView("full", ("enter", "3", "f3", "type:zzz"), runs="list"),
    "runs-menu": AppView(
        "full", ("enter", "3", "row:2", "menu"), "runMenu", runs="list"
    ),
    "runs-trash": AppView(
        "full", ("enter", "3", "row:3", "delete"), "trashRunDialog", runs="list"
    ),
    "runs-refused": AppView(
        "full", ("enter", "3", "row:3", "delete", "tab", "enter"), runs="refused"
    ),
    "runs-all": AppView("full", ("enter", "3"), runs="all"),
    "runs-selected": AppView("full", ("enter", "3"), runs="all-selected"),
    "runs-selected-menu": AppView(
        "full", ("enter", "3", "menu"), "runMenu", runs="all-selected"
    ),
    "runs-edit": AppView(
        "full", ("enter", "3", "f2"), "editDetailsSheet", runs="list", height=800
    ),
    "runs-move": AppView(
        "full",
        (
            "enter",
            "3",
            "menu",
            "down",
            "down",
            "enter",
        ),  # the menu opens on Analyse, then Compare, then Move: the rest acts on one run
        "moveRunsSheet",
        runs="all-selected",
        height=800,
    ),
    "runs-move-refused": AppView(
        "full",
        (
            "enter",
            "3",
            "menu",
            "down",
            "down",
            "enter",
            "wait:moveRunsSheet",
            "end",
            "enter",
            "type:fake-b",
            "enter",
        ),
        "moveRunsSheet",
        runs="all-selected",
        height=800,
    ),
    "compare": AppView(
        "full",
        (
            "enter",
            "3",
            "menu",
            "down",
            "enter",
            "compared",
        ),  # the menu opens on Analyse, then Compare
        runs="selected",
        height=800,
    ),
    "run-open": AppView("full", ("enter", "3", "open"), runs="list", height=800),
    "run-open-failed": AppView(
        "full",
        ("enter", "3", "row:3", "open", "focus:detailsButton", "space"),
        runs="list",
        height=800,
    ),
    "run-open-notsafe": AppView(
        "full", ("enter", "3", "row:4", "open"), runs="list", height=800
    ),
    "run-open-interrupted": AppView(
        "full", ("enter", "3", "row:5", "open"), runs="list", height=800
    ),
    "sections": AppView("full", ("enter", "3", "left"), runs="list"),
    "update": AppView("full", update="available"),
    "update-page": AppView("full", update="page"),
    "update-command": AppView("full", update="command"),
    "update-done": AppView("full", update="updated"),
    "update-failed": AppView("full", update="failed"),
    "update-lost": AppView("full", update="lost"),
}


# What the Health bridge holds in a view (`AppView.update`): the release found, how the install
# updates, the note of the last hand-over.
_UPDATES: dict[str, dict[str, Any]] = {
    "available": {"found": True},
    "page": {"found": True, "install": "zip"},
    "command": {"found": True, "install": "brew"},
    "updated": {
        "outcome": {"ok": True, "version": "0.8.0", "reason": "", "restored": None}
    },
    "failed": {
        "outcome": {
            "ok": False,
            "version": "0.8.0",
            "reason": "error: no solution found\nthe resolver gave up",
            "restored": True,
        }
    },
    "lost": {
        "outcome": {
            "ok": False,
            "version": "0.8.0",
            "reason": "error: no solution found",
            "restored": False,
        }
    },
}


def _install_as(state: str) -> Callable[[], None]:
    """Make the app made next think it was installed the way `state` says (`Updates.how` is read once,
    when the bridge is made); returns what puts it back."""
    from nanoapp_core import updates as core_updates

    real = core_updates.read_install
    kind = _UPDATES[state].get("install", "tool")
    core_updates.read_install = lambda prefix: core_updates.Install(kind)

    def undo() -> None:
        core_updates.read_install = real

    return undo


def _show_update(bridge: Any, state: str, work: Path) -> None:
    """Put the Health bridge in `state`, with nothing outside it: no network, no hand-over."""
    from nanoapp_core import updates as core_updates

    want = _UPDATES[state]

    def fetch_text(url: str) -> str:
        # a real fetch takes a moment: the button is busy (and off) long enough to be seen
        time.sleep(0.3)
        if url.endswith("/install-requirements.txt"):
            return "".join(
                f"{name} @ https://example.org/{name}.whl\n"
                for name in ("nanoapp", "nanoapp-core", "nanoapp-sdk")
            )
        return "pkg==1\n"

    bridge.fetch_text = fetch_text
    bridge.work_folder = lambda: work / "update"
    bridge.find_uv = lambda: "uv"
    bridge.starter = lambda script: None  # the hand-over is not started
    bridge.quitter = lambda: None  # nor is the app quit
    if want.get("found"):
        found = core_updates.Release("0.8.0", "v0.8.0", "https://example.org/v0.8.0")
        bridge._set_available(
            {"version": found.version, "tag": found.tag, "url": found.url}
        )
    if "outcome" in want:
        bridge.outcome = want["outcome"]


# a list role starts empty: the real lock-in's AUX OUT 1-2 and AUX IN 1 are added, as a user would
LOCKIN_PICKS = (
    "add:aux:lockin1:aux1",
    "add:aux:lockin1:aux2",
    "add:aux_in:lockin1:in1",
)


def _run_views() -> dict[str, AppView]:
    """The Experiments section and the experiment's page, one view per state of
    `tools.fakes.run` (and the series dialog open on the form): `run-<state>` for the page, the state's
    own name for the queue and leaving ones, `experiments*` for the list."""
    from tools.fakes import run as run_fake

    def view(
        state: str, *steps: str, dialog: str = "", ready: str = "opened"
    ) -> AppView:
        page = ("page",) if run_fake.STATES[state]().opened else ()
        return AppView(
            "full",
            ("enter", "2", *page, *steps),
            dialog,
            width=1280,
            height=1200
            if state.startswith("queue")
            else 1500
            if state in ("lockin-form", "inputs-form")
            else 2200
            if state
            in (
                "lockin-real",
                "pulses-form",
                "pulses-live",
                "done",
                "done-kept",
                "curves",
            )  # the form, What it will do under it, then the result
            else 1000
            if state
            in (
                "confirm-form",
                "pulses-confirm",
                "map",
                "map-symmetric",
            )  # the dialog sits below the file field; the map's page is long
            else 800,  # the queue is under the form
            run=state,
            ready=ready,
        )

    named = {
        "list": "experiments",
        "none": "experiments-none",
        "preparing": "experiments-preparing",
    }
    views: dict[str, AppView] = {}
    for state in run_fake.STATES:
        if state in named:
            name = named[state]
        elif state.startswith(("queue", "leaving")):
            name = state
        else:
            name = f"run-{state}"
        if state.startswith("leaving"):
            views[name] = view(state, "leave", dialog="leavingSheet")
        elif state == "confirm-form":  # Start pressed: Before this run open
            views[name] = view(state, "leave", dialog="beforeRunDialog")
        elif state in (
            "queue-idle",
            "queue-confirm",
        ):  # the list, which hangs on the chip
            views[name] = view(state, "click:queueChip")
        elif (
            state == "pulses-form"
        ):  # the file chosen: its note under the field, then the form
            views[name] = view(state, "file:file")
        elif (
            state == "pulses-confirm"
        ):  # the file chosen, Start pressed: Before this run open
            views[name] = view(
                state,
                "file:file",
                "press:confirmConnectionsButton",
                "leave",
                dialog="beforeRunDialog",
            )
        elif state == "failed":  # Details open
            views[name] = view(state, "click:detailsButton")
        elif (
            state == "lockin-form"
        ):  # the second source on an axis, the optional meter left out
            views["run-lockin-sweep"] = view(
                state,
                "add:sources:lockin1:aux1",
                "add:sources:lockin1:aux2",
                "pick:sources:1:use=inner",
                "none:meter",
            )
        elif (
            state == "lockin-real"
        ):  # the real lock-in experiment: its form, then its wires
            views["run-lockin-form"] = view(
                state,
                *LOCKIN_PICKS,
                "value:sequence=sweep",
                "value:frequency_use=inner",
                "scroll:runParametersCard",
            )
            views["run-lockin-wires"] = view(
                state,
                *LOCKIN_PICKS,
                "pick:lockin:0:conversion=sr570",
                "pick:aux:0:use=inner",
                "scroll:connectionsNote",
            )
        elif state in (
            "done",
            "done-kept",
            "curves",
        ):  # the result, which is under the form
            views[name] = view(state, "scroll:runPlotCard")
        else:
            views[name] = view(state)
    views["experiments-filter"] = view("list", "f3", "type:res")
    confirmed = "press:confirmConnectionsButton"  # a series waits for it
    views["series"] = view(
        "form",
        confirmed,
        "press:addSeriesButton",
        "type:0.1:0.5:0.1",
        dialog="seriesDialog",
    )
    views["series-wait"] = view(
        "form",
        confirmed,
        "press:addSeriesButton",
        "type:0.1:0.5:0.1",
        "click:seriesWaitBetween",
        dialog="seriesDialog",
    )
    return views


VIEWS.update(_run_views())
# The run bar: the run goes and the person is on the Instruments section, not on the run's page.
VIEWS["run-bar"] = AppView(
    "full", ("enter", "2", "page", "ctrl+1"), width=1120, height=720, run="running"
)
# The instruments during a run: its controls are off and it says "In a run" (the run fake's `running` state).
VIEWS["instruments-inrun"] = AppView(
    "full", ("enter",), run="running", instruments="inrun", height=800
)

# The project's Overview: after the run views, which own the fake's states (a test keeps them first).
VIEWS.update(
    {
        "overview": AppView(
            "full", ("enter",), section="overview", runs="list", run="list"
        ),
        # a new project: nothing on its instruments, no run; then one with its instruments set and no run yet
        "overview-new": AppView("full", ("enter",), section="overview", runs="empty"),
        "overview-instruments-set": AppView(
            "full", ("enter",), section="overview", runs="empty", run="list"
        ),
        "overview-narrow": AppView(
            "full",
            ("enter",),
            section="overview",
            runs="list",
            run="list",
            width=1024,
            height=768,
        ),
        "overview-new-narrow": AppView(
            "full",
            ("enter",),
            section="overview",
            runs="empty",
            width=1024,
            height=768,
        ),
        "overview-running": AppView(
            "full",
            ("enter", "2", "page", "1", "escape"),
            section="overview",
            runs="list",
            run="running",
        ),
    }
)


def _isolate_user_folders(home: Path) -> None:
    """Point every per-user folder at `home`, so a view never reads or writes the real ones."""
    for variable in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA"):
        os.environ[variable] = str(home)
    for variable, sub in (
        ("XDG_CONFIG_HOME", "config"),
        ("XDG_STATE_HOME", "state"),
        ("XDG_DATA_HOME", "data"),
        ("XDG_DOCUMENTS_DIR", "documents"),
    ):
        os.environ[variable] = str(home / sub)


def _languages(i18n_dir: Path) -> list[str]:
    """English, then every `app_<code>.qm` in the translations folder."""
    codes = sorted(p.stem.removeprefix("app_") for p in i18n_dir.glob("app_*.qm"))
    return ["en", *codes]


# People, their projects and what each project holds: (runs, month, day of the last run).
_SAMPLE = {
    "Anna Rossi": {
        "Graphene FETs · transfer": (9, 5, 21),
        "Graphene FETs · output": (3, 5, 17),
        "MoS₂ pilot": (2, 4, 3),
    },
    "Bruno Verdi": {"Hall bars": (3, 5, 17)},
    "Chiara Neri": {},
}
# The project each person used last.
_LAST_PROJECT = {
    "Anna Rossi": "Graphene FETs · transfer",
    "Bruno Verdi": "Hall bars",
}


def _build_sample(
    data: Path, scheme: str, language: str, fake_runs: bool = False
) -> None:
    """Make the sample folder: users with settings, projects and runs (records `run.json`).

    `fake_runs`: the last project of each person gets no runs here (`tools.fakes.runs` writes its own)."""
    from dataclasses import replace

    from nanoapp_core.datafolder import DataFolder
    from nanoapp_core.store import Store
    from nanoapp_core.record import RECORD_FORMAT

    data_folder = DataFolder(data)
    for name, projects in _SAMPLE.items():
        user = data_folder.create_user(name)
        settings = replace(
            user.settings,
            theme=scheme,
            language=language,
            last_project=_LAST_PROJECT.get(name),
        )
        data_folder.save_settings(user, settings)
        for project, (runs, month, day) in projects.items():
            if fake_runs and project == _LAST_PROJECT.get(name):
                runs = 0
            folder = data_folder.project_folder(user, project)
            for number in range(runs):
                started = f"2026-{month:02d}-{max(1, day - number):02d}T10:{number:02d}:00+02:00"
                run = folder / f"run-{number + 1}"
                run.mkdir()
                Store(run / "run.json", None).write(
                    {"format": RECORD_FORMAT, "started": started, "state": "done"}
                )


def _step(window, step: str, work: Path | None = None) -> None:  # noqa: ANN001
    """Do one step: a key (`ctrl+n`, `enter`, `down`, `delete`, `ctrl+,`), `set:objectName=text`,
    `type:text` (typed with the keyboard) or `refuse-folder` (the sheet is offered a file as data folder)."""
    from PySide6.QtCore import QObject, Qt
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtTest import QTest

    if step.startswith(
        ("pick:", "none:", "add:", "value:", "file:")
    ):  # done by `_after_run_step`: the form's picks
        return
    if step in ("page", "leave", "compared"):  # done after the step, not by a key
        return
    if step.startswith(
        "press:"
    ):  # focus an item and press Enter (it may be off the screen)
        item = _find(window, step[6:], visible=True)
        if item is None:
            raise ShotTimeout(f"step {step!r}: no visible item of that name")
        item.forceActiveFocus(Qt.FocusReason.TabFocusReason)
        QTest.keyClick(window, Qt.Key.Key_Return)
    elif step.startswith("click:"):
        from PySide6.QtCore import QPointF

        item = _find(window, step[6:], visible=True)
        if item is None:
            raise ShotTimeout(f"step {step!r}: no visible item has that name")

        def centre() -> QPointF:
            return item.mapToScene(QPointF(item.width() / 2, item.height() / 2))

        def in_window() -> bool:
            return (
                0 <= centre().x() < window.width()
                and 0 <= centre().y() < window.height()
            )

        if not in_window():  # a small window: the screen scrolls to what takes focus
            item.forceActiveFocus(Qt.FocusReason.TabFocusReason)
            _wait(in_window, f"step {step!r}: the item did not scroll into view")
        spot = centre()
        QTest.mouseClick(
            window,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            spot.toPoint(),
        )
    elif step.startswith("focus:"):
        # The first item of that name, by its visual tree (a row of a repeater has no object parent).
        item = _find(window, step[6:])
        if item is None:
            raise ShotTimeout(f"step {step!r}: no item has that name")
        item.forceActiveFocus(Qt.FocusReason.TabFocusReason)
    elif step.startswith("type:"):
        for character in step[5:]:
            QTest.keyClick(window, character)
    elif step.startswith("section:"):  # a page of the Settings sheet
        sheet = window.findChild(QObject, "settingsSheet")
        if sheet is None:
            raise ShotTimeout(f"step {step!r}: no settings sheet")
        _wait(lambda: sheet.property("opened"), "the settings sheet did not open")
        sheet.setProperty("section", step[8:])
    elif step == "disk-full":  # what `create` says when nothing could be written
        from nanoapp_core.problems import Problem

        from nanoapp.bridges.base import said

        dialog = window.findChild(QObject, "newPluginDialog")
        _wait(lambda: dialog.property("opened"), "the dialog did not open")
        dialog.setProperty("failure", said(Problem("disk-full", {})))
    elif step == "refuse-folder":
        from nanoapp_core.store import Store
        from PySide6.QtCore import QUrl

        refused = (work or Path()) / "file"
        Store(refused, None).write({})  # a file where the data folder should be
        sheet = window.findChild(QObject, "settingsSheet")
        if sheet is None:
            raise ShotTimeout("step 'refuse-folder': there is no settings sheet")
        _wait(
            lambda: sheet.property("opened"), "the settings sheet did not open"
        )  # a refusal goes to the sheet once it is open
        sheet.setProperty("section", "data")  # the folder is on that page
        sheet.useFolder(QUrl.fromLocalFile(str(refused / "data")).toString())
    elif step == "late":
        # The sheet waited long enough for "Leave anyway": its 10 s are made short, not waited for.
        sheet = window.findChild(QObject, "zeroingSheet")
        if sheet is None:
            raise ShotTimeout("step 'late': there is no zeroing sheet")
        sheet.setProperty("lateAfter", 1)
        _wait(lambda: sheet.property("late"), "the zeroing sheet did not turn late")
    elif step.startswith("row:"):  # the list's row `n`: Home, then Down n times
        QTest.keyClick(window, Qt.Key.Key_Home)
        for _ in range(int(step[4:])):
            QTest.keyClick(window, Qt.Key.Key_Down)
    elif step.startswith("wait:"):  # an overlay is open: what follows reaches it
        target = window.findChild(QObject, step[5:])
        if target is None:
            raise ShotTimeout(f"step {step!r}: no object {step[5:]}")
        _wait(lambda: target.property("opened"), f"{step[5:]} did not open")
    elif step.startswith("scroll:"):  # the scrolling page shows the item near its top
        from PySide6.QtCore import QPointF

        item = _find(window, step[7:], visible=True)
        if item is None:
            raise ShotTimeout(f"step {step!r}: no visible item has that name")
        area = item.parentItem()
        while area is not None and area.property("contentY") is None:
            area = area.parentItem()
        if area is not None:
            top = item.mapToItem(area, QPointF(0, 0)).y()
            area.setProperty("contentY", max(0.0, area.property("contentY") + top - 90))
    elif step.startswith("set:"):
        name, _, text = step[4:].partition("=")
        target = window.findChild(QObject, name)
        if target is None:
            raise ShotTimeout(f"step {step!r}: no object has that name")
        target.setProperty("text", text)
    else:
        modifier = Qt.KeyboardModifier.NoModifier
        if step.startswith("ctrl+"):
            modifier = Qt.KeyboardModifier.ControlModifier
            step = step[5:]
        keys = {
            "n": Qt.Key.Key_N,
            "u": Qt.Key.Key_U,
            "f": Qt.Key.Key_F,
            ",": Qt.Key.Key_Comma,
            "f3": Qt.Key.Key_F3,
            "left": Qt.Key.Key_Left,
            "right": Qt.Key.Key_Right,
            "menu": Qt.Key.Key_Menu,
            "enter": Qt.Key.Key_Return,
            "down": Qt.Key.Key_Down,
            "delete": Qt.Key.Key_Delete,
            "end": Qt.Key.Key_End,
            "i": Qt.Key.Key_I,
            "escape": Qt.Key.Key_Escape,
            "f1": Qt.Key.Key_F1,
            "f2": Qt.Key.Key_F2,
            "tab": Qt.Key.Key_Tab,
            "space": Qt.Key.Key_Space,
            "1": Qt.Key.Key_1,
            "2": Qt.Key.Key_2,
            "3": Qt.Key.Key_3,
            "open": Qt.Key.Key_Return,
        }
        QTest.keyClick(window, keys[step], modifier)
    QGuiApplication.processEvents()


def _fake_instruments(name: str) -> tuple[Any, list[Any]]:
    """A live factory showing the fake instruments `name`, and the list that will hold its sets of instruments.

    The names are those of `instruments_fake.STATES`, and five more that act on a state: "opening"
    (the open waits), "zeroing" (a zero that runs), "zeroing-long" (one that says it takes 12 s),
    "stuck" (a zero that cannot finish) and "inrun" (the ready instruments lent to a run).
    """
    from nanoapp_core.wiring import Candidate
    from tools.fakes import instruments as instruments_fake

    state = {
        "opening": "ready",
        "inrun": "ready",
        "zeroing": "away",
        "zeroing-long": "away",
    }.get(name, name)
    made: list[Any] = []
    stopped = threading.Event()

    def factory(**kwargs: Any) -> Any:
        live = instruments_fake.StillLive(instruments_fake.STATES[state](), **kwargs)
        for role in (
            live.current.roles
        ):  # the channels that fit each kind: the ones its roles hold
            if role.channel and role.kind:
                instrument, _, channel = role.channel.partition(":")
                wired = {
                    channel: label
                    for item in live.current.instruments
                    if item.name == instrument
                    for channel, label in item.wired_to
                }
                live.fits.setdefault(role.kind, []).append(
                    Candidate(role.channel, wired.get(channel, ""), role.at_ends)
                )
        if name == "opening":
            live.open_gate = threading.Event()
        if name in ("zeroing", "zeroing-long"):
            live.zero_gate = threading.Event()
        if name == "zeroing-long":
            live.zero_seconds = 12.0
        if name == "inrun":
            live.current = replace(live.current, lent=True)
        if name == "stuck":
            live.zero_not_safe = instruments_fake.stuck_notes()
        made.append(live)
        if (
            stopped.is_set()
        ):  # the picture is over before the instruments were made: nothing may hold it
            _release(live)
        return live

    factory.stopped = stopped  # type: ignore[attr-defined]
    return factory, made


def _release(live: Any) -> None:
    for gate in (live.open_gate, live.close_gate, live.zero_gate):
        if gate is not None:
            gate.set()


_WALK_TRIES = 3  # walks of the visual tree; between two, the garbage is collected


class ShotTimeout(Exception):
    """A picture waited for something that did not happen: the picture tool fails, naming the view."""


def _wait(done, what: str, timeout: float = READY_TIMEOUT) -> None:  # noqa: ANN001
    """Run events until `done()` is true; `ShotTimeout(what)` after `timeout` seconds."""
    if not _settle(done, timeout):
        raise ShotTimeout(what)


def _items(root):  # noqa: ANN001, ANN202
    """`root` and the items below it, each checked. Breadth first, so the first item of a name is
    the shallowest.

    A wrapper left from an item the engine deleted stays at its address, and a new item there comes
    back as it: when one turns up, it is cut from that address, the garbage is collected and the
    walk starts again, so the address gets a fresh wrapper. Only one still stale on the last walk
    stops the picture with a named failure."""
    import gc

    import shiboken6
    from PySide6.QtQuick import QQuickItem

    for attempt in range(_WALK_TRIES):
        found, queue, stale = [], [root], None
        while queue:
            item = queue.pop(0)
            if not shiboken6.isValid(item) or not isinstance(item, QQuickItem):
                stale = item
                break
            queue.extend(item.childItems())
            found.append(item)
        if stale is None:
            return iter(found)
        if attempt == _WALK_TRIES - 1:
            raise ShotTimeout(
                f"a stale item wrapper ({type(stale).__name__}) in the visual tree"
            )
        try:
            shiboken6.invalidate(stale)
        except RuntimeError, TypeError:
            pass  # not a wrapper shiboken can cut: the collection may still free it
        del found, queue, item, stale
        gc.collect()
    raise AssertionError("unreachable")


def _find(window, name: str, visible: bool = False):  # noqa: ANN001, ANN202
    """The first item called `name` in the window's visual tree (a visible one when `visible`), or None."""
    for item in _items(window.contentItem()):
        if item.objectName() == name and (item.isVisible() or not visible):
            return item
    return None


def _in_instruments(window, screen: str = "instrumentsScreen") -> bool:  # noqa: ANN001
    """The keyboard focus is inside the instruments screen (or the screen called `screen`)."""
    item = window.activeFocusItem()
    while item is not None:
        import shiboken6

        if not shiboken6.isValid(item):
            raise ShotTimeout("the focus item is a stale wrapper")
        if item.objectName() == screen:
            return True
        item = item.parentItem() if hasattr(item, "parentItem") else None
    return False


def _settle(done, timeout: float = READY_TIMEOUT) -> bool:  # noqa: ANN001
    """Run events until `done()` is true; False after `timeout` seconds."""
    from PySide6.QtGui import QGuiApplication

    deadline = time.monotonic() + timeout
    while not done():
        if time.monotonic() > deadline:
            return False
        QGuiApplication.processEvents()
        time.sleep(0.002)
    return True


_STEADY_WAIT = 120.0  # seconds a steady folder waits for the one in use
_STILL_AFTER = 0.05  # seconds between two grabs that must be the same picture


def _freeze_busy(window) -> None:  # noqa: ANN001
    """Stop the loading marks (`AppBusy`) at the start of their loop: they turn on the clock, so
    the picture would show any phase of it."""
    for item in _items(window.contentItem()):
        if "AppBusy" in item.metaObject().className():
            item.setProperty("running", False)
            item.setProperty("phase", 0.0)


def _fit_columns(window) -> None:  # noqa: ANN001
    """The offscreen screen is always 800 px tall, and a page's column takes its default width from the
    screen's height (`AppColumn`): tell it the height of a 16:9 screen as wide as the window, as on a
    maximised window (1920 wide: 1080; a tall picture of a narrow window keeps the whole width)."""
    for item in _items(window.contentItem()):
        if "AppColumn" in item.metaObject().className():
            item.setProperty("screenHeight", window.width() * 9 // 16)


def _hide_clipped_shapes(window) -> None:  # noqa: ANN001
    """Qt's software renderer, which draws the pictures, paints a `Shape` that is scrolled wholly out of
    sight as if nothing clipped it: over the page's header. A graphics card does not."""
    for item in _items(window.contentItem()):
        if not item.inherits("QQuickShape"):
            continue
        # of its lines alone: a flat one can be out of sight while its item is not
        seen = item.mapRectToScene(item.property("boundingRect"))
        parent = item.parentItem()
        while parent is not None:
            if parent.clip() and not seen.intersects(
                parent.mapRectToScene(parent.boundingRect())
            ):
                item.setVisible(False)
                break
            parent = parent.parentItem()
    # what they left is outside what the renderer paints again: everything is painted anew
    window.contentItem().setOpacity(0)
    window.grabWindow()
    window.contentItem().setOpacity(1)


def _grab_still(window):  # noqa: ANN001, ANN202
    """Grab the window once nothing moves: the loading marks stopped, then two grabs
    `_STILL_AFTER` apart the same, so a switch or a panel that is still sliding has arrived."""
    from PySide6.QtGui import QGuiApplication

    _freeze_busy(window)
    _fit_columns(window)
    _hide_clipped_shapes(window)
    image = window.grabWindow()
    deadline = time.monotonic() + READY_TIMEOUT
    while True:
        until = time.monotonic() + _STILL_AFTER
        while time.monotonic() < until:
            QGuiApplication.processEvents()
            time.sleep(0.002)
        again = window.grabWindow()
        if again == image:
            return again
        if time.monotonic() > deadline:
            raise ShotTimeout("the picture did not stop moving")
        image = again


def _draw_app(
    view: AppView,
    scheme: str,
    language: str,
    work: Path,
    problems: list[str],
    label: str = "",
    inspect: Callable[[Any, Any, Callable[[], int]], None] | None = None,
):  # noqa: ANN202
    """Start the app on a sample folder, drive it through the steps and grab it.

    A wait that runs out is a problem named after the view (`label`), and there is no picture.
    """
    name = label or "a view"
    before = len(problems)
    image = None
    try:
        image = _draw_steps(view, scheme, language, work, problems, inspect)
    except ShotTimeout as timeout:
        problems.append(f"{name}: {timeout}")
    except Exception as failure:  # whatever breaks, the tool says which view it was
        problems.append(f"{name}: {type(failure).__name__}: {failure}")
    problems[before:] = [
        p if p.startswith(f"{name}: ") else f"{name}: {p}" for p in problems[before:]
    ]
    return image


def _draw_steps(
    view: AppView,
    scheme: str,
    language: str,
    work: Path,
    problems: list[str],
    inspect: Callable[[Any, Any, Callable[[], int]], None] | None = None,
):  # noqa: ANN202
    from nanoapp_core.names import SystemFolders
    from nanoapp_core.settings import AppSettings
    from PySide6.QtCore import QObject
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtTest import QTest

    from tools.fakes import run as run_fake
    from tools.fakes import runs as runs_fake
    from nanoapp.app import I18N_DIR, create
    from nanoapp.bridges import AppContext

    data = work / "data"
    if view.sample == "warning":
        from nanoapp_core.store import Store

        Store(work / "file", None).write({})  # a file where the data folder should be
        data = work / "file" / "data"
    elif view.sample != "empty":
        _build_sample(data, scheme, language, fake_runs=bool(view.runs))
    if view.runs:
        runs_fake.write(_runs_project(data), view.runs)
    settings = AppSettings(
        data_folder=data,
        last_user={"full": "Anna Rossi", "noprojects": "Chiara Neri"}.get(view.sample),
        window=(view.width, view.height),
        last_language=language,
    )
    folders = SystemFolders(work / "cfg", work / "logs", work / "docs")
    if view.run:  # the experiments are looked for in a folder that exists, as in use
        (work / "cfg" / "plugins").mkdir(parents=True, exist_ok=True)
    context = AppContext(folders, settings, app_root=None)
    seams = run_fake.seams(view.run) if view.run else None
    if (
        seams is not None
    ):  # the control and the queue show the state; so does the instruments
        context.control_factory = seams.control_factory
        context.queue_factory = seams.queue_factory
    instruments_name = view.instruments or (
        seams.instruments if seams is not None else ""
    )
    live_sets: list[Any] = []
    running_instruments: list[Any] = []  # the Instruments bridge, once there is one
    if instruments_name:
        context.settings = replace(
            settings, simulated=view.simulated and instruments_name != "nodriver"
        )
        context.live_factory, live_sets = _fake_instruments(instruments_name)
        if instruments_name == "preparing":
            # The time of the picture is fixed: the driver has been preparing for 42 seconds. The
            # bridge stamps an instrument with the time it first saw it (`_since`); the clock moves on
            # once it has, whatever order the bridge fills its other properties in.
            context.clock = lambda: (
                1000.0
                + (
                    42.0
                    if running_instruments and running_instruments[0]._instruments.since
                    else 0.0
                )
            )
    # NANOAPP_QML_DIR points the picture at another QML folder. Only tests use it.
    qml_dir = (
        Path(os.environ["NANOAPP_QML_DIR"]) if "NANOAPP_QML_DIR" in os.environ else None
    )
    undo_install = _install_as(view.update) if view.update else None
    try:
        running = create(context, qml_dir=qml_dir, i18n_dir=I18N_DIR)
    finally:
        if undo_install is not None:
            undo_install()
    running_instruments.append(running.bridges.instruments)
    if view.update:
        _show_update(running.bridges.health, view.update, work)
    if view.settings:
        _fake_settings(running.bridges, work)
    if view.settings == "rows":
        _fake_rows(running.bridges.plugins)
    undo_runs = runs_fake.install(view.runs) if view.runs else None
    try:
        window = running.window
        if window is None:
            problems.extend(running.warnings or ["the app did not load"])
            return None
        running.bridges.shell.setScheme(scheme)
        window.show()
        QTest.qWaitForWindowExposed(window)
        window.requestActivate()
        QTest.qWaitForWindowActive(window)
        _wait(lambda: window.activeFocusItem() is not None, "no item got the focus")
        if view.select:
            _wait(
                lambda: _find(window, "userSelect", visible=True) is not None,
                "the screen of users did not show",
            )
        elif running.bridges.users.property("users"):
            running.bridges.shell.restore()
            _wait(
                lambda: (
                    _find(window, "userSelect", visible=True) is None
                    and window.activeFocusItem() is not None
                    and window.activeFocusItem().objectName()
                    in ("projectGrid", "mainButton")
                ),
                "the Projects did not show after the user was chosen",
            )
        instruments = running.bridges.instruments
        entered = False
        landed = False
        for step in view.steps:
            _step(window, step, work)
            if not landed and running.bridges.shell.project:  # opened on its overview
                landed = True
                running.bridges.shell.setSection(view.section)
            if view.runs:
                _after_runs_step(window, running, view, step)
            if seams is not None:
                _after_run_step(window, running, view, seams, step, work)
            if (
                instruments_name and step == "enter" and not entered
            ):  # the project opens
                entered = True
                if instruments_name == "opening":
                    _wait(
                        lambda: instruments.opening,
                        "the instruments did not start opening",
                    )
                else:
                    _wait(lambda: instruments.active, "the instruments did not open")
                    if seams is not None:
                        run_fake.used_before(
                            context,
                            running.bridges.shell,
                            seams.scene.offers,
                            live_sets[-1].fits,
                        )
                    _wait(
                        lambda: _in_instruments(
                            window,
                            "overviewScreen"
                            if view.section == "overview"
                            else "instrumentsScreen",
                        ),
                        f"the focus did not reach the {view.section}",
                    )
        if view.settings == "health":
            _wait(
                lambda: bool(running.bridges.health.checks),
                "the doctor's checks did not come",
            )
        if view.dialog:
            dialog = window.findChild(QObject, view.dialog)
            _wait(lambda: dialog is not None, f"the dialog {view.dialog} was not made")
            _wait(
                lambda: dialog.property("opened") and dialog.property(view.ready),
                f"the dialog {view.dialog} did not become {view.ready}",
            )
        if instruments_name == "preparing":
            _wait(
                lambda: _preparing_shown(window),
                "the elapsed time of the preparing driver did not show",
            )
        if view.runs == "refused":
            _wait(
                lambda: _find(window, "runsMessage", visible=True) is not None,
                "the refusal did not show",
            )
            dialog = window.findChild(QObject, "trashRunDialog")
            _wait(
                lambda: not dialog.property("visible"), "the trash dialog did not close"
            )
        for _ in range(3):
            QGuiApplication.processEvents()
        problems.extend(running.warnings)
        if inspect is not None:  # for the tests that use the live window
            # A layout is arranged when the window draws: a popup opened since the last draw (a menu)
            # would be read half laid out, its rows at their own width, and look cut off.
            window.grabWindow()
            inspect(window, running, lambda: _recorded(live_sets, seams))
        return _grab_still(window)
    finally:
        if undo_runs is not None:
            undo_runs()
        if (
            context.live_factory is not None
        ):  # a set of instruments made from now on is not held either
            context.live_factory.stopped.set()
        for live in (
            live_sets
        ):  # a set of instruments held open or closed must end before the app does
            _release(live)
        running.bridges.language.setLanguage("en")
        running.close()
        QGuiApplication.processEvents()


# The plugin index of the Browse picture: one entry for each way the dialog shows one.
_SHOT_INDEX = """version = 1

[[plugin]]
id = "keithley"
name = {en = "Keithley source meters", it = "Source meter Keithley"}
description = {en = "2400, 2420, 2612 and 6430.", it = "2400, 2420, 2612 e 6430."}
git = "https://github.com/lab/keithley"
first_party = true
min_app = "0.2.0"

[[plugin]]
id = "sr830"
name = {en = "SR830 lock-in", it = "Lock-in SR830"}
description = {en = "Stanford SR830 over GPIB.", it = "Stanford SR830 via GPIB."}
git = "https://github.com/lab/sr830"
first_party = false
min_app = "0.2.0"

[[plugin]]
id = "noise-lab"
name = {en = "Noise spectra", it = "Spettri di rumore"}
description = {en = "Low-noise spectra.", it = "Spettri a basso rumore."}
git = "https://github.com/lab/noise-lab"
first_party = false
min_app = "0.2.0"

[[plugin]]
id = "hall-bars"
name = {en = "Hall bars", it = "Barre di Hall"}
description = {en = "Hall bar analyses.", it = "Analisi di barre di Hall."}
git = "https://github.com/lab/hall-bars"
first_party = false
min_app = "99.1.0"
"""


_SHOT_PLUGIN = """[project]
name = "{name}"
version = "{version}"
requires-python = ">=3.11"
dependencies = ["nanoapp-sdk"]

[tool.nanoapp]
entries = ["{module}:{module}"]
{extra}
# >>> nanoapp: written by "python -m nanoapp_sdk sync". Do not edit.
[[tool.nanoapp.declared]]
entry = "{module}:{module}"
kind = "experiment"
format = 4
name = {{ en = "{label}" }}
roles = []
columns = [{{ name = "x", unit = "V" }}]
plots = []
parameters = []
# <<< nanoapp
"""


def _fake_settings(bridges: Any, work: Path) -> None:
    """Make the Plugins, Doctor and Updates pages of Settings show the same thing every time: four
    plugins in folders under `work` (one from a Git address, one asks for an update, one is
    broken, one is hidden), checks that need no network and a newer release."""
    import functools

    from nanoapp_core import doctor as core_doctor
    from nanoapp_core import sources
    from nanoapp_core.problems import Problem
    from nanoapp_core.sources import Source

    settings = work / "cfg"
    made = []
    for name, label, version, extra, record in (
        (
            "sr830",
            "SR830 lock-in",
            "0.2.1",
            "",
            ("git", "https://github.com/lab/sr830", ""),
        ),
        ("my-sweep", "My sweep", "0.1.0", "", ("folder", "", "")),
        (
            "pulse-tools",
            "Pulse tools",
            "0.4.0",
            'systems = ["windows"]\nrequires = [{ name = "NI-VISA", why = "to talk to GPIB instruments", url = "https://www.ni.com/visa" }]',
            ("git", "https://github.com/lab/pulse-tools", "main"),
        ),
        ("old-rig", "Old rig", "0.0.3", "", ("folder", "", "")),
    ):
        # a Git plugin is cloned into the user plugins folder; a folder plugin stays where it is
        folder = (settings / "plugins" if record[0] == "git" else work / "lab") / name
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "pyproject.toml").write_text(
            _SHOT_PLUGIN.format(
                name=name,
                module=name.replace("-", "_"),
                label=label,
                version=version,
                extra=extra,
            ),
            encoding="utf-8",
        )
        made.append((folder, record))
    sources._write(
        settings,
        [
            Source(kind, folder, url, ref, hidden=folder.name == "old-rig")
            for folder, (kind, url, ref) in made
        ],
    )
    plugins = bridges.plugins
    where = {folder.name: str(folder) for folder, _ in made}
    plugins._updates[where["sr830"]] = "v0.3.0"
    plugins._failed[where["my-sweep"]] = Problem(
        "environment", {"plugin": "my-sweep", "cause": "lock-outdated", "detail": ""}
    )
    plugins._preparing.add(where["old-rig"])
    plugins._reload()
    plugins.git = "nanoapp-shots-no-git"  # a button that asks Git finds none: no network, no clone
    plugins.today = lambda: date(
        2026, 12, 14
    )  # the list "from 14 Dec", read the same day
    plugins.fetch_index = lambda url: _SHOT_INDEX
    health = bridges.health
    health.icons_refusal = lambda: None  # "Make the icons" must not touch the real menu
    health.make_icons = lambda: []
    health.find_uv = lambda: "/home/lab/.local/bin/uv"
    health.checker = functools.partial(
        core_doctor.run_checks,
        which=lambda name: None,
        run=lambda command: "uv 0.11.4 (shot)",
        reach=lambda url: True,
    )
    health._how, health._command = (
        "self",
        "",
    )  # the same page whatever this install is
    health._set_available(
        {
            "version": "0.8.0",
            "tag": "v0.8.0",
            "url": "https://github.com/kodai2199/nanoapp/releases/tag/v0.8.0",
        }
    )

    def offline(url: str) -> str:
        raise OSError("the picture tool is offline")

    health.fetch_text = offline  # Update says why it cannot, and starts nothing
    health.work_folder = lambda: (work / "update").resolve()
    (work / "update").mkdir(exist_ok=True)


def _fake_rows(plugins: Any) -> None:
    """One row of an author's plugin in each state of the spec, whatever the folders say."""
    from nanoapp_core.problems import Problem

    from nanoapp.bridges.base import said

    base = plugins._read()[0]
    lines = 'dependencies = ["nanoapp-sdk>=0.8"]  # [project]'
    mistake = said(Problem("mistake-place", {"detail": "hall_bar.py:14: SyntaxError"}))
    old = said(Problem("sdk-old", {"lines": lines}))
    broken = said(Problem("plugin-mistake", {"text": "hall_bar.py:14: SyntaxError"}))
    unread = said(Problem("plugin-reading", {"plugin": "Sweep log"}))
    states: list[tuple[str, dict[str, Any]]] = [
        ("Diode test", {"reading": "ready", "needsRefresh": True}),
        (
            "Hall bar",
            {"reading": "mistake", "again": True, "problem": broken, "why": mistake},
        ),
        ("Old rig", {"reading": "mistake", "again": True, "problem": old, "why": old}),
        ("Pretend meter", {"reading": "preparing", "env": "preparing"}),
        ("Sweep log", {"reading": "reading", "problem": unread, "why": unread}),
        ("Big maths", {"reading": "preparing", "env": "preparing"}),
    ]
    rows = [
        {
            **base,
            "label": label,
            "path": f"/home/anna/plugins/{label}",
            "names": {},
            "author": True,
            "sourceKind": "user",
            "updateTo": "",
            "hidden": False,
            "notes": [],
            "problem": {},
            "why": {},
            "envProblem": {},
            "env": "ready",
            "again": False,
            "needsRefresh": False,
            **state,
        }
        for label, state in states
    ]
    plugins._read = lambda: rows
    fetched = {"step": "downloading", "name": "pyside6", "size": "60.1 MiB"}
    going = {**fetched, "done": 3, "total": 7, "fraction": 0.4}
    plugins._authors.progress = lambda path: going if path.endswith("Big maths") else {}
    plugins._reload()


def _recorded(live_sets: list[Any], seams: Any) -> int:
    """How many calls the fakes have recorded so far: the sets of instruments', the controls' and the queues'."""
    fakes = [*live_sets]
    if seams is not None:
        fakes += [*seams.controls, *seams.queues]
    return sum(len(getattr(fake, "calls", ())) for fake in fakes)


def _map_drawn(window, run) -> bool:  # noqa: ANN001
    """Whether the map on show, if the plot shown is one, has drawn all the cells its feed holds
    (the item makes its picture a moment after the feed says it changed)."""
    plot = run.plots[run.plot] if 0 <= run.plot < len(run.plots) else None
    if plot is None or plot["kind"] != "map":
        return True
    item = _find(window, "mapCells", visible=True)
    return item is not None and item.property("drawn") == plot["feed"].filled


def _arrived(plot: dict, points: int) -> bool:
    """Whether the run's points are in `plot`: a family's curves hold them between them, a map's cells one each."""
    series = plot["series"]
    if series and all(s["value"] is not None or s["others"] for s in series):
        # a right axis has its own curves for the same points
        return sum(s["feed"].count for s in series) == points * (
            2 if plot.get("y2Feed") is not None else 1
        )
    if plot["kind"] == "map":  # one cell for each point (the fake's grid is declared)
        return plot["feed"].filled == points
    return plot["feed"].count == points


def _draw_plots(run) -> None:  # noqa: ANN001
    """Make every curve draw what it holds now. A feed redraws on a timer (ten times a second at most),
    so with the points in, a curve may still show its earlier line and marks, and a family's others
    wait for the next tick to take the axes the last curve moved: the picture caught between."""
    for plot in run.plots:
        for feed in (plot["feed"], *(s["feed"] for s in plot["series"])):
            feed.flush()


def _after_run_step(
    window, running, view: AppView, seams, step: str, work: Path
) -> None:  # noqa: ANN001
    """Wait for what a step of a run view starts: the section and its offers, the page (the
    experiment open and the fake's run, points, log and queue told), the leaving question,
    the series dialog and its preview."""
    from PySide6.QtCore import QObject

    bridges = running.bridges
    run, scene = bridges.run, seams.scene
    if step == "2":
        experiments = bridges.experiments
        _wait(lambda: bridges.shell.section == "experiments", "no Experiments section")
        _wait(
            lambda: (
                not experiments.loading and len(experiments.offers) == len(scene.offers)
            ),
            "the experiments did not arrive",
        )
        if not scene.opened:
            _wait(
                lambda: _find(window, "experimentsScreen", visible=True) is not None,
                "no Experiments screen",
            )
    elif step == "page":
        bridges.experiments.open(scene.opened)
        _wait(
            lambda: run.experiment.get("ref") == scene.opened, "the page did not open"
        )
        _wait(lambda: run.folderName != "", "the first check did not come")
        if run.experiment.get("plans"):  # the preview of what the run will do
            _wait(lambda: bool(run.plan), "the plan did not come")
        _wait(
            lambda: _find(window, "experimentPage", visible=True) is not None,
            "no experiment page",
        )
        seams.replay()
        _wait(
            lambda: run.view["state"] == scene.view.state,
            "the run did not show its state",
        )
        _wait(lambda: run.log.rowCount() == len(scene.log), "the log did not arrive")
        _wait(
            lambda: all(_arrived(p, scene.view.points) for p in run.plots),
            "the points did not arrive",
        )
        _draw_plots(run)
        _wait(lambda: _map_drawn(window, run), "the map did not draw its cells")
        _wait(
            lambda: bridges.queue.waiting == scene.queue.waiting,
            "the queue did not arrive",
        )
    elif step == "leave":
        _wait(lambda: run.view["busy"] == scene.view.busy, "the run was not read")
        seams.drive(run)
        _wait(lambda: seams.driven(run), f"the way out did not become {scene.leaving}")
    elif step == "click:detailsButton":
        _wait(lambda: _find(window, "detailsBlock", visible=True), "no details")
    elif step.startswith("none:"):  # an optional role left out: "none:meter"
        role = step[5:]
        run.setPickChannel(role, 0, "")
        _wait(lambda: run.picks.get(role) == [], f"the form did not leave {role} out")
    elif step.startswith(
        "add:"
    ):  # a pick added to a list role: "add:sources:lockin1:aux2"
        _, role, channel = step.split(":", 2)
        run.addPick(role, channel)
        _wait(
            lambda: any(p["channel"] == channel for p in run.picks.get(role, [])),
            f"the form did not take {step}",
        )
    elif step.startswith("pick:"):  # a setting of a pick: "pick:sources:1:use=inner"
        role, index, setting = step[5:].split(":")
        name, _, value = setting.partition("=")
        run.setPickSetting(role, int(index), name, value)
        _wait(
            lambda: run.picks[role][int(index)]["settings"].get(name) == value,
            f"the form did not take {step}",
        )
    elif step.startswith(
        "file:"
    ):  # a file chosen for a field: "file:file" (the pulses' CSV)
        from tools.fakes import run as run_fake

        name = step[5:]
        chosen = work / "pulses.csv"  # it stays: the form looks at it again
        chosen.write_bytes(run_fake.PULSE_CSV)
        run.chooseFile(name, str(chosen))
        _wait(lambda: run.files.get(name) is not None, "the file was not read")
        _wait(
            lambda: run.values.get("column") == "Vg", "the file's fields did not come"
        )
        _wait(lambda: bool(run.plan), "the plan did not come")
    elif step.startswith("value:"):  # a field of the form: "value:frequency_use=inner"
        name, _, value = step[6:].partition("=")
        run.setValue(name, value)
        _wait(lambda: run.values.get(name) == value, f"the form did not take {step}")
    elif step == "press:addSeriesButton":
        dialog = window.findChild(QObject, "seriesDialog")
        _wait(lambda: dialog.property("opened"), "the series dialog did not open")
        _wait(lambda: _in_runs(window, "seriesValuesInput"), "no focus in the values")
    elif step.startswith("type:") and view.dialog == "seriesDialog":
        add = window.findChild(QObject, "seriesAdd")
        _wait(lambda: add.property("enabled"), "the series was not good")
    elif step == "click:seriesWaitBetween":
        wait = window.findChild(QObject, "seriesWaitBetween")
        _wait(lambda: wait.property("checked"), "the wait switch did not turn on")
        end = time.monotonic() + 0.4  # the knob finishes its slide
        _settle(lambda: time.monotonic() > end)


def _runs_project(data: Path) -> Path:
    """The folder of the project the first person opens (their last one)."""
    from nanoapp_core.datafolder import DataFolder

    data_folder = DataFolder(data)
    user = data_folder.users()[0]
    return data_folder.project_folder(user, _LAST_PROJECT[user.settings.name])


def _after_runs_step(window, running, view: AppView, step: str) -> None:  # noqa: ANN001
    """Wait for what a step of a Runs picture starts: the project, the list, a run, its details."""
    from PySide6.QtCore import QObject

    bridges = running.bridges
    if step == "enter":
        _wait(lambda: bridges.shell.project != "", "the project did not open")
    elif step == "3":
        _wait(lambda: bridges.shell.section == "runs", "the Runs section did not open")
        if view.runs == "loading":
            _wait(lambda: bridges.runs.loading, "the list did not start loading")
        elif view.runs == "empty":
            _wait(lambda: _find(window, "noRuns", visible=True), "no empty list")
        else:
            _wait(
                lambda: not bridges.runs.loading and len(bridges.runs.rows) > 0,
                "the list did not arrive",
            )
        if view.runs != "loading":
            _wait(lambda: _in_runs(window), "the focus did not reach the Runs screen")
    elif step == "open":
        _wait(lambda: bridges.runs.opened.get("folder"), "the run did not open")
        _wait(lambda: _find(window, "runResult", visible=True), "no result line")
        _wait(lambda: _in_runs(window, "runView"), "the focus did not reach the run")
        _wait(lambda: not bridges.runs.opened.get("loading", False), "still reading")
    elif step == "compared":  # the runs are read on a thread, the plots come after
        _wait(lambda: _find(window, "compareTitle", visible=True), "no plot to compare")
    elif step == "type:zzz":
        _wait(lambda: _find(window, "nothingFound", visible=True), "nothing found")
    elif step == "delete":
        dialog = window.findChild(QObject, "trashRunDialog")
        _wait(
            lambda: dialog is not None and dialog.property("opened"),
            "the trash dialog did not open",
        )
    elif step == "space":
        _wait(lambda: _find(window, "detailsBlock", visible=True), "no details")


def _in_runs(window, name: str = "runsScreen") -> bool:  # noqa: ANN001
    """The keyboard focus is inside the item called `name` (the Runs screen, or the opened run)."""
    item = window.activeFocusItem()
    while item is not None:
        if item.objectName() == name:
            return True
        item = item.parentItem() if hasattr(item, "parentItem") else None
    return False


def _preparing_shown(window) -> bool:  # noqa: ANN001
    """The status of the first instrument card shows the 42 seconds (false while there is no card)."""
    status = _find(window, "instrumentStatus")
    return status is not None and ":42" in (status.property("text") or "")


def _is_flat(image) -> bool:  # noqa: ANN001
    """True when the picture is empty or one single colour."""
    if image.isNull() or image.width() == 0 or image.height() == 0:
        return True
    first = image.pixel(0, 0)
    step_x = max(1, image.width() // 64)
    step_y = max(1, image.height() // 64)
    return all(
        image.pixel(x, y) == first
        for y in range(0, image.height(), step_y)
        for x in range(0, image.width(), step_x)
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m tools.shots",
        description="Draw views off-screen to PNG files.",
    )
    parser.add_argument("out_dir", metavar="OUT_DIR", type=Path)
    parser.add_argument(
        "--only",
        nargs="+",
        metavar="NAME",
        choices=sorted(VIEWS),
        help="draw only these views (default: all)",
    )
    parser.add_argument(
        "--size", metavar="WIDTHxHEIGHT", help="window size, instead of the view's own"
    )
    parser.add_argument(
        "--steady",
        action="store_true",
        help="every view works in the same folder path, so the pictures do not depend on where they were made",
    )
    args = parser.parse_args(sys.argv[1:] if argv is None else list(argv))
    size_override: tuple[int, int] | None = None
    if args.size:
        try:
            width, _, height = args.size.lower().partition("x")
            size_override = (int(width), int(height))
            if min(size_override) < 1:
                raise ValueError
        except ValueError:
            parser.error("--size must look like 800x600")

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "Basic")

    with tempfile.TemporaryDirectory(prefix="nanoapp-shots-") as temp:
        _isolate_user_folders(Path(temp))
        return _run(args.out_dir, args.only or list(VIEWS), size_override, args.steady)


@contextlib.contextmanager
def _sample_folder(steady: bool):  # noqa: ANN202
    """The folder a view's app works in; its path shows in some pictures (the plugins, the checks).

    `steady`: the same path every time (`<temp>/nanoapp-sample`, empty, and the folder itself is the
    lock, so a second picture tool waits its turn); else a new one, so tools can run side by side."""
    if not steady:
        with tempfile.TemporaryDirectory(prefix="nanoapp-sample-") as work:
            yield Path(work)
        return
    work = Path(tempfile.gettempdir()) / "nanoapp-sample"
    deadline = time.monotonic() + _STEADY_WAIT
    while True:
        try:
            work.mkdir()
            break
        except FileExistsError:
            if _lock_is_stale(work):
                _remove_stale_lock(work)
                continue
            if time.monotonic() > deadline:
                raise ShotTimeout(
                    f"{work} is held by another picture tool (or left by one that was killed: remove it)"
                ) from None
            time.sleep(0.2)
    try:
        (work / _OWNER_FILE).write_text(
            f"{os.getpid()} {_process_start(os.getpid()) or ''}", "utf-8"
        )
        yield work
    finally:
        shutil.rmtree(work, ignore_errors=True)


_OWNER_FILE = ".owner"  # in the steady folder: "<pid> <start time>" of the picture tool that holds it


def _process_start(pid: int) -> str | None:
    """A token for when process `pid` started: None if it is gone, "" if it lives but the token is unknown."""
    if sys.platform == "win32":
        import ctypes  # noqa: PLC0415
        from ctypes import wintypes  # noqa: PLC0415

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.restype = wintypes.HANDLE
        handle = kernel.OpenProcess(
            0x1000, False, pid
        )  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return (
                "" if ctypes.get_last_error() == 5 else None
            )  # access denied: it lives
        try:
            code = wintypes.DWORD()
            if (
                kernel.GetExitCodeProcess(handle, ctypes.byref(code))
                and code.value != 259
            ):  # STILL_ACTIVE
                return None
            created, other = (wintypes.FILETIME() for _ in range(2))
            if not kernel.GetProcessTimes(
                handle, ctypes.byref(created), *(ctypes.byref(other),) * 3
            ):
                return ""
            return str((created.dwHighDateTime << 32) | created.dwLowDateTime)
        finally:
            kernel.CloseHandle(handle)
    proc = Path(f"/proc/{pid}/stat")
    if proc.parent.parent.is_dir() and Path("/proc/self/stat").exists():  # Linux
        try:
            fields = proc.read_text("utf-8").rpartition(")")[2].split()
        except OSError:
            return None
        return (
            None if fields[0] == "Z" else fields[19]
        )  # state; start time, in clock ticks
    try:  # macOS and the other Unixes
        out = subprocess.run(
            ["ps", "-o", "lstart=", "-p", str(pid)],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        ).stdout.strip()
    except OSError, subprocess.SubprocessError:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return None
        except OSError:
            pass
        return ""
    return out or None


def _lock_is_stale(work: Path) -> bool:
    """The steady folder's owner is gone (or, with no owner file, the folder is older than the wait)."""
    try:
        pid, _, start = (work / _OWNER_FILE).read_text("utf-8").partition(" ")
        now = _process_start(int(pid))
    except FileNotFoundError:
        try:
            return time.time() - work.stat().st_mtime > _STEADY_WAIT
        except OSError:
            return False
    except OSError, ValueError:
        return True  # an owner file that cannot be read or understood
    return now is None or bool(
        start and now and now != start
    )  # a different start: the pid was reused


def _remove_stale_lock(work: Path) -> None:
    """Clear a dead owner's folder. It is renamed away first, so of two tools only one clears it."""
    gone = work.with_name(f"{work.name}.stale-{os.getpid()}")
    try:
        work.rename(gone)
    except OSError:
        return
    if gone.is_symlink():
        gone.unlink(missing_ok=True)
    else:
        shutil.rmtree(gone, ignore_errors=True)


def _save(image, out_dir: Path, label: str, problems: list[str]) -> None:  # noqa: ANN001
    """Write one picture, or say why not."""
    if image is None:
        problems.append(f"{label}: no picture")
    elif _is_flat(image):
        problems.append(f"{label}: the picture is empty (one flat colour)")
    elif not image.save(str(out_dir / f"{label}.png")):
        problems.append(f"{label}: could not write the file")


def _run(
    out_dir: Path,
    names: list[str],
    size_override: tuple[int, int] | None,
    steady: bool = False,
) -> int:
    from PySide6.QtCore import QCoreApplication, QStandardPaths, QTranslator
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQuickControls2 import QQuickStyle

    from nanoapp import fonts
    from nanoapp.app import I18N_DIR

    QStandardPaths.setTestModeEnabled(True)
    QQuickStyle.setStyle("Basic")
    app = QGuiApplication.instance() or QGuiApplication(["nanoapp-shots"])
    fonts.load()  # the shipped Inter, as the app does before it draws anything
    app.styleHints().setCursorFlashTime(
        0
    )  # a text cursor that blinks is on in every picture
    out_dir.mkdir(parents=True, exist_ok=True)

    problems: list[str] = []
    for code in _languages(I18N_DIR):
        translator = QTranslator()
        if code != "en":
            if not translator.load(str(I18N_DIR / f"app_{code}.qm")):
                problems.append(f"could not load the translation {code}")
                continue
            QCoreApplication.installTranslator(translator)
        for name in names:
            view = VIEWS[name]
            size = size_override or (view.width, view.height)
            for scheme in SCHEMES:
                label = f"{name}-{scheme}-{code}"
                with _sample_folder(steady) as work:
                    image = _draw_app(
                        replace(view, width=size[0], height=size[1]),
                        scheme,
                        code,
                        work,
                        problems,
                        label,
                    )
                _save(image, out_dir, label, problems)
        if code != "en":
            QCoreApplication.removeTranslator(translator)

    if problems:
        print("\n".join(problems), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
