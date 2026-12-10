"""Every screen's keys and the hints that tell them come from one `AppActions` list (M8.0.1, stage I2).

The rule, on the real window: each screen's kit declares nothing wrong (`problems` is empty), the
status line says what the kit of the screen in hand says, and no key of the kit is in no hint
(`problems`). The existing keyboard tests prove the keys do what they say."""

from __future__ import annotations

from typing import Any

import pytest

from tests.experiment_page_support import open_run
from tests.experiments_screen_support import ExperimentsScreen, Make

pytest_plugins = (
    "tests.bridges_support",
    "tests.bench_screen_support",
    "tests.experiments_screen_support",
)

KITS = {
    "overview": "overviewActions",
    "bench": "benchActions",
    "experiments": "experimentsActions",
    "runs": "runsActions",
}


def check(screen: ExperimentsScreen, kit_name: str) -> list[dict[str, Any]]:
    kit = screen.find(kit_name)
    assert kit.property("problems").toVariant() == []
    told = screen.find("statusLine").property("hints").toVariant()
    assert told == kit.property("hints").toVariant()
    assert told, f"{kit_name} tells nothing"
    return told


@pytest.mark.parametrize("section", sorted(KITS))
def test_each_section_screen_tells_what_its_kit_tells(
    experiments_screen: Make, section: str
) -> None:
    screen = experiments_screen(last="Transfer curve", section=None)
    assert screen.shown.bridges.shell.setSection(section)
    screen.shown.wait_until(
        lambda: bool(screen.find(f"{section}Screen").property("visible")),
        f"the {section} screen",
    )
    screen.shown.settle()
    check(screen, KITS[section])


@pytest.mark.parametrize("state", ["form", "running", "paused", "done"])
def test_the_experiment_page_tells_what_its_kit_tells(
    experiments_screen: Make, state: str
) -> None:
    found = open_run(experiments_screen, state)
    hints = check(found.screen, "experimentPageActions")
    assert hints[-1]["label"] == "sections"
