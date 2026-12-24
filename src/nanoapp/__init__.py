"""NanoApp: the desktop shell for lab work."""

import os
from importlib.metadata import PackageNotFoundError, version

# Qt's incremental garbage collector (on by default) can free what is still in use: seen in 6.11.1 as a segfault
# in QQmlConnections::setTarget when a popup opens, and QV4_MM_CROSS_VALIDATE_INCREMENTAL_GC=1 reports the
# objects it misses. 0 makes each collection run whole, in under 20 ms. Read when a QML engine is made.
os.environ.setdefault("QV4_GC_TIMELIMIT", "0")

try:
    __version__ = version("nanoapp")
except PackageNotFoundError:
    __version__ = "0.0.0"
