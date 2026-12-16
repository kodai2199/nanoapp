"""The instruments' red banner keeps the problem as the bridge said it, so a language switch shows its words in the other language."""

from __future__ import annotations

import pytest
from nanoapp_core.errors import Refused
from nanoapp_sdk.problem import Problem

from tests.harness.instruments import Make, ready
from tests.bridges_support import until
from tests.screens.test_instruments_screen_explore import banner, switch

pytest_plugins = ("tests.bridges_support", "tests.harness.instruments")


@pytest.mark.parametrize(
    ("problem", "english", "italian"),
    [
        (
            Problem("in-run", {"name": "smu1"}),
            "A run is using smu1: wait for it to end.",
            "Una misura sta usando smu1",
        ),
        (
            Problem("not-found", {"name": "smu1"}),
            "“smu1” is not there any more.",
            "“smu1” non c’è più.",
        ),
    ],
)
def test_the_banner_shows_the_other_language_when_the_language_changes(
    instruments_screen: Make, problem: Problem, english: str, italian: str
) -> None:
    screen = ready(instruments_screen)
    screen.live.refuse["connect"] = Refused(problem)
    screen.instruments.connectInstrument("smu1")
    until(lambda: banner(screen), what="the banner")
    assert screen.handle("banners.messageBanner").property("text") == english
    switch(screen, "it")
    assert (
        screen.handle("banners.messageBanner").property("text").startswith(italian[:20])
    ), screen.handle("banners.messageBanner").property("text")
    assert english not in screen.handle("banners.messageBanner").property("text")
    switch(screen, "en")
    assert screen.handle("banners.messageBanner").property("text") == english
    # closing it still works
    screen.shown.click(screen.handle("banners.messageBanner").part("closeButton"))
    until(lambda: not banner(screen), what="the banner closed")
