"""The picks of an experiment's roles: which instruments channels the form's roles run on, with their
settings, and how they are put in a request."""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping, Sequence
from typing import Any

from nanoapp_core.errors import Refused
from nanoapp_core.experiments import Offer, keep_typed
from nanoapp_core.plugins import ExperimentSpec, RoleSpec
from nanoapp_core.problems import Problem

from nanoapp.bridges.run.fields import (
    _decls,
    _defaults_of,
    _at_end_default,
    _field,
    _Form,
    _hidden_in,
    _unshown,
    _native,
    _offered,
    _Pick,
    _typed,
)


class RunPicks:
    """The form's picks: the lists live in the form (`_Form.picks`); this fits them to the
    instruments, edits them and reads them as a request. It knows the form on show, the offer and the
    instruments' roles only through the callables it is given."""

    def __init__(
        self,
        *,
        form: Callable[[], _Form | None],
        offer: Callable[[], Offer | None],
        spec: Callable[[Offer | None], ExperimentSpec | None],
        instruments_roles: Callable[[], list[Mapping[str, Any]]],
        current: Callable[[str], str],
        not_locked: Callable[..., None],
        changed: Callable[..., None],
    ) -> None:
        self._form = form
        self._offer = offer
        self._spec = spec
        self._instruments_roles = instruments_roles
        self._current = current
        self._not_locked = not_locked
        self._changed = changed

    def specs(self) -> tuple[RoleSpec, ...]:
        offer = self._offer()
        return _decls(offer, self._spec(offer)) if offer is not None else ()

    def offered(self, decl: RoleSpec) -> list[dict[str, Any]]:
        return _offered(decl, self._instruments_roles())

    def _new_pick(self, decl: RoleSpec, channel: dict[str, Any]) -> _Pick:
        return _Pick(channel["channel"], _defaults_of(decl.settings), None)

    def _initial(self, decl: RoleSpec, taken: Collection[str] = ()) -> list[_Pick]:
        """The picks a form starts with: what the connections chose for the role, never a free
        channel: a channel is driven only once someone picked it (Giulio, 30 December). A list
        takes the one the project saved. A channel another pick holds (`taken`) is left out."""
        rows = [r for r in self._instruments_roles() if r.get("role") == decl.name]
        if decl.shape == "list":
            # as saved: a channel the instruments lack stays, for the person to see
            offered = [r for r in rows if r.get("saved")]
            offered = offered[: decl.max] if decl.max is not None else offered
        else:
            chosen = {r["channel"] for r in rows if r.get("chosen")}
            offered = [
                o
                for o in self.offered(decl)
                if o["channel"] in chosen and o["channel"] not in taken
            ][:1]
        return [self._new_pick(decl, channel) for channel in offered]

    def _initials(self, decls: Sequence[RoleSpec]) -> dict[str, list[_Pick]]:
        """The starting picks of every role, no channel in two of them."""
        found: dict[str, list[_Pick]] = {}
        for decl in decls:
            found[decl.name] = self._initial(decl, _channels_of(found))
        return found

    def fit(self, form: _Form) -> None:
        """Make the form's picks fit the instruments: made anew while nobody chose, else a pick whose
        channel the instruments no longer has stays (the check says `not-on-instruments`) and a role never seen
        starts."""
        decls = self.specs()
        old = form.picks
        if old is None or not form.picked:
            form.picks = self._initials(decls)
            return
        fitted: dict[str, list[_Pick]] = {}
        for decl in decls:
            offered = {o["channel"]: o for o in self.offered(decl)}
            if decl.name not in old:
                fitted[decl.name] = self._initial(decl, _channels_of(fitted))
                continue
            fitted[decl.name] = list(old[decl.name])
            for pick in fitted[decl.name]:
                pick.channel = self._current(pick.channel)  # a renamed instrument's
                found = offered.get(pick.channel)
                if (
                    found is not None
                    and pick.at_end is not None
                    and pick.at_end not in found["atEnds"]
                ):
                    # the channel does not allow it: the core chooses
                    pick.at_end = None
        form.picks = fitted

    def off_instruments(self, form: _Form) -> dict[str, list[str]]:
        """The channels picked that the instruments do not offer now, by role."""
        found: dict[str, list[str]] = {}
        for decl in self.specs():
            offered = {o["channel"] for o in self.offered(decl)}
            gone = [
                p.channel
                for p in (form.picks or {}).get(decl.name, ())
                if p.channel and p.channel not in offered
            ]
            if gone:
                found[decl.name] = gone
        return found

    def shown(
        self, form: _Form, roles: Sequence[RoleSpec] | None = None
    ) -> dict[str, list[dict[str, Any]]]:
        """The picks as QML reads them, of the offer's roles unless `roles` are given."""
        decls = {d.name: d for d in (self.specs() if roles is None else roles)}
        found: dict[str, list[dict[str, Any]]] = {}
        for name, picks in (form.picks or {}).items():
            decl = decls.get(name)
            offered = {o["channel"]: o for o in self.offered(decl)} if decl else {}
            found[name] = [
                pick.shown(_at_end_default(decl, offered.get(pick.channel)))
                for pick in picks
            ]
        return found

    def hidden(self, offer: Offer, form: _Form) -> list[str]:
        """The fields `when` hides now: parameters, and settings of picks (`sources[1].start`)."""
        _, _, hidden = _hidden_in(offer.parameters, form.values)
        hidden += _unshown(offer, form)
        for decl in self.specs():
            for index, pick in enumerate((form.picks or {}).get(decl.name, ())):
                _, _, names = _hidden_in(decl.settings, pick.settings)
                hidden += [f"{_field(decl, index)}.{name}" for name in names]
        return hidden

    def roles_of(self, form: _Form) -> dict[str, Any]:
        """The request's picks, naming every role: a role of one or an optional one its pick, or
        None when it has none; a list its picks in run order, as many as chosen. The run takes its
        channels from this alone."""
        roles: dict[str, Any] = {}
        for decl in self.specs():
            picks = [_native(decl, p) for _, p in self._sent(form, decl)]
            if decl.shape == "list":
                roles[decl.name] = tuple(picks)
            else:
                roles[decl.name] = picks[0] if picks else None
        return roles

    def _sent(self, form: _Form, decl: RoleSpec) -> list[tuple[int, _Pick]]:
        """The picks of `decl` a request names, each with its row: an empty one, or one off the
        instruments, stays in the form, unsent (the gate refuses)."""
        offered = {o["channel"] for o in self.offered(decl)}
        picks = enumerate((form.picks or {}).get(decl.name, ()))
        return [(row, p) for row, p in picks if p.channel in offered]

    def in_rows(self, form: _Form, field: str) -> str:
        """A field of the request ("sources[1].start", a list's places as it sends them) as the
        form's rows number it."""
        role, _, rest = field.partition("[")
        at, closed, tail = rest.partition("]")
        decl = next((d for d in self.specs() if d.name == role), None)
        if decl is None or decl.shape != "list" or not closed or not at.isdigit():
            return field
        sent = self._sent(form, decl)
        return f"{role}[{sent[int(at)][0]}]{tail}" if int(at) < len(sent) else field

    def _on_role(self, role: str) -> tuple[_Form, RoleSpec]:
        """The form and declaration of `role` for a pick slot; refuses when there are none."""
        form = self._form()
        if form is None or self._offer() is None:
            raise Refused(Problem("no-experiment"))
        decl = next((d for d in self.specs() if d.name == role), None)
        if decl is None:
            raise Refused(Problem("not-found", {"name": role}))
        self._not_locked()
        if form.picks is None:
            self.fit(form)
        return form, decl

    def add(self, role: str, channel: str) -> None:
        """Pick one more instruments channel for `role`: at the end of a list, or the only place of an
        optional role left empty. "" adds a row of a list for the person to choose in. The check
        says when it is too many, or one channel twice."""
        form, decl = self._on_role(role)
        offered = {o["channel"]: o for o in self.offered(decl)}
        empty = decl.shape == "list" and not channel
        if not empty and channel not in offered:
            raise Refused(Problem("not-on-instruments", {"channels": [channel]}))
        picks = form.picks[role]  # type: ignore[index]
        if decl.shape != "list" and picks:
            raise Refused(Problem("full", {"role": role}))
        picks.append(self._new_pick(decl, offered.get(channel, {"channel": ""})))
        self._changed(form, role)

    def remove(self, role: str, index: int) -> None:
        form, _ = self._on_role(role)
        picks = form.picks[role]  # type: ignore[index]
        if not 0 <= index < len(picks):
            raise Refused(Problem("not-found", {"name": role}))
        del picks[index]
        self._changed(form, role)

    def move(self, role: str, source: int, target: int) -> None:
        """Move a pick of `role` from place `source` to place `target` (the run order)."""
        form, _ = self._on_role(role)
        picks = form.picks[role]  # type: ignore[index]
        if not (0 <= source < len(picks) and 0 <= target < len(picks)):
            raise Refused(Problem("not-found", {"name": role}))
        picks.insert(target, picks.pop(source))
        self._changed(form, role)

    def set_channel(self, role: str, index: int, channel: str) -> None:
        """Pick another channel at place `index`; for an optional role "" leaves it out (None).
        A place just past the end adds the pick of a role that has none."""
        form, decl = self._on_role(role)
        picks = form.picks[role]  # type: ignore[index]
        if not 0 <= index <= len(picks):
            raise Refused(Problem("not-found", {"name": role}))
        if index == len(picks) and decl.shape != "list" and picks:
            raise Refused(Problem("full", {"role": role}))
        if not channel:
            if decl.shape != "optional" or index >= len(picks):
                raise Refused(Problem("not-optional", {"role": role}))
            del picks[index]
            self._changed(form, role)
            return
        offered = {o["channel"]: o for o in self.offered(decl)}
        if channel not in offered:
            raise Refused(Problem("not-on-instruments", {"channels": [channel]}))
        if index == len(picks):
            picks.append(self._new_pick(decl, offered[channel]))
        else:
            picks[index].channel = channel
            if picks[index].at_end not in (None, *offered[channel]["atEnds"]):
                picks[index].at_end = None
        self._changed(form, role)

    def set_setting(self, role: str, index: int, name: str, value: Any) -> None:
        """Set one setting of the pick at `index` to what was typed (text, or a bool for a switch)."""
        form, decl = self._on_role(role)
        spec = next((s for s in decl.settings if s.name == name), None)
        picks = form.picks[role]  # type: ignore[index]
        if spec is None or not 0 <= index < len(picks):
            raise Refused(Problem("not-found", {"name": name}))
        picks[index].settings[name] = _typed(spec, value)
        self._changed(form, role)

    def set_at_end(self, role: str, index: int, at_end: str) -> None:
        """Say how the pick at `index` ends: one of its channel's at_end values ("zero" or "keep")."""
        form, decl = self._on_role(role)
        picks = form.picks[role]  # type: ignore[index]
        if not 0 <= index < len(picks):
            raise Refused(Problem("not-found", {"name": role}))
        offered = next(
            (o for o in self.offered(decl) if o["channel"] == picks[index].channel),
            None,
        )
        if offered is None or at_end not in offered["atEnds"]:
            raise Refused(Problem("bad-at-end", {"value": at_end}))
        picks[index].at_end = at_end
        self._changed(form, role)

    def put_back(
        self,
        offer: Offer,
        form: _Form,
        roles: Mapping[str, Any] | None,
        then: Mapping[str, Sequence[Any]] | None = None,
    ) -> None:
        """The picks of a request in the form: their settings and at_end as given. A channel the
        instruments no longer has is dropped, and the form says so (`problems`) until the person picks."""
        form.dropped = {}
        form.error, form.columns = None, []
        if roles is None:  # no picks asked: the instruments'
            form.picks, form.picked = None, False
            return
        picks: dict[str, list[_Pick]] = {}
        for decl in _decls(offer, self._spec(offer)):
            offered = {o["channel"]: o for o in self.offered(decl)}
            if decl.name not in roles:
                picks[decl.name] = self._initial(decl, _channels_of(picks))
                continue
            kept: list[_Pick] = []
            for item in _items(roles[decl.name]):
                if item.channel not in offered:
                    form.dropped.setdefault(decl.name, []).append(item.channel)
                    continue
                settings = _defaults_of(decl.settings)
                settings.update(_typed_settings(decl, item, then))
                kept.append(_Pick(item.channel, settings, item.at_end or None))
            picks[decl.name] = kept
        form.picks, form.picked = picks, True

    def started_with(
        self,
        roles: Mapping[str, Any] | None,
        then: Mapping[str, Sequence[Any]],
        decls: Sequence[RoleSpec],
    ) -> dict[str, list[_Pick]]:
        """The picks a run was started with: its channels under the instruments' current names,
        and the settings it was given (what a `when` hid was not)."""
        return {
            decl.name: [
                _Pick(
                    self._current(item.channel),
                    _typed_settings(decl, item, then),
                    item.at_end or None,
                )
                for item in _items((roles or {}).get(decl.name))
            ]
            for decl in decls
        }


def _items(given: Any) -> list[Any]:
    """A request's picks of one role, as a list."""
    if given is None:
        return []
    return list(given) if isinstance(given, (tuple, list)) else [given]


def _typed_settings(
    decl: RoleSpec, item: Any, then: Mapping[str, Sequence[Any]] | None
) -> dict[str, object]:
    """The settings a request's pick names, as a form holds them; `then` describes what they
    were typed under."""
    given = item.settings or {}
    if then is not None:
        given = keep_typed(then.get(decl.name, ()), decl.settings, given)
    known = {s.name: s for s in decl.settings}
    return {
        name: _typed(known[name], value)
        for name, value in given.items()
        if name in known and value is not None
    }


def _channels_of(picks: Mapping[str, Sequence[_Pick]]) -> set[str]:
    """Every channel the picks hold."""
    return {pick.channel for found in picks.values() for pick in found}
