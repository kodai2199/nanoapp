"""Author text reaches QML in the app's language, and follows it when it changes (M6 words, step 2)."""

from pathlib import Path
from typing import Any

from nanoapp.bridges import AppContext, register
from nanoapp.bridges._text import column_label, in_language

from tests.bridges_support import FakeFactory, Set, act, enter_project, until
from tests.run_support import FakeControls
from tools.fakes.run import make_offer

pytest_plugins = ("tests.bridges_support", "tests.run_support")

NAME = {"en": "Transfer curve", "it": "Curva di trasferimento"}
PARAMETERS = (
    {
        "name": "vds",
        "type": "float",
        "label": {"en": "Drain voltage", "it": "Tensione di drain"},
        "help": {"en": "Fixed while Vg sweeps.", "it": "Fissa mentre Vg varia."},
    },
    {"name": "n", "type": "int", "label": "Points", "help": "How many."},
    {"name": "tag", "type": "str"},
)


def test_in_language_gives_the_text_the_language_or_the_english_one() -> None:
    assert in_language("Plain", "it") == "Plain"
    assert in_language(NAME, "it") == "Curva di trasferimento"
    assert in_language(NAME, "en") == "Transfer curve"
    assert in_language(NAME, "de") == "Transfer curve"
    assert in_language(None, "it") == ""


def test_author_text_follows_the_language_with_no_restart(
    qapp: Any,
    tmp_path: Path,
    context: AppContext,
    fake_live: FakeFactory,
    controls: FakeControls,
) -> None:
    folder = tmp_path / "i18n"
    folder.mkdir()
    (folder / "app_it.qm").write_bytes(b"not a catalogue")  # still a language
    context.live_factory, context.app_root = fake_live, None
    context.control_factory = controls
    controls.setup = lambda control: setattr(
        control, "offer_list", [make_offer(name=NAME, parameters=PARAMETERS)]
    )
    made = register(context, folder)  # the wiring the app has: no engine, no QML
    try:
        shown = Set(
            context,
            made.shell,
            made.users,
            made.projects,
            made.settings,
            made.language,
            made.finder,
            made.bench,
        )
        enter_project(shown)
        until(lambda: controls.made and not made.experiments.loading, what="offers")
        until(lambda: made.experiments.offers, what="the offers")
        made.experiments.open("plug:mod:exp")
        until(lambda: made.run.folderName, what="the first check")
        changes: list[int] = []
        made.experiments.offersChanged.connect(lambda: changes.append(1))
        made.run.experimentChanged.connect(lambda: changes.append(2))

        def seen() -> tuple:
            (offer,) = made.experiments.offers
            form = made.run.experiment
            assert form["name"] == offer["name"]
            return (
                offer["name"],
                [(p["label"], p["help"]) for p in form["parameters"]],
                [p["label"] for p in offer["parameters"]],
            )

        english = (
            "Transfer curve",
            [
                ("Drain voltage", "Fixed while Vg sweeps."),
                ("Points", "How many."),
                ("tag", ""),
            ],
            ["Drain voltage", "Points", "tag"],
        )
        assert seen() == english
        assert act(made.language, "setLanguage", code="it")["ok"]
        assert seen() == (
            "Curva di trasferimento",
            [
                ("Tensione di drain", "Fissa mentre Vg varia."),
                ("Points", "How many."),
                ("tag", ""),
            ],
            ["Tensione di drain", "Points", "tag"],
        )
        assert 1 in changes and 2 in changes
        assert act(made.language, "setLanguage", code="en")["ok"]
        assert seen() == english
    finally:
        act(made.language, "setLanguage", code="en")
        made.close()


def test_plots_are_named_from_the_column_labels_in_the_apps_language(
    qapp: Any,
    tmp_path: Path,
    context: AppContext,
    fake_live: FakeFactory,
    controls: FakeControls,
) -> None:
    labels = {
        "vg": {"en": "Vg", "it": "Vg"},
        "ids": {"en": "Current", "it": "Corrente"},
    }
    folder = tmp_path / "i18n"
    folder.mkdir()
    (folder / "app_it.qm").write_bytes(b"not a catalogue")
    context.live_factory, context.app_root = fake_live, None
    context.control_factory = controls
    controls.setup = lambda control: setattr(
        control, "offer_list", [make_offer(column_labels=labels)]
    )
    made = register(context, folder)
    try:
        shown = Set(
            context,
            made.shell,
            made.users,
            made.projects,
            made.settings,
            made.language,
            made.finder,
            made.bench,
        )
        enter_project(shown)
        until(lambda: made.experiments.offers, what="the offers")
        made.experiments.open("plug:mod:exp")
        until(lambda: made.run.folderName, what="the first check")
        assert made.run.experiment["columns"] == {"vg": "Vg", "ids": "Current"}
        assert act(made.language, "setLanguage", code="it")["ok"]
        assert made.run.experiment["columns"] == {"vg": "Vg", "ids": "Corrente"}
    finally:
        act(made.language, "setLanguage", code="en")
        made.close()


def test_a_column_without_a_label_is_named_by_its_id() -> None:
    assert column_label({}, "ids", "it") == "ids"
    assert column_label({"ids": "Current"}, "ids", "it") == "Current"
