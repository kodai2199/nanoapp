"""Key labels say what the key is on this system (M6 step 10, K3): the app's Ctrl shortcuts are
the Command key on macOS, and `KeyLabels.system` is the one property that tells which system."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

from tests.harness.screen import ctrl_cap

LABELS = ["ctrlF", "ctrlI", "ctrlE", "ctrlEnter", "ctrlShiftEnter", "ctrlPeriod", "ctrlN", "ctrlU",
          "ctrlComma", "ctrl1", "ctrl2", "ctrl3"]  # fmt: skip


def labels_on(show_window: Callable[..., Any], system: str | None) -> dict[str, str]:
    """Every Ctrl label as a window shows it, for a pretended system (None: this one)."""
    pretend = f'KeyLabels.system = "{system}"' if system else ""
    texts = "\n".join(
        f'Text {{ objectName: "{name}"; text: KeyLabels.{name} }}' for name in LABELS
    )
    shown = show_window(
        f"Column {{ Component.onCompleted: {{ {pretend} }}\n{texts}\n}}", scheme="light"
    )
    shown.settle()
    return {name: shown.find(name).property("text") for name in LABELS}


def test_on_macos_the_ctrl_keys_are_command(show_window: Callable[..., Any]) -> None:
    labels = labels_on(show_window, "osx")
    assert labels["ctrlF"] == "⌘ F"
    assert labels["ctrlEnter"] == "⌘ ↵"
    assert labels["ctrlShiftEnter"] == "⌘ Shift ↵"
    assert labels["ctrl2"] == "⌘ 2"
    assert all(text.startswith("⌘ ") for text in labels.values())


@pytest.mark.parametrize("system", ["linux", "windows"])
def test_on_the_other_systems_they_stay_ctrl(
    show_window: Callable[..., Any], system: str
) -> None:
    labels = labels_on(show_window, system)
    assert labels["ctrlF"] == "Ctrl F"
    assert labels["ctrlComma"] == "Ctrl ,"
    assert labels["ctrl3"] == "Ctrl 3"
    assert all(text.startswith("Ctrl ") for text in labels.values())


@pytest.mark.parametrize(
    "system, platform", [("osx", "darwin"), ("linux", "linux"), ("windows", "win32")]
)
def test_the_tests_name_the_ctrl_key_as_the_app_does(
    show_window: Callable[..., Any],
    monkeypatch: pytest.MonkeyPatch,
    system: str,
    platform: str,
) -> None:
    """The one helper the key-cap tests use says what `KeyLabels` shows on each system."""
    monkeypatch.setattr("sys.platform", platform)
    labels = labels_on(show_window, system)
    assert ctrl_cap("F") == labels["ctrlF"]
    assert ctrl_cap("Shift \u21b5") == labels["ctrlShiftEnter"]
