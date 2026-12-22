"""The Run bridge's form: the forms kept per experiment, the one on show, what the person types in
it and how it becomes a request."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from nanoapp_core.datafolder import last_parameters
from nanoapp_core.errors import Refused
from nanoapp_core.experiments import Offer
from nanoapp_core.plugins import ExperimentSpec
from nanoapp_core.problems import Problem
from nanoapp_core.runcontrol import Request
from PySide6.QtCore import QObject

from nanoapp.bridges.base import said
from nanoapp.bridges.context import AppContext
from nanoapp.bridges.experiments import Experiments
from nanoapp.bridges.run.fields import (
    _decls,
    _defaults,
    _experiment_map,
    _Form,
    _kind,
    _picks_asked,
    _typed,
    notes_of,
)
from nanoapp.bridges.run.filereads import RunFiles
from nanoapp.bridges.run.files import _file_entry, _is_file, _not_read
from nanoapp.bridges.run.picks import RunPicks
from nanoapp.bridges.shell import Shell
from nanoapp.bridges.run.parts import Face, drop_callbacks


def _read_start(
    data_folder: Any, folder: Path | None, name: str
) -> tuple[Mapping | None, str]:
    """What a new form starts from: the last parameters of the experiment in the project, and the
    sample of the project's newest run."""
    if folder is None:
        return None, ""
    values = last_parameters(folder, name)
    runs = data_folder.runs(folder, below=False)
    sample = ""
    if runs:
        sample = max(runs, key=lambda run: (run.started, run.folder.name)).sample
    return values, sample


