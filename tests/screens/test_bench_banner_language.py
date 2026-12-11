"""The bench's red banner keeps the code and the facts of the refusal, so a language switch words it again."""

from __future__ import annotations

import pytest
from nanoapp_core.errors import BenchRefused

from tests.bench_screen_support import Make, ready
from tests.bridges_support import until
from tests.screens.test_bench_screen_explore import banner, switch

pytest_plugins = ("tests.bridges_support", "tests.bench_screen_support")


@pytest.mark.parametrize(
    ("code", "detail", "english", "italian"),
    [
        (
            "in-run",
            "smu1",
            "A run is using smu1: wait for it to end.",
            "Una misura sta usando smu1",
        ),
        ("not-found", "smu1", "“smu1” is not there any more.", "“smu1” non c’è più."),
    ],
)
def test_the_banner_is_worded_again_when_the_language_changes(
    bench_screen: Make, code: str, detail: str, english: str, italian: str
) -> None:
    screen = ready(bench_screen)
    screen.live.refuse["connect"] = BenchRefused(code, detail)
    screen.bench.connectInstrument("smu1")
    until(lambda: banner(screen), what="the banner")
    assert screen.prop("benchMessage", "text") == english
    switch(screen, "it")
    assert screen.prop("benchMessage", "text").startswith(italian[:20]), screen.prop(
        "benchMessage", "text"
    )
    assert english not in screen.prop("benchMessage", "text")
    switch(screen, "en")
    assert screen.prop("benchMessage", "text") == english
    # closing it still works
    screen.shown.click(screen.one("benchMessage").named_below("messageClose"))
    until(lambda: not banner(screen), what="the banner closed")
