"""The one gate of a run: whether the connections of the form's experiment are confirmed, and why no
request for a run or for the queue may be made from it."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from nanoapp_core.wiring import holder_of
from nanoapp_core.plotmodel import say
from nanoapp_core.plugins import RoleSpec
from nanoapp_core.problems import LANGUAGES, Problem

from nanoapp.bridges.run.picks import RunPicks


class RunGate:
    """Confirmed: the picks can run (`unready`), every role's equal what the project saved, for
    exactly this experiment and project, and no Edit of its connections is open. It knows the form, the offer and the
    connections bridge only through the callables it is given."""

    def __init__(
        self,
        *,
        form: Callable[[], Any],
        offer: Callable[[], Any],
        picks: RunPicks,
        connections: Callable[[], Any],
    ) -> None:
        self._form = form
        self._offer = offer
        self._picks = picks
        self._connections = connections
        # the experiments with an Edit of their connections open: not confirmed until Confirm
        self.editing: set[str] = set()

    def wanted(self) -> dict[str, list[str]]:
        """The channels the form picks for each role it declares."""
        form = self._form()
        picks = (form.picks if form is not None else None) or {}
        return {
            d.name: [p.channel for p in picks.get(d.name, ())] for d in self._specs()
        }

    def saved(self) -> dict[str, list[str] | None] | None:
        """The same as the project saved it (None for a role it never chose); None when the
        connections bridge is not open on the form's experiment."""
        offer, connections = self._offer(), self._connections()
        if offer is None or connections is None or connections.experiment != offer.ref:
            return None
        chosen = connections.chosen()
        return {d.name: chosen.get(d.name) for d in self._specs()}

    def confirmed(self) -> bool:
        if not self._specs():
            return True
        offer = self._offer()
        if offer.ref in self.editing or self._form() is None or self.unready():
            return False
        wanted = self.wanted()
        return self.saved() == wanted and not self._connections().replaced(_all(wanted))

    def replaced(self) -> Problem | None:
        """The picked channel confirmed on another instrument than is under its name now."""
        connections = self._connections()
        if connections is None or self.saved() is None:
            return None
        chosen = _all({n: c or [] for n, c in self.saved().items()})
        return another_instrument(
            connections.replaced([c for c in _all(self.wanted()) if c in chosen])
        )

    def unready(self) -> Problem | None:
        """Why the picks cannot go to a run as they are, confirmed or not: a channel the
        instruments lack (picked, or dropped from a run taken back), or a role without the
        channels it needs."""
        form = self._form()
        if not self._specs() or form is None:
            return None
        dropped = [c for channels in form.dropped.values() for c in channels]
        if dropped:
            return Problem("not-on-instruments", {"channels": dropped})
        return self.short()

    def unoffered(self) -> list[Problem]:
        """The roles that need a channel and are offered none."""
        return [
            Problem("missing-role", {"role": d.name, "kind": d.kind})
            for d in self._specs()
            if _needed(d) and not self._picks.offered(d)
        ]

    def short(self) -> Problem | None:
        """What keeps the picked channels from running: one the instruments lack, a role
        below what it takes or a list over it, one channel twice."""
        specs, found = self._specs(), self._picks.off_instruments(self._form())
        if gone := [c for channels in found.values() for c in channels]:
            return Problem("not-on-instruments", {"channels": gone})
        if missing := self.unoffered():
            return missing[0]
        taken: dict[str, str] = {}
        for decl, channels in zip(specs, self.wanted().values()):
            if len(channels) < _needed(decl) or "" in channels:
                label = {n: say(decl.label, n) or decl.name for n in LANGUAGES}
                return Problem("not-bound", {"role": label})
            if (
                decl.shape == "list"
                and decl.max is not None
                and len(channels) > decl.max
            ):
                return Problem("too-many", {"max": decl.max})
            for channel in channels:
                if holder_of(taken, channel):
                    return Problem("used-twice", {"channel": channel})
                taken[channel] = decl.name
        return None

    def refusal(self) -> Problem | None:
        """Why no request may be made for a run or the queue, else None. The saved choice is read
        from the file now."""
        if (connections := self._connections()) is not None:
            connections.forget_chosen()
        if problem := self.unready():
            return problem
        if self.confirmed():
            return None
        # a project renamed elsewhere has no saved choice: that, not Confirm, is what to say
        gone = connections.project_gone() if connections is not None else None
        return gone or self.replaced() or Problem("connections-unconfirmed")

    def _specs(self) -> tuple[RoleSpec, ...]:
        return self._picks.specs()


def another_instrument(stale: dict[str, bool]) -> Problem | None:
    """Of `wiring.replaced`'s answer, a name that another instrument is under now."""
    name = next((n for n, another in stale.items() if another), None)
    return (
        None if name is None else Problem("instrument-replaced", {"instrument": name})
    )


def _all(picks: dict[str, list[str]]) -> list[str]:
    return [c for channels in picks.values() for c in channels]


def _needed(decl: RoleSpec) -> int:
    """The fewest channels `decl` takes."""
    if decl.shape == "list":
        return decl.min
    return 0 if decl.shape == "optional" else 1
