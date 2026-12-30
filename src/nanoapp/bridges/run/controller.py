"""The controller of a series over temperature: a role like any other (`runcontrol.CONTROLLER`),
suggested, confirmed, saved and compared as the roles of an experiment are, in the table
`controller_scope` of each experiment the series repeats."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from typing import Any

from nanoapp_core import wiring
from nanoapp_core.errors import Refused
from nanoapp_core.instrument_files import InstrumentsError
from nanoapp_core.problems import Problem
from nanoapp_core.runcontrol import CONTROLLER, controller_scope

from nanoapp.bridges.base import said
from nanoapp.bridges.context import AppContext
from nanoapp.bridges.run.fields import _role_map
from nanoapp.bridges.shell import Shell

log = logging.getLogger(__name__)


class SeriesController:
    """`refs` are the experiments of the runs a series is made of."""

    def __init__(
        self, context: AppContext, shell: Shell, instruments: Any, connections: Any
    ) -> None:
        self._context = context
        self._shell = shell
        self._instruments = instruments
        self._connections = connections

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
            if name := next((n for n, other in stale.items() if other), None):
                return Problem("instrument-replaced", {"instrument": name})
            if stale:
                return Problem("connections-unconfirmed")
        return channel, found[0][1]

    def confirm(self, refs: Sequence[str], channel: str) -> None:
        """Save `channel` as the controller of each of `refs`; a Refused saves nothing more."""
        if gone := self._connections.project_gone():
            raise Refused(gone)
        user, project = self._shell.current_user(), self._shell.project
        if user is None or not project:
            raise Refused(Problem("closed"))
        if channel not in self._offered():
            raise Refused(Problem("not-on-instruments", {"channels": [channel]}))
        path = self._context.data_folder.connections_path(user, project)
        for ref in refs:
            table = {CONTROLLER.name: channel}
            try:
                scope = controller_scope(ref)
                wiring.save(path, scope, table, self._instruments.defined())
            except InstrumentsError as error:
                facts = {"detail": str(error)}
                raise Refused(Problem("unreadable-connections", facts)) from None
        after = user.settings
        for ref in refs:
            after = wiring.remember(after, controller_scope(ref), table)
        try:
            saved = self._context.data_folder.save_settings(user, after)
        except OSError as error:  # the controller is confirmed all the same
            log.warning("Last used channel not kept: %s", error)
            return
        self._shell.adopt_user(saved)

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
        user, project = self._shell.current_user(), self._shell.project
        if user is None or not project:
            return "", {}
        scope = controller_scope(ref)
        try:
            path = self._context.data_folder.connections_path(user, project)
            saved = wiring.load_connections(path).get(scope, {})
            record = wiring.load_made_on(path).get(scope, {})
        except ValueError, OSError:
            return "", {}  # an unreadable file confirms nothing
        channels = wiring.channels_of(saved.get(CONTROLLER.name))
        return next(iter(channels), ""), record
