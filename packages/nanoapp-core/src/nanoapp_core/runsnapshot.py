"""One run, as one frozen value: what every reader gets of the run that is going or the last one.

`snapshot(slot, now)` makes it from the model's slot: the run's own facts (`RunStatus`: its
state, whether it is safe, why it failed, its progress) and the facts the control keeps beside
them (`Shown`: the request, the exports, the loan). Nothing is copied from one to the other:
the run's state lives in the model only, and a reader asks the snapshot.

`state` is "idle" (no run yet, or a start that did not begin) or a `RunState` value, which are
the words the user reads: nothing between the core and the screen translates them.
"""

from __future__ import annotations

import copy
import dataclasses
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

from nanoapp_core.problems import reason_text
from nanoapp_core.runstate import RunState, Slot
from nanoapp_sdk.problem import Problem


@dataclass(frozen=True)
class RunSnapshot:
    """Everything a window shows of the run that is going, or of the last one.

    `done` and `total` are the progress as the experiment reported it (None when it never
    did); `remaining` comes from the rate of the reports. `elapsed` is in seconds on the
    injected clock and stops at the ending. `error` is why the run ended badly: a `Problem`
    or the experiment's own words. `awake` is None when the PC is held awake (or there is no
    run), else the sentence why it is not. `lent` names the instruments the run holds. `busy`
    is true from the moment `start` took the loan until the loan is back, the PC released and
    the runner closed (`state` can already say "done"); a new `start` is refused while it is
    true. `exporting` is true from the ending until the exports the user's settings ask for
    were written or failed (`exported` and `export_problems` are final once it is false).
    """

    state: str = "idle"
    run: str | None = None
    experiment: str = ""
    plugin: str = ""
    title: str = ""
    request: object | None = None  # the control's `Request`
    folder: Path | None = None
    points: int = 0
    done: int | None = None
    total: int | None = None
    started: float | None = None
    elapsed: float = 0.0
    remaining: float | None = None
    safe: bool | None = None
    not_safe: tuple[Problem | str, ...] = ()
    error: Problem | str | None = None
    error_detail: Mapping | None = None
    no_limits: tuple[str, ...] = ()
    lent: tuple[str, ...] = ()
    simulated: bool = False
    exported: tuple[Path, ...] = ()
    export_problems: tuple[str, ...] = ()
    awake: str | None = None
    busy: bool = False
    exporting: bool = False
    layout: Mapping | None = None  # {"columns", "plots"}, once the run's layout ran
    # (role, channel, value, unit) of what the run left on; roles "keep" brought to zero
    kept: tuple[tuple[str, str, float | None, str], ...] = ()
    keep_zeroed: tuple[str, ...] = ()

    def to_json(self) -> str:
        """The snapshot as JSON text, for a screen. The request is not in it (it holds the
        files a form carried): a reader that needs it takes the object."""
        return json.dumps(
            {
                "state": self.state,
                "run": self.run,
                "experiment": self.experiment,
                "plugin": self.plugin,
                "title": self.title,
                "folder": None if self.folder is None else str(self.folder),
                "points": self.points,
                "done": self.done,
                "total": self.total,
                "started": self.started,
                "elapsed": self.elapsed,
                "remaining": self.remaining,
                "safe": self.safe,
                "notSafe": [reason_text(one) for one in self.not_safe],
                "error": None if self.error is None else reason_text(self.error),
                "reason": self.error.to_json()
                if isinstance(self.error, Problem)
                else None,
                "errorDetail": self.error_detail,
                "noLimits": list(self.no_limits),
                "lent": list(self.lent),
                "simulated": self.simulated,
                "exported": [str(path) for path in self.exported],
                "exportProblems": list(self.export_problems),
                "awake": self.awake,
                "busy": self.busy,
                "exporting": self.exporting,
                "layout": self.layout,
                "kept": [list(row) for row in self.kept],
                "keepZeroed": list(self.keep_zeroed),
            },
            default=str,
        )


def snapshot(slot: Slot, now: float) -> RunSnapshot:
    """What the control shows now: idle when it shows nothing. `now` is the control's clock
    (the elapsed time stops at the ending).

    A run that does not exist yet (its start is in its checks) is "starting"; the run's own
    facts are read from the model's status of it, the ending's from its `RunResult`."""
    shown = slot.shown
    if shown is None:
        return RunSnapshot()
    run = slot.run if slot.run is not None and slot.run.id == shown.run else None
    request = shown.request
    if request.notes != shown.notes:  # type: ignore[attr-defined]
        request = dataclasses.replace(request, notes=shown.notes)  # type: ignore[type-var]
    ended = shown.t_end if shown.t_end is not None else now
    snap = RunSnapshot(
        state=RunState.STARTING.value,
        run=shown.run,
        experiment=request.experiment,  # type: ignore[attr-defined]
        plugin=shown.plugin,
        title=shown.title,
        request=request,
        started=shown.started,
        elapsed=max(0.0, ended - shown.t0),
        remaining=shown.remaining if shown.t_end is None else None,
        no_limits=shown.no_limits,
        lent=shown.lent,
        simulated=shown.simulated,
        exported=shown.exported,
        export_problems=shown.export_problems,
        awake=shown.awake,
        busy=shown.busy,
        exporting=shown.exporting,
        kept=shown.kept,
        keep_zeroed=shown.keep_zeroed,
    )
    if run is None:
        return _verdict(snap, shown.failed)
    result = run.result
    detail = None if result is None else result.error_detail
    if detail is None and run.claim is not None:
        detail = run.claim.detail
    points = run.view.points
    if result is not None and result.points is not None:
        points = result.points  # what the record kept, not what the events counted
    snap = dataclasses.replace(
        snap,
        # the record's last write can fail after the model said how the run ended
        state=(run if result is None else result).state.value,
        folder=shown.moved
        or run.view.folder
        or (None if result is None else result.folder),
        points=points,
        done=run.view.done,
        total=run.view.total,
        safe=run.safe,
        not_safe=run.not_safe,
        error=run.error if result is None else result.error,
        error_detail=detail,
        layout=copy.deepcopy(run.view.layout),
    )
    return _verdict(snap, shown.failed)


def _verdict(snap: RunSnapshot, failed: str | None) -> RunSnapshot:
    """The control's own word over the model's: it could not learn how the run ended."""
    if failed is None:
        return snap
    return dataclasses.replace(
        snap,
        state=RunState.FAILED.value,
        safe=False,
        not_safe=(failed,),
        error=failed,
    )
