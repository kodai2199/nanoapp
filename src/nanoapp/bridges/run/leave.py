"""The way out of a project (or the app) while a run goes or runs wait: the question, the stop and
the "Leave anyway"."""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

from nanoapp_core.errors import Refused
from nanoapp_core.problems import Problem
from nanoapp_core.runcontrol import LeftBehind
from PySide6.QtCore import QObject, QTimer

from nanoapp.bridges.base import said

from nanoapp.bridges.run.parts import Face, drop_callbacks
from nanoapp.bridges.shell import Reopen

log = logging.getLogger("nanoapp.run")

LEAVE_FORCE_AFTER = 10.0  # seconds in "stopping" before "Leave anyway" is offered
ABANDON_REASON = "The project was left while the run was still going: it was abandoned."


def _worded(facts: dict[str, Any], change: Callable[[], None]) -> dict[str, Any]:
    """`facts`, with `refresh` when the sheet asks about a refresh and not a way out."""
    facts = {name: value for name, value in facts.items() if name != "refresh"}
    return {**facts, "refresh": True} if isinstance(change, Reopen) else facts


class RunLeave:
    """Owns the way out asked (`_kept`: what to do once nothing is busy, and whether it quits),
    the abandon under way and when the stop began, and the timer that offers "Leave anyway". It
    publishes `leaving`, `leaveFacts`, `leaveCanForce` and `leaveReason` through `publish`, reads
    the bridge's own values through `get(name)`, and knows the control, the queue and the instruments
    only as the hub and `instruments()` give them."""

    def __init__(
        self,
        parent: QObject,
        *,
        hub: Any,
        instruments: Callable[[], Any],
        face: Face,
        launch: Callable[..., None],
        refused: Callable[[str, dict[str, Any]], None],
        notes: Any,
        apply: Callable[[Any], None],
        on_changed: Callable[[], None],
    ) -> None:
        self._hub = hub
        self._instruments = instruments
        self._publish = face.publish
        self._get = face.get
        self._launch = launch
        self._refused = refused
        self._notes = notes  # the runs' `NotesKeeper`
        self._clock = face.clock
        self._apply = apply
        self._on_changed = on_changed
        self._is_shut = face.is_shut
        self._kept: tuple[Callable[[], None], bool] | None = None  # the way out asked
        self._lost: dict[Path, str] = {}  # the notes the question names
        self._leave_since = 0.0
        self._abandoning = False
        self.timer = QTimer(parent)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self.tick)

    def reset(self) -> None:
        """Another project (or none), or another user: no way out is asked."""
        self._kept = None
        self._abandoning = False
        self.timer.stop()
        self._publish(leaving="", leaveFacts={}, leaveCanForce=False, leaveReason={})

    def stop(self) -> None:
        self.timer.stop()

    def release(self) -> None:
        self._kept = None
        self.timer.stop()
        try:
            self.timer.timeout.disconnect(self.tick)
        except RuntimeError, TypeError:  # already cut
            pass
        drop_callbacks(self)

    def is_leaving(self) -> bool:
        """True while a way out is asked or made, the instruments' own included (it zeroes, closes or
        holds a change): no run starts, the queue refuses a feed."""
        if self._get("leaving"):
            return True
        return self._instruments_way_out()

    def _instruments_way_out(self) -> bool:
        way_out = getattr(self._instruments(), "way_out", None)
        try:
            return bool(way_out is not None and way_out())
        except (
            Exception
        ):  # defensive: a set of instruments that cannot answer is not in the way
            log.exception("The instruments were not asked about a way out")
            return False

    def gate(self, change: Callable[[], None], hold: bool = False) -> bool:
        """The gate of every way out (the shell's, the window's close). Nothing going and nothing
        waiting: the instruments' own (`Instruments.request`: zero, close, then `change`). Else `change` is
        kept and `leaving` becomes "asking" (a second way out replaces it). True: `change` will be
        made later; False: nothing open, the caller makes it."""
        if self._is_shut():
            return False
        if (
            hold
            and not self._get("leaving")
            and self._notes.wait(
                lambda: self._ask(change, hold) or change(), self._get("view")["busy"]
            )
        ):
            return True  # asked once the notes being written are on the disk
        return self._ask(change, hold)

    def _ask(self, change: Callable[[], None], hold: bool) -> bool:
        if self._is_shut():
            return False
        if self._instruments() is None and not (
            hold and (self._hub.changing_names() or self._notes.unsaved(False))
        ):
            return False  # nothing open to leave; a quit still asks about a plugin job
        if self._get("leaving"):
            self._kept = (change, hold)
            if self._get("leaving") == "asking":  # the words follow what is asked now
                self._publish(leaveFacts=_worded(self._get("leaveFacts"), change))
            return True
        facts = self.facts(hold)
        if facts is None:
            if self._hub.queue is not None and not isinstance(change, Reopen):
                self._hub.queue.renew()  # what is still being added starts nothing
            return bool(self._instruments().request(change, hold))
        self._kept = (change, hold)
        self._publish(
            leaveFacts=_worded(facts, change),
            leaving="asking",
            leaveCanForce=False,
            leaveReason={},
        )
        return True

    def facts(self, quitting: bool = False) -> dict[str, Any] | None:
        """`{running, title, waiting, queueOn}` (and, only while there are some, `kept`: the instruments' kept channels, `notes`:
        the runs whose notes are not saved), or None when nothing goes, nothing waits, nothing is kept and the
        queue is off (on between two runs it still feeds: it is asked about). The queue is not
        counted while a way out goes through the instruments: it was answered for."""
        control = self._hub.control
        changing = self._hub.changing_names() if quitting else []
        self._lost = self._notes.unsaved(False) if quitting else {}
        if control is None and not changing and not self._lost:
            return None
        running, title, waiting = (
            bool(self._get("view")["busy"]),
            self._get("view")["title"],
            0,
        )
        queue_on = False
        try:
            if control is not None:
                view = control.view()
                running, title = running or bool(view.busy), title or view.title or ""
                queue = self._hub.queue
                if queue is not None and not self._instruments_way_out():
                    queue_view = queue.view()
                    waiting, queue_on = queue_view.waiting, bool(queue_view.on)
                    if queue_view.settling is not None:  # the run its step waits for
                        waiting += 1
        except (
            Exception
        ):  # defensive, the question is asked with what could be read: logged, go on
            log.exception("The run was not read for leaving")
        if running and quitting:
            self._lost = self._notes.unsaved(True)
        notes = [at.name for at in self._lost]
        kept = self._kept_channels()
        if not (running or waiting or queue_on or kept or changing or notes):
            return None
        facts: dict[str, Any] = {
            "running": running,
            "title": title if running else "",
            "waiting": waiting,
            "queueOn": queue_on,
        }
        if kept:
            facts["kept"] = kept
        if notes:
            facts["notes"] = notes  # not on the disk: quitting loses them
        if changing:
            facts["changing"] = changing[
                0
            ]  # a plugin a Git job is changing: quitting asks
        return facts

    def _kept_channels(self) -> list[dict[str, str]]:
        """The channels a run left on (the instruments' `kept_now`): leaving brings them to zero."""
        kept_now = getattr(self._instruments(), "kept_now", None)
        try:
            return list(kept_now()) if kept_now is not None else []
        except Exception:  # defensive, leaving goes on without them: logged
            log.exception("The kept channels were not read for leaving")
            return []

    def stay(self) -> None:
        """Drop the way out that was asked: the project stays as it is."""
        if self._get("leaving") != "asking":
            raise Refused(Problem("impossible-state"))
        self._kept = None
        self._publish(leaving="", leaveFacts={})
        self._hub.renew()  # after "Leave anyway" too: a control that works, all asked again

    def confirm(self) -> None:
        """Leave: the queue is held, a going run is asked to end (the window's thread never waits
        for it); the way out goes on through the instruments once nothing is busy. What waits is
        dropped only when the queue closes with them: a cancel at the zero sheet keeps it."""
        if self._get("leaving") != "asking":
            raise Refused(Problem("impossible-state"))
        kept = self._kept
        if kept and kept[1]:
            self._notes.agree(self._lost)  # as the question named them
        if kept and isinstance(kept[0], Reopen) and self._hub.queue_has_work():
            self._hand_over()  # an Undo put runs back: the instruments refuse, none is lost
            return
        core_queue = self._hub.queue  # (named so: not a call on the Queue bridge)
        if core_queue is not None:
            try:  # before the run's stop: its end feeds nothing, and nor does a cancel
                core_queue.stop()
            except (
                Exception
            ):  # defensive, the way out goes on with the next step: logged
                log.exception("The queue was not held")
        control = self._hub.control
        if control is not None:
            try:  # a stop, never `begin_close`: the project may stay (a cancel at the zero sheet)
                control.stop()
            except Exception:  # defensive, as above
                log.exception("The run was not asked to end")
            try:  # not `_on_changed`: the question's numbers stay what was asked about
                self._apply(control.view())
            except Exception:  # defensive, the way out goes on without the view: logged
                log.exception("The run view was not read")
        if control is None or not (self._get("view")["busy"] or self._queue_starting()):
            self._hand_over()
            return
        self._leave_since = self._clock()
        self._publish(leaving="stopping")
        self.timer.start()

    def _queue_starting(self) -> bool:
        """The queue is checking or starting an entry (popped, `busy` not yet true): the
        instruments are not asked to zero before that has returned (it is dropped, or stopped)."""
        queue = self._hub.queue
        try:
            return bool(queue is not None and getattr(queue, "starting", False))
        except (
            Exception
        ):  # defensive, a queue that cannot answer is not starting: logged
            log.exception("The queue was not read for leaving")
            return False

    def check(self) -> None:
        if (
            self._get("leaving") == "stopping"
            and not self._abandoning  # its answer goes on: the control is closed for good
            and not self._get("view")["busy"]
            and not self._queue_starting()
        ):
            self._hand_over()

    def tick(self) -> None:
        """Once a second while stopping: after `LEAVE_FORCE_AFTER` s "Leave anyway" is offered."""
        if (
            self._get("leaving") == "stopping"
            and self._clock() - self._leave_since >= LEAVE_FORCE_AFTER
        ):
            self._publish(leaveCanForce=True)
            self.timer.stop()

    def _leave_ended(self) -> tuple[Callable[[], None], bool] | None:
        kept, self._kept = self._kept, None
        self.timer.stop()
        self._publish(leaving="", leaveFacts={}, leaveCanForce=False, leaveReason={})
        return kept

    def _hand_over(self) -> None:
        """Nothing is busy any more: what the run that ended left to write of its notes, then the
        way out goes on."""
        if self._kept and self._kept[1] and self._notes.wait(self._hand_on, False):
            self._publish(leaving="stopping")
            return
        self._hand_on()

    def _hand_on(self) -> None:
        """The way out goes through the instruments (M5's zero and close), unless notes that
        nobody was asked about would be lost."""
        if self._is_shut() or self._kept is None:
            return
        if self._kept[1] and self._notes.unsaved(False):
            self.timer.stop()
            facts = self.facts(True) or {}
            self._publish(
                leaving="asking",
                leaveFacts=facts,
                leaveCanForce=False,
                leaveReason={},
            )
            return
        change, hold = self._leave_ended()
        try:
            if self._instruments() is None or not self._instruments().request(
                change, hold
            ):
                change()
        except Exception:  # defensive, no caller to tell (a timer, a callback): logged
            log.exception("The way out failed")

    def anyway(self) -> None:
        """A run that will not end: stop waiting. First time the control `abandon`s it (off the
        window's thread); if that cannot, `leaving` is "stuck" and a second time closes the project
        regardless through the instruments' own "Leave anyway", saying what was left behind."""
        state = self._get("leaving")
        if state not in ("stopping", "stuck"):
            raise Refused(Problem("impossible-state"))
        if not self._get("leaveCanForce"):
            raise Refused(Problem("too-early"))
        if state == "stuck":
            self._force_abandon()
            return
        if self._abandoning:
            return
        control = self._hub.control
        if control is None:
            self._hand_over()
            return
        self._abandoning = True
        self._launch(
            "abandon",
            lambda: control.abandon(ABANDON_REASON),
            lambda outcome: self._abandoned(control, outcome, None),
            lambda error: self._abandoned(control, None, error),
        )

    def _force_abandon(self) -> None:
        """The second "Leave anyway", after an `abandon` that could not finish: the control is
        told to reclaim regardless (off the window's thread, bounded by the core), then the way
        out goes on through the instruments' own "Leave anyway" (the hub knows the control is gone:
        its close waits for nothing)."""
        if self._abandoning:
            return
        control, title = self._hub.control, self._get("view")["title"]
        if control is None:
            self._go_through(title, LeftBehind())
            return
        self._abandoning = True

        def work() -> tuple[bool, LeftBehind]:
            done = control.abandon(ABANDON_REASON, force=True)
            return done, control.left_behind()

        self._launch(
            "forced",
            work,
            lambda outcome: self._forced(control, title, outcome, None),
            lambda error: self._forced(control, title, None, error),
        )

    def _forced(
        self,
        control: Any,
        title: str,
        outcome: tuple[bool, LeftBehind] | None,
        error: BaseException | None,
    ) -> None:
        self._abandoning = False
        if self._get("leaving") != "stuck":
            return
        if error is not None or not outcome or not outcome[0]:
            log.error("The run was not abandoned by force: %s", error)
            self._publish(leaving="stuck", leaveReason=said(Problem("abandon-failed")))
            return
        self._hub.abandoned(control)
        self._on_changed()  # no run goes any more
        self._go_through(title, outcome[1])

    def _go_through(self, title: str, left: LeftBehind) -> None:
        """Close the project through the instruments regardless (once notes nobody was asked about
        are), and say what was left behind."""
        ask = bool(self._kept and self._kept[1] and self._notes.unsaved(False))
        kept = None if ask else self._leave_ended()
        if ask:
            self._hand_on()
        if kept is not None:
            change, hold = kept
            if self._instruments().request(change, hold):
                self._instruments().leaveAnyway()
            else:
                change()
        self._refused(
            "leaveAnyway",
            said(
                Problem(
                    "abandoned",
                    {
                        "title": title,
                        "workers": list(left.workers),
                        "instruments": list(left.instruments),
                        "notSafe": list(left.not_safe),
                    },
                )
            ),
        )

    def _abandoned(
        self, control: Any, outcome: Any, error: BaseException | None
    ) -> None:
        self._abandoning = False
        gone = error is None and outcome is True
        if gone:
            self._hub.abandoned(control)
        if self._get("leaving") != "stopping":
            return
        if gone or not self._get("view")["busy"]:  # or it ended by itself meanwhile
            self._on_changed()
            self._hand_over()
            return
        if error is not None:
            log.error("The run was not abandoned: %s", error, exc_info=error)
        self._publish(leaving="stuck", leaveReason=said(Problem("abandon-failed")))

    def refresh(self) -> None:
        """While the question is open, its numbers follow the run and the queue; when nothing
        goes and nothing waits any more there is nothing to lose and the way out goes on."""
        if self._is_shut():
            return
        if self._get("leaving") == "stopping":  # a start the queue had in hand returned
            self.check()
            return
        if self._get("leaving") != "asking":
            return
        facts = self.facts(bool(self._kept and self._kept[1]))
        if facts is None:
            self._hand_over()
        else:
            self._publish(leaveFacts=_worded(facts, self._kept[0]))
