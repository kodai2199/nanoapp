"""The Notes box of the experiment's page: whose it is, and what it says."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from nanoapp.bridges.run.form import RunForm
from nanoapp.bridges.run.parts import Face, drop_callbacks


@dataclass
class _Start:
    """A run with no folder yet: what the box names it, its experiment, the run on show before
    it, and what was typed for it."""

    name: str
    ref: str
    before: str
    typed: str | None = None


class RunNotes:
    """Owns the notes of the run on show and what is typed for one that is starting. The box is a
    run's while the form is still that run's (`notesRun`: its folder, `starting:<n>` until it has
    one), else the form's (""). What was typed under a name goes to that run whenever the box is
    left: a start that got its folder gives it to `keep(folder, text)`, one that never began to
    the form of its experiment."""

    def __init__(
        self,
        *,
        face: Face,
        edit: RunForm,
        keep: Callable[[str, str], None],
        starting: Callable[[], bool],
    ) -> None:
        self._get = face.get
        self._publish = face.publish
        self._edit = edit
        self._keep = keep
        self._starting = starting
        self._of = ""  # the run whose notes are known, and them
        self._said: str | None = None
        self._start: _Start | None = None
        self._ended: dict[str, tuple[str, str]] = {}  # a start's experiment and folder

    def release(self) -> None:
        drop_callbacks(self)

    def typed(self, whose: str, text: str) -> None:
        """The box, left with `text`, was `whose` (`notesRun`) while it was typed."""
        start = self._start
        if start is not None and whose == start.name:
            start.typed = text
            self._publish()
            return
        ref, folder = self._ended.get(whose, ("", whose))
        if folder:
            self._keep(folder, text)
        else:
            self._edit.set_notes(text, ref)

    def follow(self) -> None:
        """The view changed: a run is starting, or has its folder."""
        view, start = self._get("view"), self._start
        run, folder = view["run"], view["folder"]
        if view["busy"] and not folder:
            if start is None:
                name = f"starting:{len(self._ended) + 1}"
                self._start = _Start(name, self._get("runRef"), self._of)
            self._publish()
            return
        if start is not None and self._starting() and run == start.before:
            return  # the last run's view, still told
        self._start = None
        new = bool(folder) and run != self._of
        if new:
            self._of, self._said = run, view["notes"]
            self._edit.follows, self._edit.begun = self._edit.begun, False
        if start is not None:
            self._ended[start.name] = (start.ref, folder if new else "")
            if start.typed is not None:
                self.typed(start.name, start.typed)
        self._publish()

    def noted(self, folder: str, text: str) -> None:
        """The run in `folder` has new notes, typed here or in Runs."""
        if folder != self._get("view")["folder"]:
            return
        self._said = text
        if self._get("locked") or self._edit.since_run:
            self._edit.noted(self._get("runRef"), text)
        self._publish()

    def box(self) -> dict[str, str]:
        form, view, start = self._edit.form, self._get("view"), self._start
        own = form.notes if form is not None else ""
        if self._get("locked"):
            of_run = not self._get("nextOpen")
        else:
            of_run = self._edit.since_run
        if not (of_run and self._get("runShown")):
            return {"notesRun": "", "notes": own}
        if start is not None:
            said = own if self._edit.begun else view["notes"]
            typed = start.typed
            return {
                "notesRun": start.name,
                "notes": said if typed is None else typed,
            }
        said = self._said if view["folder"] else None
        return {
            "notesRun": view["folder"] or "",
            "notes": own if said is None else said,
        }
