"""NanoApp: the desktop shell for lab work."""

import os
from importlib.metadata import PackageNotFoundError, version

# Qt's incremental garbage collector (on by default) crashes the app in QQmlConnections::setTarget when a
# popup opens: a segfault that comes and goes with what else is on the heap. 0 makes each collection
# run whole. Read when a QML engine is made, so it is set here, before any.
os.environ.setdefault("QV4_GC_TIMELIMIT", "0")

try:
    __version__ = version("nanoapp")
except PackageNotFoundError:
    __version__ = "0.0.0"
