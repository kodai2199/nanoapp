"""The Notes box of the experiment's page: whose it is, and what it says."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from nanoapp_core.runcontrol import Request

from nanoapp.bridges.run.form import RunForm
from nanoapp.bridges.run.parts import Face, drop_callbacks


@dataclass
class _Start:
    """A run with no folder yet: what the box names it, its experiment, the run on show before
    it, the notes it was started with from the page (None: by the queue, whose view says them),
    and what was typed for it."""

    name: str
    ref: str
    before: str
    carried: str | None
    typed: str | None = None


class RunNotes:
    """Owns the notes of the run on show, what is typed for one that is starting, and what the two
    Notes boxes say. The page's (`notesRun`, `notes`) is the run's while it goes and until its
    form is edited (`_Form.of_run`); the next run's (`nextNotes`) never is. `notesRun` is the run's
    folder, `starting:<n>` until it has one, "" for the form. What was typed under a name goes
    there whenever the box is left: to `keep(folder, text)` for a run, also one that got its folder
    since; a start that never began gives it to the form of its experiment."""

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
        self._carried: str | None = None
        self._ended: dict[str, tuple[str, str]] = {}  # a start's experiment and folder

    def release(self) -> None:
        drop_callbacks(self)

    def began(self, request: Request) -> None:
        """The page starts a run with `request`: the notes are the form's too, until edited."""
        form = self._edit.run_form(request.experiment)
        if form is not None:
            form.notes, form.follows = request.notes, True
        self._carried = request.notes

    def typed(self, whose: str, text: str, over: str | None = None) -> None:
        """A box was left with `text`; `whose` it was while that was typed: `notesRun`,
        `form:<experiment>` or `next:<experiment>`. `over` is what the box said before."""
        owner, _, ref = whose.partition(":")
        start = self._start
        if start is not None and whose == start.name:
            start.typed = text
            self._publish()
        elif owner == "next":
            self._edit.set_next_notes(text, ref)
        elif owner in ("", "form"):
            self._edit.set_notes(text, ref)
        else:
            ref, folder = self._ended.get(whose, ("", whose))
            if folder:
                self._keep(folder, text, over)
            else:
                self._edit.set_notes(text, ref)

    def follow(self) -> None:
        """The view changed: a run is starting, or has its folder."""
        view, start = self._get("view"), self._start
        run, folder = view["run"], view["folder"]
        ref = view.get("experiment") or self._get("runRef")
        if view["busy"] and not folder:
            if start is None:
                name = f"starting:{len(self._ended) + 1}"
                self._start = _Start(name, ref, self._of, self._carried)
                self._carried = None
                self._began(ref)
            self._publish()
            return
        if start is not None and self._starting() and run == start.before:
            return  # the last run's view, still told
        self._start = None
        new = bool(folder) and run != self._of
        if new:
            self._of, self._said = run, view["notes"]
        if start is not None:
            if not new:  # it never began: the form is its own
                form = self._edit.run_form(start.ref)
                if form is not None:
                    form.of_run = False
            self._ended[start.name] = (start.ref, folder if new else "")
            if start.typed is not None:
                self.typed(start.name, start.typed)
        elif new:
            self._began(ref)
        self._publish()

    def _began(self, ref: str) -> None:
        if self._start is not None and self._start.carried is not None:
            self._edit.run_began(ref)
            return
        form = self._edit.run_form(ref)
        if form is not None:
            form.follows = False
        self._edit.run_began(ref, self._get("view").get("wrote") or ["", "", ""])

    def noted(self, folder: str, text: str) -> None:
        """The run in `folder` has new notes, typed here or in Runs."""
        if folder != self._get("view")["folder"]:
            return
        self._said = text
        form = self._edit.run_form(self._get("runRef"))
        if form is not None and form.of_run and form.follows:
            form.notes = text
        self._publish()

    def box(self) -> dict[str, str]:
        whose, notes = self._page()
        form = self._edit.form
        after = form.notes if self._edit.held and form is not None else notes
        return {"notesRun": whose, "notes": notes, "nextNotes": after}

    def _page(self) -> tuple[str, str]:
        """Whose the page's box is, and what it says."""
        form, view, start = self._edit.page_form, self._get("view"), self._start
        own = form.notes if form is not None else ""
        of_run = self._get("locked") or (form is not None and form.of_run)
        if not (of_run and self._get("runShown")):
            return "", own
        if start is not None:
            carried = view["notes"] if start.carried is None else start.carried
            return start.name, carried if start.typed is None else start.typed
        if not view["folder"] or self._said is None:
            return view["folder"] or "", own
        return view["folder"], self._said
