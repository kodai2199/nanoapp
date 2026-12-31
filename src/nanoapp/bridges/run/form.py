"""The Run bridge's form: the forms kept per experiment, the one on show, what the person types in
it and how it becomes a request."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from nanoapp_core.datafolder import last_parameters
from nanoapp_core.errors import Refused
from nanoapp_core.experiments import Offer, keep_typed
from nanoapp_core import copies
from nanoapp_core.plotmodel import say
from nanoapp_core.plugins import ExperimentSpec, ParamSpec, RoleSpec
from nanoapp_core.store import resolved
from nanoapp_core.problems import Problem
from nanoapp_core.runcontrol import Described, Request
from PySide6.QtCore import QObject

from nanoapp.bridges.base import said
from nanoapp.bridges.context import AppContext
from nanoapp.bridges.experiments import Experiments
from nanoapp.bridges.run.fields import (
    _decls,
    _defaults,
    _experiment_map,
    _field,
    _Form,
    _role_map,
    _kind,
    _picks_asked,
    _typed,
    notes_of,
)
from nanoapp.bridges.run.filereads import RunFiles
from nanoapp.bridges.run.files import _file_entry, _is_file, _not_read
from nanoapp.bridges.run.picks import RunPicks
from nanoapp.bridges.shell import Shell
from nanoapp.bridges.run.parts import Face


# `as_run` with no run on show
NO_RUN: dict[str, Any] = {
    "values": {},
    "files": {},
    "hidden": [],
    "picks": {},
    "name": "",
    "sample": "",
    "roles": None,  # the run's roles, when the page's are not them
    "wiring": [],  # the channels of each of its roles, with label and limits
    "holds": {},  # channel -> the `{label, index}` of the role it has in this run
}


def _recorded(
    values: Mapping, units: Mapping, new: Sequence[ParamSpec]
) -> list[ParamSpec]:
    """The declarations a past run's values were written under, as far as its record says: the
    unit, and the type its JSON value shows."""

    def kind(value: object, wanted: str) -> str:
        if isinstance(value, bool):
            return "bool"
        if isinstance(value, list):
            found = {type(v).__name__ for v in value}
            fits = wanted.startswith("list[") and found <= {wanted[5:-1]}
            return wanted if fits else "list"
        return type(value).__name__

    wanted = {s.name: s.type for s in new}
    # an optional field left empty is recorded as none, whatever its type
    optional = {s.name for s in new if s.optional}
    return [
        ParamSpec(
            name,
            wanted[name]
            if value is None and name in optional
            else kind(value, wanted.get(name, "")),
            unit=units.get(name),
        )
        for name, value in values.items()
    ]


def still_meant(
    values: Mapping, units: Mapping, new: Sequence[ParamSpec]
) -> dict[str, Any]:
    """The values of a past run that still mean the same in the fields `new`."""
    return keep_typed(_recorded(values, units, new), new, values)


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


@dataclass
class _Copy:
    """The form of `ref` before it was opened for the next run, over a run of `run_ref`, and what
    was written in it as it opened."""

    ref: str
    run_ref: str
    kept: _Form
    wrote: tuple[Any, ...] = ()


def _wrote(form: _Form) -> tuple[Any, ...]:
    """What a person writes in a form, to compare."""
    parts = (form.name, form.sample, form.notes, form.values, form.picks)
    return deepcopy(parts)


def _unsent(decls: Sequence[RoleSpec], form: _Form) -> list[str]:
    """The settings of picks that were not sent: what a `when` hid."""
    return [
        f"{_field(decl, index)}.{spec.name}"
        for decl in decls
        for index, pick in enumerate(form.picks[decl.name])
        for spec in decl.settings
        if spec.name not in pick.settings
    ]


class RunForm:
    """Owns the forms (one per experiment, kept while the project is open), which one is on show
    (`offer`, `form`), the `useParameters` wish that waits for the offers (`wanted`) and, while a
    surface sets up the next run (`hold`), the run's own forms aside. It holds the picks (`picks`) and the file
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
        current: Callable[[str], str],
        spec: Callable[[Offer | None], ExperimentSpec | None],
        candidates: Callable[[str], list[dict[str, Any]]],
        open_control: Callable[[], bool],
        not_locked: Callable[..., None],
        locked_for: Callable[[str], bool],
        running: Callable[[str], bool],
        next_notes: Callable[[], str],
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
        self._get = face.get
        self._schedule = schedule
        self._sync_shown = sync_shown
        self._used_roles = used_roles
        self._instruments_roles = instruments_roles
        self._spec = spec
        self._candidates = candidates
        self._open_control = open_control
        self._not_locked = not_locked
        self._locked_for = locked_for
        self._running = running
        self._next_notes = next_notes
        self._refuse = refused
        self._launch = launch
        self._drop_launches = drop_launches
        self._drop_confirm = drop_confirm
        self.forms: dict[str, _Form] = {}
        self.offer: Offer | None = None
        # why the form on show has no offer in the list any more: no Start until it has one
        self.unlisted: Problem | None = None
        self.wanted: tuple[str, Mapping] | None = None
        self._reads: set[str] = set()  # launches a project move drops
        # who sets up the next run now (the page's copy, the sheet, which opens over it), each
        # with the form as it was before
        self._copies: dict[str, _Copy | None] = {}
        self._was: dict[str, Any] = {}  # its values as the page says "was"
        self.picks = RunPicks(
            form=lambda: self.form,
            offer=lambda: self.offer,
            spec=spec,
            instruments_roles=instruments_roles,
            current=current,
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
        self._copies.clear()

    def run_form(self, ref: str) -> _Form | None:
        """The form of `ref` as the page has it: not the one edited for the next run."""
        kept = (c.kept for c in self._copies.values() if c is not None and c.ref == ref)
        return next(kept, None) or self.forms.get(ref)

    @property
    def page_form(self) -> _Form | None:
        return self.run_form(self.offer.ref) if self.offer is not None else None

    @property
    def held(self) -> bool:
        """The next run is being set up."""
        return bool(self._copies)

    def run_began(self, ref: str, wrote: list[str] | None = None) -> None:
        """A run of `ref` has its folder: its form is that run's, and no other is. For
        one of the queue, `wrote` is its name, sample and notes as it was added: a form that a
        person has written something else in since stays theirs."""
        for form in (*self.forms.values(), *self._kept_forms()):
            form.of_run = False
        form = self.run_form(ref)
        if form is not None:
            mine = [form.name, form.sample, form.notes]
            blank = not (form.touched or form.notes)
            form.of_run = wrote is None or blank or mine == wrote

    def _kept_forms(self) -> list[_Form]:
        return [c.kept for c in self._copies.values() if c is not None]

    def hold(self, who: str, run_ref: str | None) -> None:
        """`who` begins to set up the next run. The form of the run that goes (`run_ref`, None when
        none does) is kept whole."""
        if who in self._copies:
            return
        self._copies[who] = None
        if run_ref is None:
            return
        ref = run_ref
        if ref not in self.forms:
            ref = self.offer.ref if self.offer else ""
        form, said, first = (
            self.forms.get(ref),
            self._next_notes(),
            not self._kept_forms(),
        )
        if form is None:
            return
        self._copies[who] = copy = _Copy(ref, run_ref, deepcopy(form))
        form.of_run = form.follows = False
        # held aside with the channels it has: they are the run's, whatever is picked next
        copy.kept.picked = copy.kept.picks is not None
        if first:
            if form is self.form:
                form.notes = said  # what the page's box says, to begin with
            self._was = self.shaped({"values": form.values})["values"]
            self._set(nextWas=self._was)
        copy.wrote = _wrote(form)

    def let_go(self, who: str, keep: bool = False, asking: bool = False) -> None:
        """`who` is done with the next run: the form goes back as it was before; with `keep` only
        when nothing was changed in it (nobody dropped what is typed there). While its Add is
        `asking` first the form stays on show, and is the run's again all the same."""
        opened = list(self._copies)
        copy = self._copies.pop(who, None)
        if copy is None:
            return
        if not self._kept_forms():
            self._set(nextWas={})
        # one opened over this one: what it gives back is this one's
        later = [self._copies[w] for w in opened[opened.index(who) + 1 :]]
        over = next((c for c in later if c is not None and c.ref == copy.ref), None)
        now = self.forms.get(copy.ref) if over is None else over.kept
        if keep and now is not None and _wrote(now) != copy.wrote:
            return
        if asking and now is not None:
            now.notes, now.of_run = copy.kept.notes, copy.kept.of_run
            now.follows = copy.kept.follows
            return
        if over is not None:
            over.kept = copy.kept
        else:
            self._put_kept(copy.ref, copy.kept)

    def carry_picks(self) -> None:
        """The channels just confirmed are also those of the copies opened over another copy;
        the first one held keeps the run's own."""
        form, offer = self.form, self.offer
        for copy in [c for c in self._copies.values() if c is not None][1:]:
            if form is not None and offer is not None and copy.ref == offer.ref:
                copy.kept.picks, copy.kept.picked = deepcopy(form.picks), True
                copy.kept.dropped = {}

    def outlived(self, who: str, run_ref: str) -> bool:
        """The copy of `who` was opened over a run of another experiment than `run_ref`."""
        copy = self._copies.get(who)
        return copy is not None and copy.run_ref != run_ref

    def _put_kept(self, ref: str, kept: _Form) -> None:
        """The form goes back as it was, unless its plugin was replaced meanwhile (then it
        is made anew, like any form)."""
        edited = self.forms.get(ref)
        if edited is None:  # its experiment went meanwhile
            return
        self.files.stale(ref, *(s.name for s in edited.specs if _kind(s) == "file"))
        self.forms[ref] = kept
        offer = self._experiments.offer(ref)
        on_show = self.offer is not None and self.offer.ref == ref
        if offer is None and on_show:
            offer = self.offer  # in no list, but it is what the page was made from
        if offer is not None:
            form, new = self._form_for(offer)
            if new:
                self._read_last(offer, form)
        if on_show:
            self.show()

    def drop_forms(self, path: str) -> None:
        """The plugin in `path` was updated or replaced: its forms are made anew, whatever it
        declares now. The words typed stay."""
        where = resolved(Path(path))
        stale = set()
        held = [(c.ref, c.kept) for c in self._copies.values() if c is not None]
        for ref, form in [*self.forms.items(), *held]:
            copy = copies.copy_of(form.folder) if form.folder else None
            if form.folder and resolved(copy.home if copy else form.folder) == where:
                form.folder = None  # like no offer's: `_form_for` makes another
                stale.add(ref)
        offer = self.offer
        if offer is not None and offer.ref in stale:
            form, _ = self._form_for(offer)
            self._read_last(offer, form)
            self.show()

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
        self.offer, self.unlisted = offer, None
        self._sync_shown()
        form, new = self._form_for(offer)
        if new:
            self._read_last(offer, form)
        self.show()

    def _form_for(self, offer: Offer) -> tuple[_Form, bool]:
        """The form of `offer`, and whether it is new. A form made for another folder or
        other fields of the plugin is dropped: no number in it is read as what the fields
        are now. The words typed stay."""
        form = self.forms.get(offer.ref)
        decls = _decls(offer, self._spec(offer))
        of = (offer.folder, offer.parameters, decls)
        if form is not None and (form.folder, form.specs, form.decls) == of:
            return form, False
        new = _Form(_defaults(offer), offer.parameters, decls, offer.folder)
        if form is not None:
            new.name, new.sample, new.notes = form.name, form.sample, form.notes
            new.of_run, new.follows = form.of_run, form.follows
            self.files.stale(
                offer.ref, *(s.name for s in form.specs if _kind(s) == "file")
            )
            if any(c is not None and c.ref == offer.ref for c in self._copies.values()):
                self._was = {}
                self._set(nextWas={})
        elif offer.ref == self._get("runRef"):  # first opened with its run on show
            view = self._get("view")
            new.of_run = bool(view["busy"] or view["folder"])
        self.forms[offer.ref] = new
        return new, True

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
            form.of_run = False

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

    def set_notes(self, text: str, ref: str = "") -> None:
        """Set the notes of the form as the page has it (of `ref`, or on show)."""
        form = self.run_form(ref) if ref else self.page_form
        if form is not None:
            form.notes, form.of_run = text, False
            self._set()

    def set_next_notes(self, text: str, ref: str) -> None:
        """Set the notes of the next run: the form is no longer as the last run left it."""
        form = self.forms.get(ref)
        if form is not None:
            form.notes, form.of_run = text, False
            self._set()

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

    def use_parameters(self, ref: str, record: Mapping) -> None:
        """Show the experiment `ref` with what the record of a past run says (see
        `Run.useParameters`); wait for the offers when they are not read yet."""
        offer = self._experiments.offer(ref)
        if offer is None:
            if not self._experiments.listed:
                self.wanted = (ref, dict(record))
            else:
                self._refuse(
                    "useParameters",
                    said(Problem("unknown-experiment", {"experiment": ref})),
                )
            return
        self.wanted = None
        self.use(offer, record)

    def use(self, offer: Offer, record: Mapping) -> None:
        self._not_locked(offer.ref)
        form, _ = self._form_for(offer)
        form.read = True
        form.touched = True
        self._take(offer, form, record.get("values") or {}, record.get("units") or {})
        form.sample = str(record.get("sample") or "")
        self.offer, self.unlisted = offer, None
        roles = record.get("picks")
        if roles is not None:  # the old run's picks, put back as a request's are
            decls = _decls(offer, self._spec(offer))
            settings = {d.name: d.settings for d in decls}
            asked = _picks_asked(
                {
                    role: [
                        {
                            **item,
                            "settings": still_meant(
                                item.get("settings") or {},
                                item.get("units") or {},
                                settings.get(role, ()),
                            ),
                        }
                        for item in items
                    ]
                    for role, items in roles.items()
                }
            )
            for decl in decls:
                # a role the record has no channel for was left empty: it stays empty
                if decl.shape != "one":
                    asked.setdefault(decl.name, ())
            self.picks.put_back(offer, form, asked)
        form.of_run = False
        self.show()
        self._shell.setSection("experiments")

    def _take(self, offer: Offer, form: _Form, values: Mapping, units: Mapping) -> None:
        """Put a past run's values in the form. A field it has no value for, or one that now
        means something else, takes its default; a file field keeps the form's file, as a
        record has no bytes."""
        fields = [s for s in offer.parameters if _kind(s) != "file"]
        kept = still_meant(values, units, fields)
        for spec in fields:
            form.values[spec.name] = _typed(spec, kept.get(spec.name, spec.default))

    def offers_changed(self) -> None:
        offer = self.offer
        if offer is not None:
            fresh = self._experiments.offer(offer.ref)
            if fresh is None:
                self._gone(offer)
            else:
                self.offer, self.unlisted = fresh, None
                form, new = self._form_for(fresh)
                if new:
                    self._read_last(fresh, form)
                    self.show()
                else:
                    self.refresh_roles()
        self.resolve_wanted()
        self._schedule()

    def _gone(self, offer: Offer) -> None:
        """The offer is not listed: close the form when its experiment left a plugin that
        reads well; a plugin that cannot be read keeps it, with Start off."""
        gone = Problem("unknown-experiment", {"experiment": offer.ref})
        # a failed read is over too, but lists nothing
        if not (self._experiments.listed and self._open_control()):
            self.unlisted = gone  # until a list has it
            return
        broken = self._experiments.offer(offer.plugin)
        if broken is not None and broken.problem is not None:
            self.unlisted = broken.problem
            return
        if self._running(offer.ref):  # its run goes: the page keeps its Stop
            self.unlisted = gone
            return
        self.forms.pop(offer.ref, None)
        self.offer = None
        self.show()
        self._refuse("open", said(gone))

    def resolve_wanted(self) -> None:
        """The first finished load of the offers settles a `useParameters` that waited for it: the
        experiment is there and the parameters go in, or it is not and the wish is dropped."""
        wanted = self.wanted
        if wanted is None or not self._experiments.listed:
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
            self._next_notes(),
            roles=self.picks.roles_of(form),
            confirmation=tuple(confirmation),
            described=Described(offer.name, form.specs, offer.in_name, form.decls),
        )

    def as_run(self, request: Request | None) -> dict[str, Any]:
        """What `request` was started with, as the page's cards show it (`NO_RUN` when it is not
        a run of the experiment on show): nothing of it comes from the form."""
        offer = self.offer
        if request is None or offer is None:
            return NO_RUN
        ran = request.described
        if request.experiment != offer.ref:
            # a run whose experiment left the offers is every page's: its own roles, never "None"
            if ran is None or self._experiments.offer(request.experiment) is not None:
                return NO_RUN
            return self._as_left(request, ran.roles)
        given = keep_typed(
            ran.parameters if ran else offer.parameters,
            offer.parameters,
            request.values,
        )
        values, files, hidden = {}, {}, []
        for spec in offer.parameters:
            if spec.name not in given:  # what `when` hid was not sent
                hidden.append(spec.name)
                continue
            value = _typed(spec, given[spec.name])
            if _is_file(value):
                value = files[spec.name] = _file_entry(value, False)
            values[spec.name] = value
        then = {d.name: d.settings for d in (ran.roles if ran else self.picks.specs())}
        decls = self.picks.specs()
        form = _Form(values, picks=self.picks.started_with(request.roles, then, decls))
        hidden += _unsent(decls, form)
        return {
            **NO_RUN,
            "wiring": self._wiring(decls),
            "values": values,
            "files": files,
            "hidden": hidden,
            "picks": self.picks.shown(form, decls),
            "name": request.name,
            "sample": request.sample,
        }

    def holds(self, request: Request) -> dict[str, dict[str, Any]]:
        """Which role of the going run each channel it holds is, from the run alone: whatever
        page or form is shown."""
        if request.described is None:
            return {}
        decls = request.described.roles
        then = {d.name: d.settings for d in decls}
        picks = self.picks.started_with(request.roles, then, decls)
        language = self._context.language
        return {
            pick.channel: {
                "label": say(decl.label, language) or decl.name,
                "index": index if decl.shape == "list" else -1,
            }
            for decl in decls
            for index, pick in enumerate(picks[decl.name])
        }

    def _as_left(self, request: Request, decls: Sequence[RoleSpec]) -> dict[str, Any]:
        """The roles and channels of a run whose experiment is not offered, offering each role
        the channels it drives."""
        then = {d.name: d.settings for d in decls}
        form = _Form({}, picks=self.picks.started_with(request.roles, then, decls))
        language, labels = self._context.language, self.offer.kind_labels
        roles = [
            {
                **_role_map(decl, [], language, labels),
                "offered": [
                    {
                        "channel": pick.channel,
                        "atEnds": [pick.at_end] if pick.at_end else [],
                    }
                    for pick in form.picks[decl.name]
                ],
            }
            for decl in decls
        ]
        return {
            **NO_RUN,
            "hidden": _unsent(decls, form),
            "picks": self.picks.shown(form, decls),
            "name": request.name,
            "sample": request.sample,
            "roles": roles,
            "wiring": self._wiring(decls),
        }

    def _wiring(self, decls: Sequence[RoleSpec]) -> list[dict[str, Any]]:
        return [{"name": d.name, "candidates": self._candidates(d.kind)} for d in decls]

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
        form, _ = self._form_for(offer)
        ran = request.described  # what the request's values were typed under
        old = ran.parameters if ran else ()
        kept = keep_typed(old, offer.parameters, request.values)
        known = {s.name: s for s in offer.parameters}
        same = keep_typed(old, offer.parameters, dict.fromkeys(known))
        # a new or changed field takes its default, not what the form held
        form.values.update(
            {
                name: _typed(spec, kept.get(name, spec.default))
                for name, spec in known.items()
                if name in request.values or name not in same
            }
        )
        for name, value in kept.items():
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
        self.offer, self.unlisted = offer, None
        then = {d.name: d.settings for d in (ran.roles if ran else ())}
        self.picks.put_back(offer, form, request.roles, then)
        form.of_run = False
        self.show()
        self._shell.setSection("experiments")
        return None

    def _last_read(self, ref: str, outcome: Any) -> None:
        form = self.forms.get(ref)
        if form is None or form.touched:
            return
        last, sample = outcome
        offer = self._experiments.offer(ref) or self.offer
        if offer is not None and offer.ref == ref:
            form, new = self._form_for(offer)
            if new:  # replaced while this read: it reads again for the new form
                return self._read_last(offer, form)
        if last and offer is not None and offer.ref == ref:
            self._take(
                offer,
                form,
                last.get("parameters") or {},
                last.get("units") or {},
            )
        if sample and not form.sample:
            form.sample = sample
        if self.form is form:
            self._set(values=dict(form.values), sample=form.sample)
            self._schedule()
