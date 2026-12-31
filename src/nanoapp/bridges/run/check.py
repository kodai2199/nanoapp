"""The form's check: when the core is asked about the form, and what its answer does to the form."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from nanoapp_core.formcheck import FormResult
from nanoapp_core.problems import LANGUAGES, Problem
from nanoapp_core.runcontrol import Request
from PySide6.QtCore import QObject, QTimer

from nanoapp_core.plotmodel import say
from nanoapp.bridges.base import one_line, said
from nanoapp.bridges.experiments import blocker_said
from nanoapp.bridges.run.fields import _Form, notes_of
from nanoapp.bridges.run.parts import Face

log = logging.getLogger("nanoapp.run")

# blockers that pass with the instruments' moment, not with the form: another run going, the instruments moving
_PASSING = ("run-active", "instruments-busy")


class RunCheck:
    """Owns the check: when it is asked (a timer after a change, a slower one after the instruments
    moved), whether the form's last check said yes (`form_ok`; `canStart` adds the rest) and what
    the answer shows (`problems`, `blocker`, `ownBlocker`, `folderName`, `pluginError`, `columns`).
    It knows the form, the request and the instruments only through the callables it is given."""

    def __init__(
        self,
        parent: QObject,
        *,
        hub: Any,
        experiments: Any,
        instruments: Callable[[], Any],
        instruments_roles: Callable[[], list[Mapping[str, Any]]],
        form: Callable[[], _Form | None],
        offer: Callable[[], Any],
        unlisted: Callable[[], Problem | None],
        request: Callable[[], Request | None],
        unoffered: Callable[[], list[Problem]],
        off_instruments: Callable[[_Form], dict[str, list[str]]],
        in_rows: Callable[[_Form, str], str],
        refresh_roles: Callable[[], None],
        face: Face,
        launch: Callable[..., None],
        launching: Callable[[str], bool],
        unavailable: Callable[[], str],
        busy: Callable[[], bool],
        use_layout: Callable[[str, Mapping | None], None],
        files: Callable[[], Any],
    ) -> None:
        self._files = files
        self._hub = hub
        self._experiments = experiments
        self._instruments = instruments
        self._instruments_roles = instruments_roles
        self._form = form
        self._offer = offer
        self._unlisted = unlisted
        self._request = request
        self._unoffered = unoffered
        self._off_instruments = off_instruments
        self._in_rows = in_rows
        self._refresh_roles = refresh_roles
        self._set = face.publish
        self._launch = launch
        self._launching = launching
        self._language = face.language
        self._unavailable = unavailable
        self._busy = busy
        self._is_shut = face.is_shut
        self._use_layout = use_layout
        self.form_ok = False  # the form's last check said yes
        self._last_key: object = (
            None  # what the last instruments change left that matters
        )
        self._stale = False  # a run ended while the check was out: its answer is stale
        self._again = False  # the form changed while it was out
        # the last check's folder name, and the inputs it was made for: the name has the time
        # in it, so it is made anew only when these change, not by every check
        self._named: tuple[object, str] | None = None
        self.check_timer = QTimer(parent)
        self.check_timer.setSingleShot(True)
        self.check_timer.setInterval(0)
        self.check_timer.timeout.connect(self.recheck)
        self.slow_timer = QTimer(parent)
        self.slow_timer.setSingleShot(True)
        self.slow_timer.setInterval(300)
        self.slow_timer.timeout.connect(self.recheck)

    def stop(self) -> None:
        self.check_timer.stop()
        self.slow_timer.stop()

    def fail(self) -> None:
        """The form is not known good: Start waits for the next check."""
        self.form_ok = False

    def reset(self) -> None:
        """The project moved: no check is owed, no answer is good."""
        self._again = False
        self._named = None
        self.form_ok = False

    def run_ended(self) -> None:
        """A run (or start) is over: a check from before is stale, and Start waits for a fresh
        one rather than coming on the moment and being refused `run-active`."""
        self.form_ok = False
        self._named = None  # the next preview is of the form after that run
        if self._launching("check"):
            self._stale = True  # a check already out was asked before the end
        self.schedule()

    def schedule(self) -> None:
        if not self._is_shut() and not self.check_timer.isActive():
            self.check_timer.start()

    def _instruments_key(self) -> object:
        """What of the instruments the core's check reads: a reading is not in it, so a set of instruments that
        only measures leaves the key, and the form's check (and its folder name), alone."""
        instruments = self._instruments()
        return (
            list(self._instruments_roles()),
            getattr(instruments, "instruments", None),
            getattr(instruments, "zeroing", None),
            getattr(instruments, "notSafe", None),
            getattr(instruments, "ready", None),
            getattr(instruments, "noLimits", None),  # an acceptance lets the run start
        )

    def instruments_moved(self) -> None:
        key = self._instruments_key()
        if key == self._last_key:
            return
        self._last_key = key
        if not self._is_shut():
            self._refresh_roles()
        if (
            not self._is_shut()
            and self._offer() is not None
            and not self.slow_timer.isActive()
        ):
            self.slow_timer.start()

    def recheck(self) -> None:
        """Check the form, in a launch (the core reads plugins' files); changes made while one
        is out are checked in one more, so typing never waits for a file. The control's check rule."""
        request = self._request()
        control = self._hub.control
        if self._unavailable():
            self.form_ok = False
            blocker = self.unavailable_blocker()
            self._set(problems={}, blocker=blocker, ownBlocker=blocker)
            return
        if request is None or control is None:
            self.form_ok = False
            self._set(problems={}, blocker={}, ownBlocker={}, folderName="")
            return
        self._files().ask(control, request)  # a file's hook, when owed
        if self._launching("check"):
            self._again = True
            return
        self._hub.checking = request  # so a plugin is not changed meanwhile
        sent = self._form()
        self._launch(
            "check",
            lambda: _check_form(control, request),
            lambda outcome: self._checked(sent, outcome, None),
            lambda error: self._checked(sent, None, error),
        )

    def _checked(
        self, sent: _Form | None, outcome: Any, error: BaseException | None
    ) -> None:
        """A check came back: shown when the form is still the one asked about (a project
        that moved made a form of its own), and asked again when the form went on meanwhile."""
        self._hub.checking = None
        again, self._again = self._again, False
        stale, self._stale = self._stale, False
        if stale:
            again = True  # asked before the run ended: its answer is stale, ask again
        elif (
            sent is not None and self._form() is sent and self._hub.control is not None
        ):
            self.show(outcome, error)
        if again:
            self.recheck()
        self._hub.idle()  # a plugin folder change may have waited on the check

    def unavailable_blocker(self) -> dict[str, Any]:
        return said(Problem("unavailable", {"detail": self._unavailable()}))

    def _problem_map(
        self, found: Sequence[Mapping[str, Any]], form: _Form
    ) -> dict[str, dict[str, Any]]:
        """The check's problems by field, each as `said` gives it: the core's own with its code and
        facts (a role's flaws and a parameter's alike), the plugin's own words as `plugin-said`;
        the first on a field says it. Channels the request put back are named and the instruments have
        not any more (`not-on-instruments`)."""
        mine: dict[str, dict[str, Any]] = {}
        for item in found:
            code = item.get("code")
            if not code:
                problem = Problem("plugin-said", {"message": item.get("message")})
            else:
                problem = Problem(code, dict(item.get("facts") or {}))
            field = self._in_rows(form, str(item.get("field", "")))
            mine.setdefault(field, said(problem))
        # what the request picked, and is gone from the instruments
        for role, channels in self._off_instruments(form).items():
            mine[role] = said(
                Problem("not-on-instruments", {"channels": list(channels)})
            )
        for role, channels in form.dropped.items():
            mine.setdefault(
                role, said(Problem("not-on-instruments", {"channels": list(channels)}))
            )
        # a file refused: its own words, and Start waits
        mine.update(form.file_problems)
        return mine

    def field_blocker(self, name: str, code: str) -> dict[str, Any]:
        """The blocker for the first wrong field: the parameter is named by its label (a role by
        its name); a field with no channel chosen says it needs one."""
        label = self._label(name)
        return said(Problem("field", {"field": name, "problem": code, "label": label}))

    def _label(self, name: str) -> dict[str, str]:
        """A parameter's shown name in each language (its own name where it has no label)."""
        offer = self._offer()
        labels = {p.name: p.label for p in (offer.parameters if offer else ())}
        return {
            language: say(labels.get(name), language) or name for language in LANGUAGES
        }

    def owed(self) -> bool:
        form, offer = self._form(), self._offer()
        return bool(form and offer and self._files().owed(form, offer))

    def _dropped(self) -> bool:
        return self._files().dropped(self._form(), self._offer())

    def show(self, outcome: Any, error: BaseException | None) -> None:
        if error is not None:
            log.error("The form was not checked: %s", error)
            self.form_ok = False
            broken = said(Problem("internal", {"detail": one_line(error)}))
            self._set(problems={}, blocker=broken, ownBlocker=broken)
            return
        if self._unavailable():
            return
        result, blockers, folder_name = outcome
        unlisted = self._unlisted()
        if unlisted is not None:
            blockers = (unlisted, *blockers)
        form = self._form()
        if form is None:
            return
        if result.request is not None and result.request != self._request():
            return  # the form went on while the answer came: the check after it is the one to show
        mine = self._problem_map(result.problems, form)
        # a role offered nothing is not one to pick: its blocker says so, with the way out
        if missing := self._unoffered():
            for problem in missing:
                role = problem.facts["role"]
                if mine.get(role, {}).get("code") in ("not-picked", "too-few"):
                    del mine[role]
            if not any(b.code == "missing-role" for b in blockers):
                blockers = (*blockers, *missing)
        order = [s.name for s in (self._offer().parameters if self._offer() else ())]
        first = next((n for n in order if n in mine), next(iter(mine), None))
        labels = self._offer().kind_labels if self._offer() else None
        if first is not None and unlisted is None:
            blocker: dict[str, Any] = self.field_blocker(first, mine[first]["code"])
        elif blockers:
            blocker = blocker_said(blockers[0], labels)
        else:
            blocker = {}
        if not self._busy() and not any(b.code == "run-active" for b in blockers):
            # the core let the control go: the offers read while it held it say so no more
            self._experiments.control_free()
        # what is wrong with the form itself: a run going (or the instruments moving) passes with the run
        own = blocker
        # a run going moves the outputs itself: they are zero again when the form's turn comes
        passing = (
            (*_PASSING, "output-not-zero")
            if any(b.code == "run-active" for b in blockers)
            else _PASSING
        )
        if blocker.get("code") in _PASSING:
            own = next(
                (blocker_said(b, labels) for b in blockers if b.code not in passing),
                {},
            )
        # a file's hook is still to answer
        # (also under a run going, where the form's own blocker is the one the queue reads)
        if not own and self.owed() and not self._dropped():
            own = said(Problem("checks-running"))
            blocker = blocker or own
        error = result.error
        form.error = (
            None
            if error is None
            else {
                "type": str(error.get("type") or ""),
                "message": str(error.get("message") or ""),
                "file": str(error.get("file") or ""),
                "line": int(error.get("line") or 0),
            }
        )
        form.columns = self._columns_of(result.layout)
        if (
            result.notes is not None
        ):  # a check that did not run or failed leaves the last ones
            form.check_notes = dict(result.notes)
        self.form_ok = not blocker and form.error is None and not form.file_problems
        self._set(
            problems=mine,
            blocker=blocker,
            ownBlocker=own,
            folderName=self._preview(folder_name),
            pluginError=form.error,
            columns=form.columns,
            fieldNotes=notes_of(form, self._language()),
        )
        # the form's layout is kept for the next run; a run that is shown keeps its own plots
        # (`apply_layout` only rebuilds those of a shown run, so it is not called here)
        if self._offer() is not None:
            self._use_layout(self._offer().ref, result.layout)

    def _preview(self, made: str) -> str:
        """The folder name the form shows before a start: that of the first check of these
        inputs (experiment, run name, parameters), so the time in it stays as it was until one
        of them changes; `made` is the name this check's core made."""
        request = self._request()
        if request is None:
            return made
        folder = self._offer().folder if self._offer() else None
        key = (request.experiment, folder, request.name, dict(request.values))
        if self._named is None or self._named[0] != key:
            self._named = (key, made)
        return self._named[1]

    def _columns_of(self, layout: Mapping | None) -> list[dict[str, str]]:
        """The columns a run writes, from the layout: name, label in the language, unit."""
        language = self._language()
        found = []
        for column in (layout or {}).get("columns", ()):
            item = column if isinstance(column, Mapping) else {"name": column}
            name = str(item.get("name", ""))
            found.append(
                {
                    "name": name,
                    "label": say(item.get("label"), language) or name,
                    "unit": str(item.get("unit") or ""),
                }
            )
        return found


def _check_form(control: Any, request: Request) -> tuple[FormResult, tuple, str]:
    """The control's check (the blockers) and its form (the problems, the layout, the plugin's
    own answer), and the folder's name: files are read and the plugin asked here, off the
    window's thread."""
    _converted, _problems, blockers = control.check(request)
    return control.form(request), blockers, control.folder_name(request)