class RunForm:
    """Owns the forms (one per experiment, kept while the project is open), which one is on show
    (`offer`, `form`), the `useParameters` wish that waits for the offers (`wanted`) and whether the
    form is as the last run left it (`since_run`). It holds the picks (`picks`) and the file
    fields (`files`) and shows the form through `publish`. It knows the bridge only through the
    callables it is given."""

    def __init__(
        self,
        parent: QObject,
        *,
        shell: Shell,
        context: AppContext,
        experiments: Experiments,
        face: Face,
        schedule: Callable[[], None],
        fail: Callable[[], None],
        sync_shown: Callable[[], None],
        used_roles: Callable[[], list[str]],
        instruments_roles: Callable[[], list[Mapping[str, Any]]],
        spec: Callable[[Offer | None], ExperimentSpec | None],
        not_locked: Callable[..., None],
        locked_for: Callable[[str], bool],
        record_notes: Callable[[str], None],
        problems: Callable[[], Mapping[str, Any]],
        own_blocker: Callable[[], Mapping[str, Any]],
        refused: Callable[[str, dict[str, Any]], None],
        launch: Callable[..., None],
        launching: Callable[[str], bool],
        drop_launches: Callable[..., None],
        drop_confirm: Callable[[], None],
    ) -> None:
        self._shell = shell
        self._context = context
        self._experiments = experiments
        self._set = face.publish
        self._schedule = schedule
        self._sync_shown = sync_shown
        self._used_roles = used_roles
        self._instruments_roles = instruments_roles
        self._spec = spec
        self._not_locked = not_locked
        self._locked_for = locked_for
        self._record_notes = record_notes
        self._refuse = refused
        self._launch = launch
        self._drop_launches = drop_launches
        self._drop_confirm = drop_confirm
        self.forms: dict[str, _Form] = {}
        self.offer: Offer | None = None
        self.wanted: tuple[str, Mapping, str, Mapping | None] | None = None
        self.since_run = (
            False  # the form is as the last run left it: notes go to its record
        )
        self._reads: set[str] = set()  # launches a project move drops
        self.picks = RunPicks(
            form=lambda: self.form,
            offer=lambda: self.offer,
            spec=spec,
            instruments_roles=instruments_roles,
            not_locked=not_locked,
            changed=self.picks_changed,
        )
        self.files = RunFiles(
            parent,
            form=lambda: self.form,
            offer=lambda: self.offer,
            forms=lambda: self.forms,
            publish=face.publish,
            schedule=schedule,
            fail=fail,
            hidden=self.picks.hidden,
            remap=self.experiment_map,
            problems=problems,
            own_blocker=own_blocker,
            not_locked=not_locked,
            locked_for=locked_for,
            touch=self.touch,
            refused=refused,
            read_in_background=self.read_in_background,
            launch=launch,
            launching=launching,
            drop_launches=drop_launches,
            is_shut=face.is_shut,
            language=face.language,
        )

    @property
    def form(self) -> _Form | None:
        offer = self.offer
        return self.forms.get(offer.ref) if offer is not None else None

    def drop_reads(self) -> None:
        """The project moved: the reads under way (and the look at the files) are dropped."""
        self._drop_launches("watch", *self._reads)
        self._reads.clear()

    def reset(self) -> None:
        """The project moved: what was typed is dropped."""
        self.forms.clear()
        self.offer = None
        self.wanted = None
        self.since_run = False

    def ran(self) -> None:
        """A run began, or ended: the form is as the last run left it."""
        self.since_run = True

    def release(self) -> None:
        self.offer = None
        self.forms.clear()
        self.wanted = None
        self.files.release()
        self.picks.release()
        drop_callbacks(self)

    def shaped(self, changes: dict[str, Any]) -> dict[str, Any]:
        """`changes` as the bridge shows them: a file field shows what was read, and the file's
        own problem stays the form's."""
        form = self.form
        if form is not None and "values" in changes:
            changes["values"] = {
                key: _file_entry(value, key in form.changed)
                if _is_file(value)
                else value
                for key, value in changes["values"].items()
            }
        if form is not None and form.file_problems and "problems" in changes:
            changes["problems"] = {**changes["problems"], **form.file_problems}
        return changes

    def open(self, offer: Offer) -> None:
        """Show the form of `offer`: the one kept for it, or a new one (declared defaults first,
        then the last parameters of the project, read in a launch)."""
        if self.offer is None or self.offer.ref != offer.ref:
            # the last experiment's name goes until this form's check answers
            self._set(folderName="")
        self.offer = offer
        self._sync_shown()
        form = self.forms.get(offer.ref)
        if form is None:
            form = _Form(_defaults(offer))
            self.forms[offer.ref] = form
            self._read_last(offer, form)
        self.show()

    def _read_last(self, offer: Offer, form: _Form) -> None:
        user = self._shell.current_user()
        project = self._shell.project
        folder = user.folder / project if user is not None and project else None
        data_folder = self._context.data_folder
        name = offer.name
        form.read = True
        ref = offer.ref
        self.read_in_background(
            f"last:{ref}",
            lambda: _read_start(data_folder, folder, name),
            lambda outcome: self._last_read(ref, outcome),
            _not_read,
        )

    def read_in_background(
        self,
        key: str,
        work: Callable[[], Any],
        done: Callable[[Any], None],
        failed: Callable[[BaseException], None],
    ) -> None:
        """A launch of a read that is for this project only: a project move drops it."""
        self._reads.add(key)
        self._launch(key, work, done, failed)

    def show(self) -> None:
        offer, form = self.offer, self.form
        self._drop_confirm()  # a dialog asked about another form
        if offer is None or form is None:
            self._set(
                experiment={},
                files={},
                fieldNotes={},
                values={},
                name="",
                sample="",
                notes="",
                picks={},
                hidden=[],
                pluginError=None,
                columns=[],
                plan={},
            )
            return
        self.picks.fit(form)
        self._set(
            experiment=self.experiment_map(offer),
            values=dict(form.values),
            files=self.files.entries(form),
            fieldNotes=notes_of(form, self._context.language),
            name=form.name,
            sample=form.sample,
            notes=form.notes,
            usedRoles=self._used_roles(),
            picks=self.picks.shown(form),
            hidden=self.picks.hidden(offer, form),
            pluginError=form.error,
            columns=form.columns,
        )
        self._schedule()

    def experiment_map(self, offer: Offer) -> dict[str, Any]:
        return _experiment_map(
            offer,
            self._context.language,
            self._spec(offer),
            self._instruments_roles(),
            self.form.answers if self.form is not None else {},
        )

    def picks_changed(self, form: _Form, role: str | None = None) -> None:
        form.picked = True
        if role is not None:
            form.dropped.pop(role, None)
        self.touch()
        offer = self.offer
        self._set(
            picks=self.picks.shown(form),
            hidden=self.picks.hidden(offer, form) if offer is not None else [],
        )
        self._schedule()

    def touch(self) -> None:
        form = self.form
        if form is not None:
            form.touched = True
        self.since_run = False

    def set_value(self, name: str, value: Any) -> None:
        """Set a field of the form to what was typed (text, or a bool for a switch)."""
        form, offer = self.form, self.offer
        if form is None or offer is None:
            raise Refused(Problem("no-experiment"))
        spec = next((s for s in offer.parameters if s.name == name), None)
        if spec is None:
            raise Refused(Problem("not-found", {"name": name}))
        self._not_locked()
        if _kind(spec) == "file":
            # a file is chosen with `chooseFile`; here it is only cleared
            if value not in (None, ""):
                raise Refused(Problem("impossible-state", {"name": name}))
            self.files.drop(form, name)
            self.touch()
            self.files.moved(form)
            return
        form.values[name] = _typed(spec, value)
        self.touch()
        self._set(values=dict(form.values), hidden=self.picks.hidden(offer, form))
        self._schedule()

    def set_name(self, text: str) -> None:
        form = self.form
        if form is None:
            return
        self._not_locked()
        form.name = text
        self.touch()
        self._set(name=text)
        self._schedule()

    def set_sample(self, text: str) -> None:
        form = self.form
        if form is None:
            return
        self._not_locked()
        form.sample = text
        self.touch()
        self._set(sample=text)
        self._schedule()

    def set_notes(self, text: str) -> None:
        """Set the notes: of the form, and, while a run goes or when the form is as the last run left
        it, of that run's record (through the control)."""
        form = self.form
        if form is None:
            return
        form.notes = text
        self._set(notes=text)
        self._record_notes(text)

    def defaults(self) -> None:
        """Put the declared defaults in every field."""
        form, offer = self.form, self.offer
        if form is None or offer is None:
            return
        self._not_locked()
        form.values = _defaults(offer)
        form.forget_files()
        self.files.stale(
            offer.ref, *(s.name for s in offer.parameters if _kind(s) == "file")
        )
        self.touch()
        self._set(
            values=dict(form.values),
            hidden=self.picks.hidden(offer, form),
            files={},
            fieldNotes={},
            problems={},
        )
        self._schedule()

    def use_parameters(
        self, ref: str, values: Mapping, sample: str, roles: Mapping | None = None
    ) -> None:
        """`useParameters`, and the picks of that run too: role -> [{channel, settings, atEnd}]
        (the form's `picks` shape). A channel the instruments no longer has is dropped and the form
        says `not-on-instruments`. None or empty leaves the picks as they are."""
        offer = self._experiments.offer(ref)
        if offer is None:
            if self._experiments.loading or not self._experiments.offers:
                self.wanted = (
                    ref,
                    dict(values),
                    sample,
                    dict(roles) if roles else None,
                )  # the offers are not read yet
            else:
                self._refuse(
                    "useParameters",
                    said(Problem("unknown-experiment", {"experiment": ref})),
                )
            return
        self.wanted = None
        self.use(offer, values, sample, roles)

    def use(
        self,
        offer: Offer,
        values: Mapping,
        sample: str,
        roles: Mapping | None = None,
    ) -> None:
        self._not_locked(offer.ref)
        form = self.forms.get(offer.ref) or _Form(_defaults(offer))
        form.read = True
        form.touched = True
        known = {s.name: s for s in offer.parameters}
        for name, value in values.items():
            # a past run's file comes without its bytes: keep the file the form has
            if name in known and value is not None and known[name].type != "file":
                form.values[name] = _typed(known[name], value)
        form.sample = sample
        self.forms[offer.ref] = form
        self.offer = offer
        if roles:  # the old run's picks, put back as a request's are
            asked = _picks_asked(roles)
            for decl in _decls(offer, self._spec(offer)):
                if (
                    decl.shape == "optional"
                ):  # the old run left it out: so does this one
                    asked.setdefault(decl.name, ())
            self.picks.put_back(offer, form, asked)
        self.since_run = False
        self.show()
        self._shell.setSection("experiments")

    def offers_changed(self) -> None:
        offer = self.offer
        if offer is not None:
            fresh = self._experiments.offer(offer.ref)
            if fresh is not None:  # its manifest may have moved with the offer not
                self.offer = fresh
                self.refresh_roles()
        self.resolve_wanted()
        self._schedule()

    def resolve_wanted(self) -> None:
        """The first finished load of the offers settles a `useParameters` that waited for it: the
        experiment is there and the parameters go in, or it is not and the wish is dropped."""
        wanted = self.wanted
        if wanted is None or self._experiments.loading:
            return
        self.wanted = None
        if self._experiments.offer(wanted[0]) is None:
            self._refuse(
                "useParameters",
                said(Problem("unknown-experiment", {"experiment": wanted[0]})),
            )
            return
        self.use_parameters(*wanted)

    def request(self, confirmation: Sequence[str] = ()) -> Request | None:
        """The form as a request: what `when` hides is left out; `confirmation` is the lines the
        person confirmed (the start gives them)."""
        form, offer = self.form, self.offer
        if form is None or offer is None:
            return None
        hidden = set(self.picks.hidden(offer, form))
        values = {k: v for k, v in form.values.items() if k not in hidden}
        return Request(
            offer.ref,
            values,
            form.name,
            form.sample,
            form.notes,
            roles=self.picks.roles_of(form),
            confirmation=tuple(confirmation),
        )

    def refresh_roles(self) -> None:
        """The offer or the instruments changed: the roles' channels and the picks again."""
        offer, form = self.offer, self.form
        if offer is None or form is None:
            return
        self.picks.fit(form)
        self._set(
            experiment=self.experiment_map(offer),
            picks=self.picks.shown(form),
            hidden=self.picks.hidden(offer, form),
        )

    def fill(self, request: Request) -> Problem | None:
        """Give the form a request taken back from the queue and show its experiment.
        Answers None when done, else the problem that refused (`locked`, `unknown-experiment`)."""
        if self._locked_for(request.experiment):
            return Problem(
                "locked"
            )  # a run of this project goes: its form is not ours to change
        offer = self._experiments.offer(request.experiment)
        if offer is None:
            return Problem("unknown-experiment", {"experiment": request.experiment})
        form = self.forms.get(offer.ref) or _Form(_defaults(offer))
        known = {s.name: s for s in offer.parameters}
        form.values = {
            **form.values,
            **{
                name: _typed(known[name], value) if name in known else value
                for name, value in request.values.items()
            },
        }
        for name, value in request.values.items():
            if name in known and known[name].type == "file":
                self.files.stale(offer.ref, name)  # a read in flight is not this value
            # taken back: read before (so not watched), its values the request's
            if _is_file(value):
                form.keys[name] = (str(value.get("sha256")), "")
                form.disk.pop(name, None)
                form.changed.discard(name)
                form.file_problems.pop(name, None)
        form.name, form.sample, form.notes = request.name, request.sample, request.notes
        form.touched = form.read = True
        self.forms[offer.ref] = form
        self.offer = offer
        self.picks.put_back(offer, form, request.roles)
        self.since_run = False
        self.show()
        self._shell.setSection("experiments")
        return None

    def _last_read(self, ref: str, outcome: Any) -> None:
        form = self.forms.get(ref)
        if form is None or form.touched:
            return
        values, sample = outcome
        offer = self._experiments.offer(ref) or self.offer
        known = {s.name: s for s in (offer.parameters if offer else ())}
        if values:
            for name, value in (values.get("parameters") or {}).items():
                # a past run's file comes without its bytes: keep the form's file
                if name in known and value is not None and known[name].type != "file":
                    form.values[name] = _typed(known[name], value)
        if sample and not form.sample:
            form.sample = sample
        if self.form is form:
            self._set(values=dict(form.values), sample=form.sample)
            self._schedule()
