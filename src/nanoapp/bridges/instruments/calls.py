"""The calls of the slots to the live instruments, and how a refusal or a failure becomes `refused`."""

from __future__ import annotations

from collections.abc import Callable
from operator import attrgetter
from typing import Any

from nanoapp_core.errors import Refused
from nanoapp_core.problems import Problem

from nanoapp.bridges.base import reason
from nanoapp.bridges.instruments.relay import _nothing
from nanoapp.bridges.context import log


class Calls:
    """Holds no state: it calls the live instruments `live()` gives (none, or one being left, is the
    refusal "closed"), tells `refused` or `done`, and shows the instruments again through `refresh`."""

    def __init__(
        self,
        live: Callable[[], Any],
        closing: Callable[[], bool],
        internal: Callable[[str, BaseException], None],
        refused: Callable[[str, Problem], None],
        done: Callable[[str], None],
        refresh: Callable[[], None],
    ) -> None:
        self._live = live
        self._closing = closing
        self._internal = internal
        self._refused = refused
        self._done = done
        self._refresh = refresh

    def attempt(self, method: str, *args: Any) -> Problem | None:
        """Call the core (`method` is the part's and the method's name, "channels.bind"); None when
        it worked, else the problem of why not."""
        live = self._live()
        action = method.rpartition(".")[2]
        if live is None or self._closing():
            return Problem("closed")
        try:
            attrgetter(method)(live)(*args)
        except Refused as error:
            return error.problem or Problem("error", {"detail": str(error)})
        except OSError as error:
            log.warning("Instruments %s failed: %s", action, error, exc_info=error)
            return Problem("os-error", {"reason": reason(error)})
        except (
            Exception
        ) as error:  # the field says it in place (`setLimit`): not the action's guard
            self._internal(action, error)
            return Problem("internal", {"detail": f"{type(error).__name__}: {error}"})
        return None

    def act(
        self,
        name: str,
        method: str,
        *args: Any,
        done: Callable[[], None] | None = None,
    ) -> bool:
        """Call the core for a slot; a refusal is `refused`. True when it worked."""
        failure = self.attempt(method, *args)
        if failure is not None:
            self._refused(name, failure)
        else:
            if done is not None:
                done()
            self._done(name)
        self._refresh()
        return failure is None

    def release(self) -> None:
        """Cut the callbacks into the bridge: nothing is live any more, so every call is `closed`."""
        self._live = self._closing = self._internal = _nothing
        self._refused = self._done = self._refresh = _nothing
