"""Where the first-party plugins shipped inside an installed app live."""

from __future__ import annotations

from pathlib import Path


def shipped_plugins() -> Path | None:
    """The folder that holds the plugins shipped in this installed app; None in a checkout."""
    here = Path(__file__).resolve().parent
    # A checkout has `plugins/` beside `src/`, as `checkout_root()` in `bridges/context.py` tests; that
    # module imports Qt, so the test is repeated here. The checkout's own plugins win there.
    root = here.parents[1]
    if (root / "plugins").is_dir() and (root / "src" / "nanoapp").is_dir():
        return None
    folder = here / "plugins"
    return folder if folder.is_dir() else None
