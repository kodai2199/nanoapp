"""The refusals of a start, seen in the real window (off screen): the simulated source meter and the core's
test plugins, a real worker process each. Each refusal is provoked through the bench and the form, shown in
English, then the language is switched with the message open and it must read in Italian, with no English
left. With `NANOAPP_START_SHOTS=<folder>` every state is also saved as a picture there."""

from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import Qt

from tests.bridges_support import act, gone, until, worker_token  # noqa: F401
from tests.harness.keys import SLOW, Keys
from tests.screens.test_experiment_page_real import (
    Start,
    focus_card,
    make_context,
    ready_bench,
)
from tests.bridges.test_bridges_run_real import REF

pytest_plugins = ("tests.bridges_support",)

SHOTS = os.environ.get("NANOAPP_START_SHOTS", "")


def shoot(keys: Keys, name: str) -> None:
    if SHOTS:
        Path(SHOTS).mkdir(parents=True, exist_ok=True)
        assert keys.shown.grab().save(str(Path(SHOTS) / f"{name}.png"))


def message(keys: Keys) -> str:
    return keys.said("messageLine")


def clear(keys: Keys) -> None:
    """Close the page's message, so the next one is the one provoked."""
    from PySide6.QtCore import QMetaObject

    for found in keys.present("messageLine"):
        QMetaObject.invokeMethod(found.item(), "closed")  # what its close button does
    keys.wait(lambda: message(keys) == "", "the message closed", 10_000)


def open_page(keys: Keys) -> None:
    shown = keys.shown
    keys.key(Qt.Key.Key_2)
    keys.wait(lambda: shown.bridges.shell.section == "experiments", "Experiments")
    keys.wait(lambda: keys.focus_in("shell.experiments.grid"), "the list")
    focus_card(keys, "Tagged")
    keys.key(Qt.Key.Key_Return)
    keys.wait(lambda: keys.run.experiment.get("ref") == REF, "the page opens")
    keys.wait(lambda: keys.page_shown(), "the page")
    keys.wait(lambda: keys.run.canStart, "the form checked")


def refused_in_both(keys: Keys, name: str, english: str, italian: str) -> None:
    """The message is up in English; switched to Italian it is said again, with no English left."""
    language = keys.bridges.language
    assert act(language, "setLanguage", code="en")["ok"]
    keys.wait(lambda: english in message(keys), f"{name}: the message in English")
    keys.shown.settle()
    shoot(keys, f"{name}-en")
    assert act(language, "setLanguage", code="it")["ok"]
    keys.wait(lambda: italian in message(keys), f"{name}: the message in Italian")
    assert english not in message(keys)
    keys.shown.settle()
    shoot(keys, f"{name}-it")
    assert act(language, "setLanguage", code="en")["ok"]
    keys.shown.settle()
    assert english in message(keys), f"{name}: back in English: {message(keys)!r}"


def wait_line(keys: Keys, name: str, code: str, words: str) -> None:
    try:
        keys.wait(
            lambda: keys.said("header.startLine") == words,
            f"{name}: the line in {code}",
            10_000,
        )
    except BaseException as exc:
        raise AssertionError(
            f"{name} {code}: line {keys.said('header.startLine')!r} message {message(keys)!r}"
        ) from exc


def noted_in_both(keys: Keys, name: str, english: str, italian: str) -> None:
    """The cause is on the line under Start, in both languages, and the red message does not say it again."""
    language = keys.bridges.language
    for code, words in (("en", english), ("it", italian), ("en", english)):
        assert act(language, "setLanguage", code=code)["ok"]
        wait_line(keys, name, code, words)
        keys.shown.settle()
        assert message(keys) == "", (
            f"{name}: the message says it again: {message(keys)!r}"
        )
        if code == "it":
            shoot(keys, f"{name}-it")


def test_the_refusals_of_a_start_read_in_the_apps_language(
    start_app: Start,
    tmp_path: Path,
    worker_token: str,  # noqa: F811
) -> None:
    ctx = make_context(tmp_path)
    shown = start_app(context=ctx)
    keys = Keys(shown)
    bench = ready_bench(shown, ctx)
    pids = set(bench._life.live.pids())
    run = keys.run
    until(
        lambda: any(
            o["ref"] == REF and o["canStart"] for o in shown.bridges.experiments.offers
        ),
        what="startable",
    )
    open_page(keys)

    # a role with no channel
    bench.bind("gate", "")
    until(lambda: not run.canStart, what="the form sees the gate unbound")
    clear(keys)
    run.start()
    noted_in_both(
        keys, "role-unbound", "gate needs a channel", "Per gate serve un canale"
    )

    # a channel with no limits
    bench.bind("gate", "smu1:a")
    until(lambda: run.canStart, what="the form sees the gate bound")
    bench.setLimit("gate", "max_voltage", "")
    until(lambda: not run.canStart, what="the form sees the missing limit")
    clear(keys)
    run.start()
    noted_in_both(
        keys, "no-limits", "gate has incomplete limits", "gate ha limiti incompleti"
    )

    bench.setLimit("gate", "max_voltage", "10")
    until(lambda: run.canStart, what="the limit back")

    # the instrument is not connected
    bench.disconnectInstrument("smu1")
    until(lambda: bench.instruments[0]["state"] != "connected", what="disconnected")
    clear(keys)
    run.start()
    noted_in_both(
        keys, "not-connected", "smu1 is not connected", "Nessuna connessione con smu1"
    )
    bench.connectInstrument("smu1")
    until(lambda: bench.instruments[0]["state"] == "connected", what="connected")
    until(lambda: run.canStart, what="startable again", timeout=60)

    # a run already going
    run.start()
    keys.wait(lambda: run.busy or run.going, "the run begins", SLOW)
    clear(keys)
    run.start()
    keys.wait(lambda: message(keys) != "", "a message")
    refused_in_both(keys, "run-going", message(keys), "Non è stato possibile")
    run.stop()
    keys.wait(lambda: not run.busy, "the run ends", SLOW)

    shown.bridges.shell.leaveProject()
    if run.leaving == "asking":
        run.leaveConfirm()
    until(lambda: not bench.active, timeout=60, what="the project left")
    assert gone(list(pids)), f"workers left: {pids}"
