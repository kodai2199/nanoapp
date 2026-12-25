"""The instruments bridge: the live instruments of the open project, shown to QML as plain lists and maps.

One `LiveInstruments` lives while a project is open. Everything that can wait (finding plugins,
opening, closing) runs on a thread of the bridge; the core calls `on_change` on its own
threads, and that is forwarded to the GUI thread by a queued signal, where the view is read,
converted, compared with what QML holds and only what changed is announced. Numbers are
formatted here, by `formatting.reading_parts` and `short_number`. A refusal of the core is the
signal `refusedProblem(action, problem)`, except where a field shows it in place (`setChannelLimit`); the detail is text, or JSON for `kept`: `[role, channel, value or null, unit]`.

The parts, each a plain object that owns its state: `Life` (the live instruments and the ways in and
out of it), `Feed` (the view read and shown), `Typed` (refused texts), `Listing` (since when,
names taken), `Problems` (what the bridge itself says went wrong), `Calls` (the slots' calls
to the core). This class is what QML sees, and wires them.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from nanoapp_core.problems import Problem
from PySide6.QtCore import Property, QObject, Signal

from nanoapp.bridges._hub import RunHub
from nanoapp.bridges.base import Bridge, action, state
from nanoapp.bridges.instruments.calls import Calls
from nanoapp.bridges.instruments.feed import Feed
from nanoapp.bridges.instruments.listing import Listing
from nanoapp.bridges.authors import Authors
from nanoapp.bridges.instruments.life import Life, Ports
from nanoapp.bridges.instruments.problems import Problems
from nanoapp.bridges.instruments.readiness import _told
from nanoapp.bridges.instruments.relay import _Notifier, _Relay
from nanoapp.bridges.instruments.typed import Typed
from nanoapp.bridges.instruments.words import in_shown_unit, si_step
from nanoapp.bridges.context import AppContext, _no_runs
from nanoapp.bridges.settings import Settings
from nanoapp.bridges.shell import Shell

RUN_WAIT = 10.0  # longest quitting the app waits for a run still going (then it is abandoned by force)


class Instruments(Bridge):
    """The live instruments of the project that is open.

    It is also the gate of the project: every way out of it (the Shell's, the Finder's, removing
    the user or project, moving the data, switching the simulated instruments) asks `request`
    first. While a set of instruments is there, the way out is kept as the pending change and the instruments are
    left in two phases (`closing` is true during both): the outputs are brought to zero (the
    live instruments' `zero()`, waited for through its view), and only when nothing is left unsafe
    the instruments are closed and the change made. If the zero failed or something is not safe, the
    way out is STUCK with the instruments still open and connected: `notSafe` says why, `stuck` is
    true and `leaveStuck` is emitted, the change stays pending. `leave()` (or asking the same
    way again) tries the zero once more; `cancelLeave()` drops the change and goes back to the
    open instruments; `leaveAnyway()` closes it (each driver makes its own last attempt at zero) and
    makes the change. A close that then reports channels, or raises, is said once, after the
    change, as `refusedProblem("leave", problem)`.
    A reload and the simulated switch open the same project again (`shell.Reopen`): no
    `leaveAnyway()` then (`canLeaveAnyway` false), and waiting runs refuse them.
    """

    # An action the core did; `refused` is one it did not. The screen drops a refusal's banner on it.
    done = Signal(str)
    left = Signal()
    leaveStuck = Signal()

    active = state(bool, False)
    opening = state(bool, False)
    # While opening waits for a plugin's environment: how that goes (`progress_map`), else {}.
    openingProgress = state("QVariantMap", {})
    closing = state(bool, False)
    stuck = state(bool, False)
    ready = state(bool, False)
    todo = state("QVariantMap", {"code": "", "name": ""})
    waiting = state("QVariantList", [])
    problems = state("QVariantList", [])
    instruments = state("QVariantList", [])
    suggestions = state("QVariantList", [])
    statusItems = state("QVariantList", [])
    searching = state(bool, False)
    found = state("QVariantList", [])
    searched = state("QVariantList", [])
    drivers = state("QVariantList", [])
    zeroing = state(bool, False)
    canZero = state(bool, False)
    # instruments on loan to a run (the core view's `lent`): the screen shows what the
    # core would refuse as "in-run" as disabled.
    lent = state(bool, False)
    # what each channel reads now, by "instrument:channel": [{label, value, unit, set}], for the
    # live readings of a run's page
    readings = state("QVariantMap", {})
    # the channels the instruments hold, [{channel "instrument:channel", label wired to ("" none), away
    # (set away from zero), output {value, unit}}]: the status line, leaving sheet and overview
    held = state("QVariantList", [])
    # channels bound without the limits their kind needs, by "instrument:channel":
    # {accepted, remaining: seconds the 10-second warning still takes, -1 none open}
    noLimits = state("QVariantMap", {})
    # channels a run left on and the instruments have not taken back, the question asked when
    # leaving: [{instrument, channel, role, value, unit, run}].
    kept = state("QVariantList", [])
    # About how many seconds a zero in progress still takes, at most; -1 when none runs.
    zeroRemaining = state(int, -1)
    notSafe = state("QVariantList", [])
    # False while the same project is to open again (a reload, the simulated switch): no
    # "Leave anyway" then.
    canLeaveAnyway = state(bool, True)

    def __init__(
        self,
        context: AppContext,
        shell: Shell,
        settings: Settings,
        parent: QObject | None = None,
        authors: Authors | None = None,
    ) -> None:
        super().__init__(context, parent)
        self._shell = shell
        self._released = False
        # run control of the open project lives as long as the live instruments: made right after it
        # opens, closed before it closes.
        self.hub = RunHub(context, shell)
        if context.active_runs is _no_runs:
            context.active_runs = self.hub.active_runs
        self._typed = Typed()
        self._problems = Problems(lambda shown: self.assign(problems=shown))
        self._instruments = Listing(context, lambda: self.instruments)
        self._relay = _Relay(self._core_changed, self)
        self._notifier = _Notifier(self._relay)
        self._life = Life(
            context,
            shell,
            self.hub,
            self._problems,
            Ports(
                launch=self.launch,
                drop_launches=self.drop_launches,
                join_launches=self.join_launches,
                release_launches=self.release_launches,
                show=self.assign,
                refused=self.refusedProblem.emit,
                left=self.left.emit,
                leave_stuck=self.leaveStuck.emit,
                stuck_shown=self._stuck_shown,
                refresh=self._refresh,
                reset=self._reset,
                view=lambda: self._feed.view,
                learn=self._instruments.learn,
                notify=self._notifier.core_changed,
            ),
            self,
            authors=authors,
        )
        self._feed = Feed(
            context,
            self,
            self._life,
            self._typed,
            self._instruments,
            self._problems,
            self.assign,
        )
        self._calls = Calls(
            lambda: self._life.live,
            lambda: self._life.closing,
            self._problems.internal,
            self._refuse,
            self.done.emit,
            self._refresh,
        )
        shell.gate = self.request
        settings.report = self._refuse
        settings.reopen_refusal = self._life.reopen_refusal
        shell.projectChanged.connect(self._life.project_moved)
        shell.userChanged.connect(self._life.sync)
        settings.showSimulatedChanged.connect(self._life.sync)
        self._settings = settings
        self._authors = authors
        if authors is not None:
            authors.changed.connect(self._show_preparing)

    def _show_preparing(self) -> None:
        task, authors = self._life.task, self._authors
        if authors is None or task is None or task.kind != "open":
            return
        homes = [str(home) for home in list(task.waited)]
        shown = (authors.progress(h) for h in homes if authors.state(h) == "preparing")
        self.assign(openingProgress=next(shown, {}))

    # Where plugins are looked for (also folders that are not there yet), for the empty state.
    pluginFolders = Property(
        "QVariantList", lambda self: self._plugin_places(), constant=True
    )

    def _plugin_places(self) -> list[str]:
        places = [self._context.folders.settings / "plugins"]
        if self._context.app_root is not None:
            places.insert(0, self._context.app_root / "plugins")
        return [str(place) for place in places]

    def request(self, change: Callable[[], None], hold: bool = False) -> bool:
        """The gate of the project. True: a set of instruments is there, `change` is kept (it replaces any
        other) and made when the instruments have been left (zeroed, then closed); False: nothing is
        open and the caller makes the change itself. Asked while stuck, it tries the zero
        again. `hold`: no instruments open after it (a closing window) until the project moves."""
        return self._life.request(change, hold)

    @action("leave")
    def leave(self) -> None:
        """Leave the project: the outputs are zeroed, then the instruments are closed. Asked again
        while stuck (after `leaveStuck`), it tries the zero once more."""
        if not self._life.retry():
            self._shell.leaveProject()

    @action("leaveAnyway")
    def leaveAnyway(self) -> None:
        """While stuck, or while the outputs are on their way to zero: stop waiting, close the
        instruments (the core lets the instruments go; each driver makes its own last attempt at zero)
        and make the pending change. Without a way out on its way it does nothing, so a late
        second call cannot leave the project."""
        self._life.leave_anyway()

    @action("cancelLeave")
    def cancelLeave(self) -> None:
        """While stuck, or while the outputs are on their way to zero: drop the pending change
        and go back to the open instruments, as it was (a zero in progress goes on there). Once the
        instruments are closing it is too late: nothing happens."""
        self._life.cancel_leave()

    def attempt(self, method: str, *args: Any) -> Problem | None:
        """Call the live instruments (`"channels.bind_scope"`): None when it worked, else why not.
        Python side, for the connections bridge."""
        return self._calls.attempt(method, *args)

    def fitting(self, kind: str) -> list[Any]:
        """The channels that can play a role of `kind`, with the label each is wired to ([] with
        no instruments open). Python side, for the connections bridge."""
        live = self._life.live
        return [] if live is None else live.channels.fitting(kind)

    def channel_key(self, text: str) -> str:
        """`text` ("instrument:channel") with its instrument as the instruments name it now."""
        live = self._life.live
        return text if live is None else live.channels.channel_key(text)

    def kept_now(self) -> list[dict[str, str]]:
        """The channels a run left on, as `kept` shows them ([] with no instruments open)."""
        return list(self.kept)

    def way_out(self) -> bool:
        """A way out is under way: the instruments zero or closes, or a change waits for that.
        Nothing may start a run from here on (the run bridge and the queue ask)."""
        return bool(self.closing or self._life.pending is not None)

    @action("reload")
    def reload(self) -> None:
        """Read the plugin folders again: the instruments are reopened through the usual gate
        (outputs zeroed first). Nothing happens while a way out is waiting, the instruments close or a job
        (an open, say) is running: pressed twice, it reloads once.
        A run going or the queue on: refused `in-run`; runs waiting: `runs-waiting`."""
        self._life.reload()

    @action("now", result=float, nothing=0.0)
    def now(self) -> float:
        """The bridge's own clock, in monotonic seconds: what `instruments[i].since` is measured on."""
        return self._instruments.seconds()

    def shutdown(self, run_wait: float = RUN_WAIT) -> None:
        """Close the instruments and wait for it (the app is quitting); safe twice. A run that is going is
        ended first, for about `run_wait` seconds at most."""
        self._life.begin_shutdown()
        self.hub.shutdown(run_wait)
        self._feed.stop()
        self._life.shutdown()

    def release(self) -> None:
        """Cut the references this bridge keeps to itself, after `shutdown()`: the relay's callbacks, the
        task and the live instruments (the shell's `gate` and the settings' `report`, which point at this bridge,
        are cut by the app: see `Running.close()`). The bridge then dies when the last name of it goes, by
        reference counting, on the thread that calls this, instead of waiting for a cyclic collection on
        whichever thread runs it (a QObject with children must be deleted on the GUI thread)."""
        if self._released:
            return
        self._released = True
        self._relay.detach()
        self._life.release()
        self._feed.release()
        self._calls.release()
        self._instruments.release()
        self._problems.release()
        self.hub.release()
        if self._context.active_runs == self.hub.active_runs:
            self._context.active_runs = _no_runs
        # what is connected to this bridge's own slots goes too, and the parts keep no callback
        # into it: it dies by reference counting, and a slot called afterwards finds the parts
        # empty and does nothing
        for signal, slot in (
            (self._shell.projectChanged, self._life.project_moved),
            (self._shell.userChanged, self._life.sync),
            (self._settings.showSimulatedChanged, self._life.sync),
        ):
            try:
                signal.disconnect(slot)
            except RuntimeError, TypeError:
                pass

    def _core_changed(self, gen: int) -> None:
        self._feed.core_changed(gen)
        self._show_preparing()

    def _refresh(self) -> None:
        self._feed.refresh()

    def _reset(self) -> None:
        """Nothing shown any more: what QML holds goes back to empty."""
        self._typed.clear()
        self._instruments.clear()
        self._problems.clear()
        self._feed.reset()

    def _stuck_shown(self, entries: list[dict[str, Any]]) -> None:
        self.assign(notSafe=self._feed.not_safe(), stuck=bool(entries))

    def relabel(self) -> None:
        """The app's language changed: the view again, its texts in it."""
        self._refresh()

    @action("addInstrument", str, str, str)
    def addInstrument(self, name: str, driver: str, address: str) -> None:
        self._calls.act(
            "addInstrument", "connections.add_instrument", name, driver, address
        )

    @action("renameInstrument", str, str)
    def renameInstrument(self, name: str, newName: str) -> None:
        if self._calls.act(
            "renameInstrument", "connections.rename_instrument", name, newName
        ):
            self._instruments.renamed(name)  # it stays an alias

    @action("setAddress", str, str)
    def setAddress(self, name: str, address: str) -> None:
        self._calls.act("setAddress", "connections.set_address", name, address)

    @action("removeInstrument", str)
    def removeInstrument(self, name: str) -> None:
        self._calls.act("removeInstrument", "connections.remove_instrument", name)

    @action("connectInstrument", str)
    def connectInstrument(self, name: str) -> None:
        if not self._plugin_changing("connectInstrument", name):
            self._calls.act("connectInstrument", "connections.connect", name)

    @action("disconnectInstrument", str)
    def disconnectInstrument(self, name: str) -> None:
        self._calls.act("disconnectInstrument", "connections.disconnect", name)

    @action("connectAll")
    def connectAll(self) -> None:
        if not self._plugin_changing("connectAll"):
            self._calls.act("connectAll", "connections.connect", None)

    @action("disconnectAll")
    def disconnectAll(self) -> None:
        self._calls.act("disconnectAll", "connections.disconnect", None)

    @action("suggestName", str, result=str, nothing="")
    def suggestName(self, driver: str) -> str:
        """The first free name for an instrument of `driver`: smu1, smu2, ... or instrument1.

        Free means no instrument of this PC has it or has had it as an alias, those hidden
        because they are simulated included (read when the instruments opened).
        """
        return self._instruments.suggest(driver, self._feed.view)

    @action("search")
    def search(self) -> None:
        self._calls.act("search", "connections.search")

    @action("cancelSearch")
    def cancelSearch(self) -> None:
        self._calls.act("cancelSearch", "connections.cancel_search")

    @action("setChannelLabel", str, str, str)
    def setChannelLabel(self, instrument: str, channel: str, label: str) -> None:
        """Wire a channel ("" for the whole instrument) to a label; empty clears it."""
        self._calls.act(
            "setChannelLabel", "connections.set_wired_to", instrument, channel, label
        )

    @action("setChannelSwitch", str, str, str, bool)
    def setChannelSwitch(
        self, instrument: str, channel: str, switch: str, on: bool
    ) -> None:
        """Turn one of a channel's driver switches on or off; saved at once."""
        self._calls.act(
            "setChannelSwitch",
            "connections.set_switch",
            instrument,
            channel,
            switch,
            on,
        )

    @action("setChannelLimit", str, str, str, str, result=bool, nothing=False)
    def setChannelLimit(
        self, instrument: str, channel: str, limit: str, text: str
    ) -> bool:
        """Set one limit of a channel; empty clears it: whether it was taken. A refusal stays in the field (as
        `discardLimit` forgets it), not in the banner."""
        key = f"{instrument}:{channel}"
        failure = self._calls.attempt(
            "channels.set_channel_limit",
            instrument,
            channel or None,
            limit,
            in_shown_unit(text, self._shown_step(instrument, channel, limit)),
        )
        if failure is None:
            self._typed.discard_limit(key, limit)
            self.done.emit("setChannelLimit")
        else:
            self._typed.limit_refused(key, limit, text, failure)
        self._refresh()
        return failure is None

    def _shown_step(self, instrument: str, channel: str, limit: str) -> int:
        """The power of ten the limit's field is showing, from the view the screen has."""
        view = self._feed.view
        for item in view.instruments if view else ():
            if item.name == instrument:
                for name, limits in item.channel_limits:
                    for shown in limits if name == channel else ():
                        if shown.name == limit:
                            return si_step(shown.value, shown.default, shown.unit)
        return 0

    @action("warn", str)
    def warn(self, role: str) -> None:
        self._calls.act("warn", "channels.warn", role)

    @action("acceptNoLimits", str)
    def acceptNoLimits(self, role: str) -> None:
        self._calls.act("acceptNoLimits", "channels.accept", role)

    @action("cancelWarning", str)
    def cancelWarning(self, role: str) -> None:
        self._calls.act("cancelWarning", "channels.cancel_warning", role)

    def _plugin_changing(self, action: str, name: str | None = None) -> bool:
        """Refused: Settings is changing the plugin of the driver of `name` (None: of any)."""
        view = self._feed.view
        for item in view.instruments if view else ():
            plugin = str(item.driver).partition(":")[0]
            if name in (None, item.name) and self.hub.changing(plugin):
                self._refuse(action, Problem("plugin-changing", {"plugin": plugin}))
                return True
        return False

    def _refuse(self, name: str, problem: Problem) -> None:
        """A refusal of the core, told with the roles in the screen's words."""
        self.refusedProblem.emit(name, _told(problem, self._feed.view))

    @action("discardLimit", str, str)
    def discardLimit(self, role: str, limit: str) -> None:
        """Forget the text (and the refusal) a refused `setChannelLimit` left; asks the instruments nothing."""
        self._typed.discard_limit(role, limit)
        self._refresh()

    @action("setValue", str, str)
    def setValue(self, channel: str, text: str) -> None:
        """Walk a channel ("instrument:channel") to the value typed, under its limits. A
        refusal stays in the field (as `discardSet` forgets it), not in the banner."""
        failure = self._calls.attempt("walks.set", channel, text)
        if failure is None:
            self._typed.clear_set(channel)
            self.done.emit("setValue")
        else:
            self._typed.set_refused(channel, text, failure)
        self._refresh()

    @action("discardSet", str)
    def discardSet(self, channel: str) -> None:
        """Forget the text (and refusal) a refused `setValue` left; asks the instruments nothing."""
        self._typed.clear_set(channel)
        self._refresh()

    @action("stop", str)
    def stop(self, role: str) -> None:
        self._calls.act(
            "stop", "walks.stop", role, done=lambda: self._typed.clear_set(role)
        )

    @action("zero")
    def zero(self) -> None:
        """All outputs to zero. Once accepted the queue holds: nothing waiting for a temperature,
        or for the last run's end, drives them again before a person continues."""
        queue = self.hub.queue
        self._calls.act("zero", "zeroing.zero", done=queue and queue.stop)
