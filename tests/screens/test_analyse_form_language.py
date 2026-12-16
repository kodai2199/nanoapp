"""The analyse form of the real `fet-analyses` plugin reads in the app's language, also when the language
is switched while it is open (what was typed stays). The form is the one the Use button of an analysis
result opens, found by the real plugin path (no test plugin)."""

from __future__ import annotations

from typing import Any


from tests.harness.runs import RunsScreen

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.instruments",
    "tests.harness.runs",
    "tests.runs_support",
)


def open_use_form(screen: RunsScreen) -> Any:
    screen.shown.click(screen.visible("view.useButton"))
    form = screen.handle("analyseForm")
    screen.wait(lambda: form.property("opened"), "the form")
    return form
