"""The guide page of the screen in hand on the Experiments section (M6.2, G4): the list of
experiments is "experiments", an experiment's page (form, Start, plot, log) is "run"."""

from __future__ import annotations

from PySide6.QtCore import Qt
from tests.experiment_page_support import FORM, open_page
from tests.experiments_screen_support import Make, offer

pytest_plugins = (
    "tests.bridges_support",
    "tests.bench_screen_support",
    "tests.experiments_screen_support",
)

LISTED = (FORM, offer("Resistance over time", roles=(("probe", "SourceMeter"),)))


def test_an_experiments_page_is_the_run_page_and_the_list_is_experiments(
    experiments_screen: Make,
) -> None:
    screen = experiments_screen(LISTED, real_open=True)
    shown = screen.shown
    assert shown.window.property("guidePage") == "experiments"
    open_page(screen, FORM.ref)
    assert shown.window.property("guidePage") == "run"
    shown.key(Qt.Key.Key_Escape)
    shown.wait_until(lambda: screen.cards() == 2, "the list again")
    assert shown.window.property("guidePage") == "experiments"
