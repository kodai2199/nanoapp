"""The Run bridge's start: the checks before a run may begin, the Before-run sheet, the start itself
and what a refused one puts back."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import replace
from typing import Any

from nanoapp_core.errors import Refused, RunRefused, StoppedBeforeStart
from nanoapp_core.problems import Problem
from nanoapp_core.runcontrol import Request

from nanoapp.bridges.base import problem_of, said
from nanoapp.bridges.experiments import blocker_said
from nanoapp.bridges.run.parts import IDLE, Face, drop_callbacks

log = logging.getLogger("nanoapp.run")


class RunStart:
    """Owns the start in hand (`going`: a start is under way, from the asking to the answer), the
    experiment the run was of before it and what it replaced (the run shown, its state, result and
    log), to put back if the start is refused. It publishes through `publish`, and knows the
    form as `request()`, the Before-run sheet as `confirm`, the run shown only as the callables it
    is given: `shown_started()`, `own_run(ref)` and `began(request)`."""

    def __init__(
        self,
        *,
        hub: Any,
        confirm: Any,
        run_log: Any,
        check: Any,
        face: Face,
        request: Callable[[], Request | None],
        spec: Callable[[], Any],
        offer: Callable[[], Any],
        unlisted: Callable[[], Problem | None],
        view: Callable[[], Any],
        launch: Callable[..., None],
        refused: Callable[[str, dict[str, Any]], None],
        is_leaving: Callable[[], bool],
        queue_on: Callable[[], bool],
        added: Callable[[], None],
        sync_can_start: Callable[[], None],
        on_changed: Callable[[], None],
        own_run: Callable[[str], None],
        began: Callable[[Request | None], None],
        shown_started: Callable[[], float | None],
    ) -> None:
        self._hub = hub
        self._confirm = confirm
        self._log = run_log
        self._check = check
        self._publish = face.publish
        self._get = face.get
        self._request = request
        self._spec = spec
        self._offer = offer
        self._unlisted = unlisted
        self._view = view
        self._launch = launch
        self._refused = refused
        self._language = face.language
        self._is_leaving = is_leaving
        self._queue_on = queue_on
        self.added = added
        self._sync_can_start = sync_can_start
        self._on_changed = on_changed
        self._own_run = own_run
        self._began = began
        self._shown_started = shown_started
        self.going = False
        self._ran_before = ""  # the run's experiment before a start under way
        # what a start in hand replaced, to put back if it is refused: the run shown, its state,
        # result and log
        self._before: (
            tuple[float | None, str, dict[str, Any], tuple[list[dict[str, Any]], bool]]
            | None
        ) = None

    def reset(self) -> None:
        """Another project (or none), or another user: no start is in hand."""
        self.going = False
        self._before = None

    def release(self) -> None:
        self.reset()
        drop_callbacks(self)

    def preflight(self) -> tuple[Request, Any]:
        """The request and the control, when a run may start now; else the refusal."""
        request = self._request()
        control = self._hub.control
        if request is None:
            raise Refused(Problem("no-experiment"))
        if control is None:
            if self._get("unavailable"):
                raise Refused(
                    Problem("unavailable", {"detail": self._get("unavailable")})
                )
            raise Refused(Problem("closed"))
        if self._is_leaving():
            raise Refused(Problem("leaving"))
        if self._queue_on():
            raise Refused(Problem("queue-on"))
        if self.going:
            raise Refused(Problem("run-active"))
        unlisted = self._unlisted()
        if unlisted is not None:
            raise Refused(unlisted)
        if self._check.owed():  # a file's hook has not answered
            raise Refused(Problem("checks-running"))
        changing = self._hub.changing_for(request)
        if changing:
            raise Refused(Problem("plugin-changing", {"plugin": changing}))
        return request, control

    def start(self) -> None:
        """Start a run from the form. The control's check is the rule: a refusal says why. An
        experiment that declares `confirm` is asked first: `confirming` turns true, then
        `confirmation` holds the lines (`confirmReady` once they are in, even if there are none),
        and `confirmStart()` starts the run."""
        if self._get("confirming"):
            raise Refused(Problem("confirming"))
        request, control = self.preflight()
        if self.ask_add(request, adds=False):
            if self._hub.queue is not None:  # nothing else starts under the sheet
                self._hub.queue.renew()
            return
        self.begin(control, request)

    def ask_add(self, request: Request, adds: bool = True) -> bool:
        """The sheet a run shows before it starts (or is queued: `adds`), when the experiment
        declares `confirm`: True when asked (`confirmStart` goes on); False none show."""
        control, spec = self._hub.control, self._spec()
        if not (spec and spec.confirm and getattr(control, "confirm", None)):
            return False
        self._confirm.ask(control, request, adds=adds)
        return True

    def confirm_start(self) -> None:
        """Start the run with the lines on show (Ctrl+Enter, or the button). The form must be
        the confirmed one: `stale` otherwise, and the dialog goes."""
        if not self._get("confirming") or not self._confirm.ready:
            raise Refused(Problem("no-confirmation"))
        adds = self._get("confirmAdds")
        lines = self._confirm.accept()
        if adds:  # added to the queue, not started: the queue checks it as it does any
            self.added()
            return
        request, control = self.preflight()
        self.begin(control, replace(request, confirmation=lines))

    def cancel(self) -> None:
        """Close Before run: nothing starts."""
        self._confirm.drop()
        self._sync_can_start()

    def begin(self, control: Any, request: Request) -> None:
        self.going = True
        self._hub.starting = request  # not `busy` yet, its plugin already in hand
        self._ran_before = self._get("runRef")
        # the last run's end, result and log are not the new run's: gone from now, and back if
        # this start is refused (`_start_ended`)
        self._before = (
            self._shown_started(),
            self._get("view"),
            self._log.keep(),
        )
        self._log.clear()
        self._own_run(request.experiment)
        self._began(request)
        self._publish(view={**IDLE, "busy": True, "state": "starting"}, locked=True)

        queue = self._hub.queue
        # what is added from here on goes on after this run, until it is stopped or fails
        self._hub.starting_epoch = None if queue is None else queue.renew()

        def job() -> Any:
            try:
                return control.start(request)
            except BaseException:
                if queue is not None:  # a run added to go on after it waits
                    queue.stop()
                raise

        self._launch(
            "start",
            job,
            lambda outcome: self.ended(None),
            self.ended,
        )

    def ended(self, error: BaseException | None) -> None:
        self.going = False
        self._hub.starting = None
        before, self._before = self._before, None
        self._sync_can_start()
        self._on_changed()  # the view is what says busy
        if error is None:
            return
        self._began(None)
        if before is not None and self._shown_started() == before[0]:  # no run began
            self._log.restore(before[2])
            if not self._get("view")["busy"]:
                self._publish(view=before[1])
        # no run of ours began: the last one, or the one that goes (it refused us), stays the
        # page's it was
        view = self._view()
        going = view.experiment if view is not None and view.busy else ""
        self._own_run(going or self._ran_before)
        self._refused("start", self.refusal(error))
        self._check.schedule()

    def refusal(self, error: BaseException) -> dict[str, Any]:
        """A refused start as the page says it (`said`): the first blocker, else the first wrong
        field, else the refusal as it came (a sentence, or `internal`)."""
        if isinstance(error, StoppedBeforeStart):
            return said(Problem("run-not-begun"))
        if isinstance(error, RunRefused) and error.blockers:
            labels = self._offer().kind_labels if self._offer() else None
            return blocker_said(error.blockers[0], labels)
        if isinstance(error, RunRefused) and error.problems:
            field = next(iter(error.problems))
            return self._check.field_blocker(field, error.problems[field].code)
        return said(problem_of(error, (), "start"))
