"""NanoApp: the desktop shell for lab work."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("nanoapp")
except PackageNotFoundError:
    __version__ = "0.0.0"
