"""A refusal a bridge says reaches a screen (the kit's one `refused(action, code, detail)`).

A bridge that says `refused` and has no QML to hear it is a failure the user never sees. Each bridge
is heard by an `onRefused` handler on its singleton, or keeps the last one in a `message` state a
screen reads. The behaviour of each screen is tested where the screen is (`test_settings_pages.py`,
`test_start_update.py`).
"""

from __future__ import annotations

import dataclasses
import re
from pathlib import Path
from typing import get_args, get_type_hints

from nanoapp.bridges import _NAMES, Bridges
from nanoapp.bridges.base import Bridge

QML = Path(__file__).resolve().parent.parent.parent / "src" / "nanoapp" / "qml"


def test_every_bridge_with_a_refused_signal_is_heard_by_some_screen() -> None:
    text = "\n".join(path.read_text(encoding="utf-8") for path in QML.rglob("*.qml"))
    unheard = []
    hints = get_type_hints(Bridges)
    for field in dataclasses.fields(Bridges):
        kinds = get_args(hints[field.name]) or (hints[field.name],)
        if not any(
            issubclass(kind, Bridge) for kind in kinds if kind is not type(None)
        ):
            continue
        name = next(n for n in _NAMES if n.lower() == field.name)
        heard = re.search(
            rf"target:\s*{name}\s*\n(?:(?!target:)[^\n]*\n){{0,40}}?[^\n]*onRefused",
            text,
        )
        shown = re.search(rf"\b{name}\.message\b", text)
        if not heard and not shown:
            unheard.append(name)
    assert unheard == []
