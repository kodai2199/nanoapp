"""The controller of a series over temperature: a role like any other (`runcontrol.CONTROLLER`),
read, suggested, compared, confirmed and remembered as the roles of an experiment are, in the
table `controller_scope` of each experiment the series repeats."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from nanoapp_core import wiring
from nanoapp_core.errors import Refused
from nanoapp_core.problems import Problem
from nanoapp_core.runcontrol import CONTROLLER, controller_scope

from nanoapp.bridges.base import said
from nanoapp.bridges.context import AppContext
from nanoapp.bridges.run.connections import (
    read_scope,
    remember_last,
    write_scope,
)
from nanoapp.bridges.run.fields import _role_map
from nanoapp.bridges.run.gate import another_instrument
from nanoapp.bridges.shell import Shell


class SeriesController:
    """`refs` are the experiments of the runs a series is made of."""

    def __init__(
        self, context: AppContext, shell: Shell, instruments: Any, connections: Any
    ) -> None:
        self._context = context
        self._shell = shell
        self._instruments = instruments
        self._connections = connections
        self._bound: tuple[str, str] = ("", "")  # scope, channel: what `bind` holds
        instruments.activeChanged.connect(self._bind_again)

    def bind(self, refs: Sequence[str], channel: str) -> None:
        """Hold `channel` on the live instruments while the dialog shows it, as a page holds
        its roles' (connected, and its limits asked for); "" lets go."""
        wanted = (controller_scope(refs[0]), channel) if channel else ("", "")
        if wanted == self._bound:
            return
        scope, self._bound = self._bound[0], wanted
        if scope:
            self._instruments.attempt("channels.unbind_scope", scope)
        self._hold()

    def _bind_again(self) -> None:
        """Instruments newly opened hold nothing of the open dialog: bind it once."""
        if self._instruments.active:
            self._hold()

    def _hold(self) -> None:
        scope, channel = self._bound
        if channel:  # one it cannot hold is said by the gate
            roles = {CONTROLLER.name: channel}
            self._instruments.attempt(
                "channels.bind_scope", scope, roles, (CONTROLLER,)
            )

    def confirmed(self, refs: Sequence[str]) -> tuple[str, wiring.MadeOn] | Problem:
        """The channel confirmed for all of `refs` and the instrument it was confirmed on, or
        why there is none."""
        current = self._instruments.channel_key
        found = [self._read(ref) for ref in refs]
        channels = {current(channel) for channel, _ in found if channel}
        if len(channels) != 1 or not all(channel for channel, _ in found):
            return Problem("connections-unconfirmed")
        [channel] = channels
        if channel not in self._offered():
            return Problem("not-on-instruments", {"channels": [channel]})
        for _, record in found:
            stale = wiring.replaced([channel], record, self._instruments.defined())
            if problem := another_instrument(stale):
                return problem
            if stale:
                return Problem("connections-unconfirmed")
        record = found[0][1]
        return channel, wiring.vouched([channel], record, self._instruments.defined())

    def confirm(self, refs: Sequence[str], channel: str) -> None:
        """Save `channel` as the controller of each of `refs`; a Refused saves nothing more."""
        if channel not in self._offered():
            raise Refused(Problem("not-on-instruments", {"channels": [channel]}))
        table = {CONTROLLER.name: channel}
        for ref in refs:
            scope = controller_scope(ref)
            write_scope(self._context, self._shell, scope, table, self._instruments)
        remember_last(
            self._context, self._shell, {controller_scope(r): table for r in refs}
        )

    def shown(self, refs: Sequence[str], picked: str) -> dict[str, Any]:
        """The controller's row as the series dialog draws it: `role`, `pick`, `choices`,
        `candidates`, `confirmed`, `confirmable` and `why` not ({} when confirmed)."""
        current = self._instruments.channel_key
        offered = self._offered()
        channel = current(picked) if picked else self._suggested(refs)
        found = self.confirmed(refs)
        confirmed = not isinstance(found, Problem) and found[0] == channel
        why: dict[str, Any] = {}
        if not confirmed:
            stale = isinstance(found, Problem) and found.code == "instrument-replaced"
            why = said(found if stale else Problem("connections-unconfirmed"))
        rows = [{"role": CONTROLLER.name, "channel": c} for c in offered]
        role = _role_map(CONTROLLER, rows, self._context.language)
        for item in role["offered"]:
            item["atEnds"] = []  # a controller is left at its set point: nothing to ask
        pick = {"channel": channel, "settings": {}, "atEnd": None, "atEndDefault": ""}
        return {
            "role": {**role, "atEnds": []},
            "pick": pick if channel else None,
            "choices": role["offered"],
            "candidates": self._connections.candidates(CONTROLLER.kind),
            "confirmed": confirmed,
            "confirmable": channel in offered,
            "why": why,
        }

    def _offered(self) -> list[str]:
        return [c.channel for c in self._instruments.fitting(CONTROLLER.kind)]

    def _suggested(self, refs: Sequence[str]) -> str:
        """The channel every one of `refs` suggests (saved, label, last used), else none."""
        user = self._shell.current_user()
        found = set()
        for ref in refs:
            saved = self._read(ref)[0]
            last = (
                {}
                if user is None
                else user.settings.last_channels.get(controller_scope(ref), {})
            )
            choice = wiring.resolve_picks(
                (CONTROLLER,),
                self._instruments.fitting,
                self._instruments.channel_key,
                {CONTROLLER.name: saved} if saved else {},
                last,
            )[CONTROLLER.name]
            found.add(choice.channel or "")
        return found.pop() if len(found) == 1 else ""

    def _read(self, ref: str) -> tuple[str, wiring.MadeOn]:
        """What the project saved as the controller of `ref`, and on which instrument."""
        saved, record = read_scope(self._context, self._shell, controller_scope(ref))
        channels = wiring.channels_of(saved.get(CONTROLLER.name))
        return next(iter(channels), ""), record
