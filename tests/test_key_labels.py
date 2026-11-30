"""Key labels say what the key is on this system (M6 step 10, K3): the app's Ctrl shortcuts are
the Command key on macOS, and `KeyLabels.system` is the one property that tells which system."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

LABELS = ["ctrlK", "ctrlI", "ctrlE", "ctrlEnter", "ctrlShiftEnter", "ctrlPeriod", "ctrlN", "ctrlU",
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
    assert labels["ctrlK"] == "⌘ K"
    assert labels["ctrlEnter"] == "⌘ ↵"
    assert labels["ctrlShiftEnter"] == "⌘ Shift ↵"
    assert labels["ctrl2"] == "⌘ 2"
    assert all(text.startswith("⌘ ") for text in labels.values())


@pytest.mark.parametrize("system", ["linux", "windows"])
def test_on_the_other_systems_they_stay_ctrl(
    show_window: Callable[..., Any], system: str
) -> None:
    labels = labels_on(show_window, system)
    assert labels["ctrlK"] == "Ctrl K"
    assert labels["ctrlComma"] == "Ctrl ,"
    assert labels["ctrl3"] == "Ctrl 3"
    assert all(text.startswith("Ctrl ") for text in labels.values())
