"""The Ctrl key cap as this system shows it: the app's Ctrl is the Command key on macOS (K3), so
`KeyLabels` writes `⌘ K` there and `Ctrl K` elsewhere. The tests that read a key cap ask here."""

from __future__ import annotations

import sys


def ctrl_cap(rest: str) -> str:
    """A chord on the app's Ctrl key as the screen writes it: `ctrl_cap("K")` is `Ctrl K`, or
    `⌘ K` on macOS. Read at each call, so a test can pretend another system (`KeyLabels.system` is
    `Qt.platform.os`, `osx` exactly where `sys.platform` is `darwin`)."""
    return f"{'⌘' if sys.platform == 'darwin' else 'Ctrl'} {rest}"
