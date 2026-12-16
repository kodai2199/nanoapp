"""The form's file parameters: choosing a file, reading it, showing what was read and watching the
disk for a change."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from typing import Any

from nanoapp_core.errors import Refused
from nanoapp_core.experiments import Offer
from nanoapp_core.plugins import ParamSpec
from nanoapp_core.problems import Problem
from PySide6.QtCore import QObject, QTimer

from nanoapp.bridges.base import problem_of, said
from nanoapp.bridges.run.parts import cut, drop_callbacks
from nanoapp.bridges.run.fields import _Form, _kind
from nanoapp.bridges.run.files import (
    FILE_CODES,
    WATCH_EVERY,
    _changed_on_disk,
    _file_entry,
    _file_key,
    _is_file,
    _local_path,
    _not_read,
    _read_file,
)

log = logging.getLogger("nanoapp.run")


class RunFiles:
    """The file fields of the form on show: a file is read in a launch (`chooseFile`,
    `readFileAgain`), what was read is kept in the form (`values`, `disk`, `changed`,
    `file_problems`) and shown as `files`; a timer looks at the disk. It owns the timer and
    knows the forms, the instruments' state and the bridge only through the callables it is given."""

    def __init__(
        self,
        parent: QObject,
        *,
        form: Callable[[], _Form | None],
        offer: Callable[[], Offer | None],
        forms: Callable[[], dict[str, _Form]],
        publish: Callable[..., None],
        schedule: Callable[[], None],
        fail: Callable[[], None],
        hidden: Callable[[Offer, _Form], list[str]],
        problems: Callable[[], Mapping[str, Any]],
        not_locked: Callable[..., None],
        locked_for: Callable[[str], bool],
        touch: Callable[[], None],
        refused: Callable[[str, dict[str, Any]], None],
        read_in_background: Callable[..., None],
        launch: Callable[..., None],
        launching: Callable[[str], bool],
        drop_launches: Callable[..., None],
        is_shut: Callable[[], bool],
    ) -> None:
        self._form = form
        self._offer = offer
        self._forms = forms
        self._set = publish
        self._schedule = schedule
        self._fail = fail
        self._hidden = hidden
        self._problems = problems
        self._not_locked = not_locked
        self._locked_for = locked_for
        self._touch = touch
        self._refuse = refused
        self._read_in_background = read_in_background
        self._launch = launch
        self._launching = launching
        self._drop_launches = drop_launches
        self._is_shut = is_shut
        self.watch_timer = QTimer(parent)
        self.watch_timer.setInterval(WATCH_EVERY)
        self.watch_timer.timeout.connect(self.watch)
        self.watch_timer.start()

    def stop(self) -> None:
        self.watch_timer.stop()

    def release(self) -> None:
        self.stop()
        cut(self.watch_timer.timeout, self.watch)
        drop_callbacks(self)

    def entries(self, form: _Form) -> dict[str, dict[str, Any]]:
        return {
            name: _file_entry(value, name in form.changed)
            for name, value in form.values.items()
            if _is_file(value)
        }

    def moved(self, form: _Form) -> None:
        """A file field changed: values, files and problems shown again, and checked."""
        if self._form() is not form or self._offer() is None:
            return
        self._set(
            values=dict(form.values),
            files=self.entries(form),
            hidden=self._hidden(self._offer(), form),
        )
        self._schedule()

    def stale(self, ref: str, *names: str) -> None:
        """Make the reads of the file fields `names` of experiment `ref` that are in flight
        stale: what they bring is not taken in."""
        if names:
            self._drop_launches(*(_file_key(ref, name) for name in names))

    def _ref_of(self, form: _Form) -> str | None:
        return next(
            (ref for ref, found in self._forms().items() if found is form), None
        )

    def drop(self, form: _Form, name: str) -> None:
        ref = self._ref_of(form)
        if ref is not None:
            self.stale(ref, name)
        form.values[name] = None
        form.disk.pop(name, None)
        form.changed.discard(name)
        form.file_problems.pop(name, None)
        self._clear_problem(form, name)

    def _clear_problem(self, form: _Form, name: str) -> None:
        """The shown problem of file field `name`, when it is a file's own, goes."""
        shown = self._problems()
        if self._form() is form and shown.get(name, {}).get("code") in FILE_CODES:
            self._set(problems={k: v for k, v in shown.items() if k != name})

    def _found(self, name: str) -> tuple[_Form, Offer, Mapping]:
        form, offer = self._form(), self._offer()
        if form is None or offer is None:
            raise Refused(Problem("no-experiment"))
        spec = next((s for s in offer.parameters if s.name == name), None)
        if spec is None:
            raise Refused(Problem("not-found", {"name": name}))
        if _kind(spec) != "file":
            raise Refused(Problem("impossible-state", {"name": name}))
        self._not_locked()
        return form, offer, spec

    def _read(
        self, offer: Offer, spec: ParamSpec, path: str, again: bool = False
    ) -> None:
        ref, name = offer.ref, spec.name
        self._read_in_background(
            _file_key(ref, name),
            lambda: _read_file(path, spec),
            lambda outcome: self._done(ref, name, again, outcome, None),
            lambda error: self._done(ref, name, again, None, error),
        )

    def choose(self, name: str, path: str) -> None:
        """Read the file at `path` (a local path or a `file:` URL, what the dialog gives) for the
        file field `name`; `files` and `values` show it, or `problems[name]` says why not
        (`bad-suffix` [suffixes], `too-big` [kB], `unreadable` [why], `not-local` [the text]).
        An empty path (a dialog cancelled) does nothing."""
        if not path:
            return
        form, offer, spec = self._found(name)
        local = _local_path(path)
        if not local:  # a URL that is no local file: the file loaded stays
            form.file_problems[name] = said(Problem("not-local", {"path": path}))
            self._refused(form)
            return
        self._read(offer, spec, local)

    def _refused(self, form: _Form) -> None:
        """A file problem was set: shown, Start waits, and the form is checked."""
        if self._form() is form:
            self._fail()
            self._set(problems=dict(self._problems()))
            self._schedule()

    def again(self, name: str) -> None:
        """Read the file of the field `name` again, from where it was picked (after it changed
        on disk: `files[name].changed`). Nothing else changes before."""
        form, offer, spec = self._found(name)
        value = form.values.get(name)
        if not _is_file(value) or not value.get("path"):
            raise Refused(Problem("impossible-state", {"name": name}))
        self._read(offer, spec, str(value["path"]), again=True)

    def _done(
        self,
        ref: str,
        name: str,
        again: bool,
        outcome: Any,
        error: BaseException | None,
    ) -> None:
        form = self._forms().get(ref)
        if form is None or self._locked_for(ref):
            return
        if error is None:
            form.values[name] = outcome["value"]
            form.disk[name] = outcome["disk"]
            form.changed.discard(name)
            form.file_problems.pop(name, None)
            self._clear_problem(form, name)
        elif isinstance(error, Refused) and error.problem is not None:
            if not again:  # a file read again that fails stays as it was
                self.drop(form, name)
            form.file_problems[name] = said(error.problem)
            if self._form() is form:
                self._fail()
        else:
            log.error("A file was not read: %s", error, exc_info=error)
            self._refuse("chooseFile", said(problem_of(error, (), "chooseFile")))
            return
        form.touched = True
        if self._form() is form:
            self._touch()
            self._set(problems=dict(self._problems()))  # file problems show now
            self.moved(form)

    def watch(self) -> None:
        """Look at the files of the form on show: whether the disk still holds what was read
        (time and size, one `stat` each; in a launch, a network drive may be slow). A changed one
        is told in `files[name].changed` and nothing else moves until `readFileAgain`. Run by
        a timer."""
        form, offer = self._form(), self._offer()
        if self._is_shut() or self._launching("watch") or form is None or offer is None:
            return
        entries = [
            (name, str(value.get("path") or ""), disk)
            for name, disk in form.disk.items()
            if name not in form.changed
            and _is_file(value := form.values.get(name))
            and value.get("path")
        ]
        if not entries:
            return
        ref = offer.ref
        self._launch(
            "watch",
            lambda: _changed_on_disk(entries),
            lambda outcome: self._watched(ref, outcome),
            _not_read,
        )

    def _watched(self, ref: str, changes: list) -> None:
        form = self._forms().get(ref)
        if form is None:
            return
        moved = False
        for name, disk in changes:
            if form.disk.get(name) == disk:  # not read again meanwhile
                form.changed.add(name)
                moved = True
        if moved and self._form() is form and self._offer() is not None:
            self._set(values=dict(form.values), files=self.entries(form))
