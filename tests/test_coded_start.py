"""Why a run cannot start, in the app's language: the core refuses with a code and facts (the sentence
stays for the command line), the bridge tells them, the QML words them (en and it, re-worded on a language
switch); a code nobody worded shows the core's sentence."""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest
from nanoapp_core.errors import Refused

from nanoapp.bridges.experiments import start_refusal
from nanoapp.bridges.queue import _checked

I18N = Path(__file__).resolve().parents[1] / "src" / "nanoapp" / "i18n"

# code, facts (as the core gives them), then the sentence in en and in it
WORDED = [
    (
        "wrong-shape",
        ("gate", "list"),
        "gate is a list of channels",
        "gate è un elenco di canali",
    ),
    ("wrong-shape", ("gate", "single"), "gate is one channel", "gate è un solo canale"),
    (
        "list-too-short",
        ("src", 1, 2),
        "src needs at least 2 channels; the bench gives 1",
        "src richiede almeno 2 canali; il banco di misura ne dà 1",
    ),
    (
        "list-too-long",
        ("src", 4, 3),
        "src takes at most 3 channels; the bench gives 4",
        "src accetta al massimo 3 canali; il banco di misura ne dà 4",
    ),
    (
        "missing-role",
        ("gate", "DCSource"),
        "gate needs a channel",
        "Serve un canale per gate",
    ),
    (
        "wrong-kind",
        ("src", "Source meter", "Source meter", ["level", "set_level"]),
        "The instrument for src lacks what the experiment needs: level, set_level",
        "Allo strumento per src manca quanto serve all’esperimento: level, set_level",
    ),
    (
        "wrong-kind",
        ("src", "Source meter", ["Voltmeter", "Lock-in"]),
        "src needs this kind of instrument: Source meter (not Voltmeter, Lock-in)",
        "src richiede questo tipo di strumento: Source meter (non Voltmeter, Lock-in)",
    ),
    (
        "unknown-channel",
        ("gate", "z", "smu1", ["a", "b"]),
        "points at channel “z” of smu1, which has: a, b",
        "indica il canale “z” di smu1, che ha: a, b",
    ),
    (
        "instrument-in-run",
        ("smu1",),
        "smu1 is in use by the run that is going",
        "smu1 è in uso nella misura in corso",
    ),
    (
        "instrument-missing",
        ("smu1",),
        "smu1 is not on this bench",
        "smu1 non è su questo banco di misura",
    ),
    (
        "instrument-absent",
        ("gate", "smu9"),
        "gate is bound to smu9, which this PC does not have",
        "gate indica smu9, che questo computer non ha",
    ),
    (
        "instrument-not-connected",
        ("smu1", "failed", "Cannot reach"),
        "smu1 is not connected",
        "Nessuna connessione con smu1",
    ),
    (
        "instrument-refused-run",
        ("smu1", "compliance"),
        "smu1 refused the run. The instrument says: “compliance”",
        "smu1 ha rifiutato la misura. Lo strumento riporta: “compliance”",
    ),
    ("borrowed", (), "on loan from the bench", "prestati dal banco di misura"),
    ("no-limits", ("smu1:a",), "smu1:a has no limits", "smu1:a non ha limiti"),
    (
        "lock-outdated",
        ("",),
        "its lock file is out of date",
        "il file di blocco non è aggiornato",
    ),
    (
        "save-record",
        ("disk full",),
        "The run cannot be saved. The record says: “disk full”",
        "La misura non si può salvare. Il registro riporta: “disk full”",
    ),
    (
        "experiment-refused",
        ("bad value",),
        "The experiment refused to start. The experiment says: “bad value”",
        "L’esperimento ha rifiutato di partire. L’esperimento riporta: “bad value”",
    ),
    ("still-unsafe", ("x",), "may NOT be safe", "potrebbero NON essere sicuri"),
    ("no-run", (), "No run is going", "Nessuna misura in corso"),
]


@contextmanager
def language(code: str, engine: Any) -> Iterator[None]:
    from PySide6.QtCore import QCoreApplication, QTranslator

    translator = QTranslator()
    if code == "it":
        assert translator.load(str(I18N / "app_it.qm"))
    QCoreApplication.installTranslator(translator)
    engine.retranslate()
    try:
        yield
    finally:
        QCoreApplication.removeTranslator(translator)
        engine.retranslate()


def refusal(code: str, detail: tuple) -> Refused:
    return Refused(f"core sentence of {code}", code, detail)


def said(load_qml: Any, code: str, detail: tuple, action: str = "start") -> Any:
    """What the Experiment page says for `Run.refused(action, code, detail)`."""
    sent = start_refusal(refusal(code, detail))
    told = (
        sent[1] if isinstance(sent[1], str) else json.dumps(sent[1])
    )  # as `Run._refuse`
    return load_qml(
        "import QtQuick\nimport NanoApp.Screens\n"
        f"QtObject {{ property string text: ExperimentWords.pageRefusal({action!r}, "
        f"{sent[0]!r}, {json.dumps(told)}, []) }}"
    )


@pytest.mark.parametrize("code, detail, en, it", WORDED)
def test_each_refusal_reads_in_english_and_italian(
    load_qml: Any, qml_engine: Any, code: str, detail: tuple, en: str, it: str
) -> None:
    words = said(load_qml, code, detail)
    assert words.property("text").startswith("Could not start: ")
    assert en in words.property("text")
    assert "core sentence" not in words.property("text")
    with language("it", qml_engine):  # the open surface is worded again
        assert it in words.property("text")
        assert words.property("text").startswith("Non è stato possibile avviare")
    assert en in words.property("text")  # and back


def test_a_code_nobody_worded_shows_the_cores_sentence(load_qml: Any) -> None:
    words = said(load_qml, "from-the-future", ("a",))
    assert words.property("text") == "Could not start: core sentence of from-the-future"


def test_an_uncoded_refusal_stays_the_sentence() -> None:
    assert start_refusal(Refused("Something odd.")) == ("refused", "Something odd.")


def test_the_facts_of_a_coded_refusal_reach_the_screen_with_the_sentence() -> None:
    code, detail = start_refusal(refusal("instrument-absent", ("gate", "smu9")))
    assert (code, detail) == (
        "instrument-absent",
        ["gate", "smu9", "core sentence of instrument-absent"],
    )


def test_a_queued_run_that_no_longer_fits_keeps_its_code_and_facts(
    load_qml: Any, qml_engine: Any
) -> None:
    held = _checked(
        "refused",
        (
            (),
            {
                "": (
                    "start-refused",
                    (
                        "instrument-missing",
                        ("smu1",),
                        "Instrument smu1 is not on this bench.",
                    ),
                )
            },
        ),
    )
    assert held["refusal"] == {
        "code": "instrument-missing",
        "detail": ["smu1", "Instrument smu1 is not on this bench."],
    }
    words = load_qml(
        "import QtQuick\nimport NanoApp.Screens\n"
        f"QtObject {{ property string text: ExperimentWords.heldText({{code: 'refused', "
        f"refusal: {json.dumps(held['refusal'])}, blockers: [], problems: {{}}}}, []) }}"
    )
    assert words.property("text") == "Cannot start: smu1 is not on this bench"
    with language("it", qml_engine):
        assert words.property("text").endswith("smu1 non è su questo banco di misura")
