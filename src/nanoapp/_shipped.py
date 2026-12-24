"""Where the first-party plugins shipped inside an installed app live, and where their environments go."""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping
from pathlib import Path, PurePosixPath

from nanoapp_core.environments import env_path, keep_outside, repair_home
from nanoapp_core.settings import plugin_folders
from nanoapp_core.updates import read_install


def checkout_folder() -> Path | None:
    """The folder that holds `plugins/` beside `src/` when the app runs from a checkout, else None.
    The same test as `checkout_root()` in `bridges/context.py`, without importing Qt."""
    root = Path(__file__).resolve().parents[2]
    if (root / "plugins").is_dir() and (root / "src" / "nanoapp").is_dir():
        return root
    return None


def shipped_plugins() -> Path | None:
    """The folder that holds the plugins shipped in this installed app; None in a checkout."""
    if checkout_folder() is not None:
        return None  # the checkout's own plugins win there
    folder = Path(__file__).resolve().parent / "plugins"
    return folder if folder.is_dir() else None


def shipped_index() -> Path:
    """The copy of `plugins-index.toml` the release carries (the repository's own in a checkout)."""
    root = checkout_folder() or Path(__file__).resolve().parent
    return root / "plugins-index.toml"


def zip_root() -> Path | None:
    """The unzipped folder of a zip install (the one holding `install.toml`), None for any other install.
    An AppImage is the Linux zip mounted read-only: its mount is that folder (specs/tech_stack.html, "AppImage")."""
    prefix = Path(sys.prefix)
    if read_install(prefix).kind not in ("zip", "appimage"):
        return None
    return prefix if (prefix / "install.toml").is_file() else prefix.parent


def envs_folder(
    environ: Mapping[str, str] | None = None,
    platform: str | None = None,
    home: Path | None = None,
) -> Path:
    """Where the shipped plugins' environments are built: the user's local app data, never the install.

    In a zip install (`install.toml` with `kind = "zip"` beside or above `sys.prefix`) or an AppImage
    (`kind = "appimage"`) they are prepared inside, in `<zip root>/envs`, so it needs no write rights
    and no network.

    The per-OS places are those of `nanoapp_core.names.system_folders`: Windows `%LOCALAPPDATA%`, macOS
    `~/Library/Application Support`, Linux `$XDG_DATA_HOME` or `~/.local/share`. Nothing is created.
    """
    root = zip_root()
    if root is not None:
        return root / "envs"
    return _local_data(environ, platform, home) / "envs"


def author_root() -> Path:
    """Where the app keeps its copies of the authors' plugins and their environments: the
    user's local app data, never inside a zip or an AppImage. Not beside the shipped plugins'
    environments, which tidying these must never reach."""
    return _local_data() / "authors"


def _local_data(
    environ: Mapping[str, str] | None = None,
    platform: str | None = None,
    home: Path | None = None,
) -> Path:
    """The app's folder in the user's local app data."""
    env = os.environ if environ is None else environ
    plat = sys.platform if platform is None else platform
    home = Path.home() if home is None else home
    if plat == "win32":
        local = env.get("LOCALAPPDATA")
        return (Path(local) if local else home / "AppData" / "Local") / "NanoApp"
    if plat == "darwin":
        return home / "Library" / "Application Support" / "NanoApp"
    data = env.get("XDG_DATA_HOME", "")
    # an XDG path is a POSIX one: "/x" is absolute here even where a drive letter is needed
    base = (
        Path(data)
        if data and PurePosixPath(data).is_absolute()
        else home / ".local" / "share"
    )
    return base / "nanoapp"


def register_shipped() -> Path | None:
    """The shipped plugins' folder, ready for use: an installed app's plugins are read-only
    files, so their environments go outside. Call before anything looks for a plugin."""
    shipped = shipped_plugins()
    if shipped is not None:
        keep_outside(shipped, envs_folder())
        repair_zip_envs(shipped)
    return shipped


def app_plugin_folders(settings: Path) -> list[Path]:
    """The folders the app finds plugins in, registered as at its start: for what runs them
    without a window."""
    shipped = register_shipped()
    return plugin_folders(settings, checkout_folder(), shipped=shipped)


def repair_zip_envs(shipped: Path) -> None:
    """In a zip install, point each shipped plugin's prepared environment at the zip's Python.

    An environment's ``pyvenv.cfg`` names the folder of the Python it was made from, and the
    folder the zip was unzipped to may have moved since. Call after `keep_outside`, before any
    worker starts; nothing happens outside a zip install.
    """
    root = zip_root()
    if root is None:
        return
    python = root / "python"
    if sys.platform != "win32":
        python = python / "bin"
    for folder in sorted(shipped.iterdir()):
        if (folder / "pyproject.toml").is_file():
            repair_home(env_path(folder), python)
