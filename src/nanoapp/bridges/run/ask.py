"""What a person asks of the run: pause, resume, stop, its folder, its exports and the failure's
details."""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

from nanoapp_core.errors import Refused
from nanoapp_core.problems import Problem

from nanoapp.bridges.run.parts import FINAL, drop_callbacks
from nanoapp.bridges.runs import EXPORT_KINDS

log = logging.getLogger("nanoapp.run")


class RunAsk:
    """Holds no state of its own: each ask goes to the control the hub has now (`no-run` when
    there is none), the folder and result from the bridge's values through `get(name)`. What it
    leaves outside, it is given: the data folder, `show_folder`, `write_export` and `copy` (the
    bridge looks them up at call time: tests replace them), `done(action, detail)` and the run
    on show for an export's result."""

    def __init__(
        self,
        *,
        hub: Any,
        get: Callable[[str], Any],
        launch: Callable[..., None],
        done: Callable[[str, str], None],
        data_folder: Callable[[], Path],
        show_folder: Callable[[Path, Path], bool | None],
        write_export: Callable[[Path, str], list[str]],
        copy: Callable[[str], None],
        view: Callable[[], Any],
        record: Callable[[list[str], Any], None],
    ) -> None:
        self._hub = hub
        self._get = get
        self._launch = launch
        self._done = done
        self._data_folder = data_folder
        self._show_folder = show_folder
        self._write_export = write_export
        self._copy = copy
        self._view = view
        self._record = record

    def release(self) -> None:
        drop_callbacks(self)

    def ask(self, call: Callable[[Any], Any]) -> None:
        control = self._hub.control
        if control is None:
            raise Refused(Problem("no-run"))
        call(control)

    def pause(self) -> None:
        self.ask(lambda control: control.pause())

    def resume(self) -> None:
        self.ask(lambda control: control.resume())

    def stop(self) -> None:
        """Ask the run to stop (never lost, even while it starts)."""
        control = self._hub.control
        if control is None:
            raise Refused(Problem("no-run"))
        if not control.stop() and not self._stop_queue():
            raise Refused(Problem("no-run"))

    def _stop_queue(self) -> bool:
        """A Stop with no run to stop: in the gap between two runs of a queue that is on,
        the queue holds as "stopped" instead (True)."""
        queue = self._hub.queue
        if queue is None:
            return False
        try:
            return bool(queue.stop())
        except Exception:  # defensive, Stop then says there is no run: logged
            log.exception("The queue was not stopped")
            return False

    def _folder(self) -> Path:
        folder = self._get("view")["folder"]
        if not folder:
            raise Refused(Problem("no-run"))
        return Path(folder)

    def show_folder(self) -> None:
        """Show the run's folder in the file manager."""
        folder = self._folder()
        shown = self._show_folder(folder, self._data_folder())
        if shown is None:
            raise Refused(Problem("not-found", {"name": str(folder)}))
        if not shown:
            raise Refused(Problem("os-error", {"reason": str(folder)}))
        self._done("showFolder", str(folder))

    def export(self, kind: str) -> None:
        """Write the finished run as `csv`, `feather` or `png` into its `exports/` folder."""
        if kind not in EXPORT_KINDS:
            raise Refused(Problem("unknown-format", {"format": kind}))
        folder = self._folder()
        if self._get("view")["busy"]:
            raise Refused(Problem("in-run", {"name": str(folder)}))
        self._launch("export", lambda: self._write_export(folder, kind), self.exported)

    def exported(self, paths: list[str]) -> None:
        self._record(paths, self._view())
        shown = (
            paths[0] if len(paths) == 1 else str(Path(paths[0]).parent) if paths else ""
        )
        self._done("export", shown)

    def copy_details(self) -> None:
        """Put the failure's details on the clipboard."""
        run = self._get("view")
        if run["state"] not in FINAL:
            raise Refused(Problem("no-run"))
        self._copy("\n".join(t for t in (run["error"], run["errorDetail"]) if t))
        self._done("copyDetails", "")
