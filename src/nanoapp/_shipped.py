"""Where the first-party plugins shipped inside an installed app live, and where their environments go."""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping
from pathlib import Path

from nanoapp_core.updates import read_install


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


def zip_root() -> Path | None:
    """The unzipped folder of a zip install (the one holding `install.toml`), None for any other install."""
    prefix = Path(sys.prefix)
    if read_install(prefix).kind != "zip":
        return None
    return prefix if (prefix / "install.toml").is_file() else prefix.parent


def envs_folder(
    environ: Mapping[str, str] | None = None,
    platform: str | None = None,
    home: Path | None = None,
) -> Path:
    """Where the shipped plugins' environments are built: the user's local app data, never the install.

    In a zip install (`install.toml` with `kind = "zip"` beside or above `sys.prefix`) they are
    prepared inside the zip, in `<zip root>/envs`, so the zip needs no write rights and no network.

    The per-OS places are those of `nanoapp_core.names.system_folders`: Windows `%LOCALAPPDATA%`, macOS
    `~/Library/Application Support`, Linux `$XDG_DATA_HOME` or `~/.local/share`. Nothing is created.
    """
    root = zip_root()
    if root is not None:
        return root / "envs"
    env = os.environ if environ is None else environ
    plat = sys.platform if platform is None else platform
    home = Path.home() if home is None else home
    if plat == "win32":
        local = env.get("LOCALAPPDATA")
        return (
            (Path(local) if local else home / "AppData" / "Local") / "NanoApp" / "envs"
        )
    if plat == "darwin":
        return home / "Library" / "Application Support" / "NanoApp" / "envs"
    data = env.get("XDG_DATA_HOME", "")
    base = (
        Path(data) if data and Path(data).is_absolute() else home / ".local" / "share"
    )
    return base / "nanoapp" / "envs"
