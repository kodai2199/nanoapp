"""The worker process: ``python -m nanoapp_sdk worker <module:object>``. Standard library only.

The app core starts one worker per driver and experiment plugin, with the
plugin folder as working directory, and talks to it over stdin and stdout
with ``protocol.Channel``. The author's code is the one of milestone M1: the same ``run``
object, roles, limits, Stop and Pause, whether a run is in one process (``testing.start``)
or spread over workers. Private: not part of the plugin API.

The notices a worker sends are listed beside the code that sends them; the requests and
notices it understands are the keys of ``_handlers`` and ``_notices`` of the class.

This module picks the worker class; ``supervision`` holds what all workers share,
``driver_dispatch`` the driver's and ``run_dispatch`` the experiment's and analysis'.
"""

from __future__ import annotations

import importlib
import io
import os
import signal
import sys
import traceback
from pathlib import Path

from nanoapp_sdk.declare._signature import declared_kind
from nanoapp_sdk.transport.driver_dispatch import _DriverWorker
from nanoapp_sdk.transport.run_dispatch import _AnalysisWorker, _ExperimentWorker
from nanoapp_sdk.transport.supervision import _exit


class _Quiet(io.FileIO):
    """Writes that cannot fail: with the app gone nobody reads, and a ``print`` in a
    driver must not stop the walk to zero."""

    def write(self, data):
        try:
            return super().write(data)
        except OSError:
            return memoryview(data).nbytes


def _quiet_output():
    """Every Python stream of the process: unbuffered onto stderr, as the core runs it."""
    stream = io.TextIOWrapper(
        _Quiet(2, "w", closefd=False),
        encoding=sys.stderr.encoding,
        errors=sys.stderr.errors,
        write_through=True,
    )
    sys.stderr.flush()
    sys.stdout = sys.stderr = sys.__stdout__ = sys.__stderr__ = stream


def main(entry: str) -> int:
    """Serve the entry until ``shutdown`` or the end of input. Never returns normally."""
    # A worker is controlled through its protocol only: the Ctrl+C of a terminal reaches
    # the whole process group, and the core answers it by itself.
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    out = os.fdopen(os.dup(1), "wb")  # the protocol keeps the real standard output
    os.dup2(2, 1)  # what the author prints, or a C library writes, goes to stderr
    _quiet_output()
    try:
        worker = _make(entry, out, sys.stdin.buffer)
    except SyntaxError as error:  # the author's mistake, one line as ``sync`` says it
        path = Path(error.filename or "")
        if not (error.lineno and path.is_file()):  # nothing to name: show where
            traceback.print_exc()
            _exit(1)
        if path.is_relative_to(os.getcwd()):
            path = path.relative_to(os.getcwd())
        print(f"{path.as_posix()}:{error.lineno}: {type(error).__name__}: {error.msg}")
        _exit(1)
    except BaseException:
        traceback.print_exc()
        _exit(1)
    _exit(worker.serve())


def _make(entry, out, source):
    module_name, colon, name = entry.partition(":")
    if not (module_name and colon and name):
        raise ValueError(f"the entry must be written module:object; got {entry!r}")
    sys.dont_write_bytecode = True  # a rewritten file must never meet a stale .pyc
    sys.path.insert(0, os.getcwd())
    importlib.invalidate_caches()
    obj = getattr(importlib.import_module(module_name), name)
    kind = declared_kind(obj)
    if kind == "driver":
        return _DriverWorker(entry, obj, out, source)
    if kind == "experiment":
        return _ExperimentWorker(entry, obj, out, source)
    if kind == "analysis":
        return _AnalysisWorker(entry, obj, out, source)
    raise TypeError(
        f"entry '{entry}' is neither an @experiment, an @analysis nor a @driver"
    )
