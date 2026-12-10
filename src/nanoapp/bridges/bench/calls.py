"""The calls of the slots to the live bench, and how a refusal or a failure becomes `refused`."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from nanoapp_core.errors import BenchRefused

from nanoapp.bridges.base import reason
from nanoapp.bridges.bench.relay import _nothing
from nanoapp.bridges.bench.words import _detail, _kept_parts
from nanoapp.bridges.context import log


class Calls:
    """Holds no state: it calls the live bench `live()` gives (none, or one being left, is the
    refusal "closed"), tells `refused` or `done`, and shows the bench again through `refresh`."""

    def __init__(
        self,
        live: Callable[[], Any],
        closing: Callable[[], bool],
        internal: Callable[[str, BaseException], None],
        refused: Callable[[str, str, str], None],
        done: Callable[[str], None],
        refresh: Callable[[], None],
    ) -> None:
        self._live = live
        self._closing = closing
        self._internal = internal
        self._refused = refused
        self._done = done
        self._refresh = refresh

    def attempt(self, method: str, *args: Any) -> tuple[str, str] | None:
        """Call the core; None when it worked, else ``(code, detail)`` of why not (the detail
        is text; for `kept` JSON, a list: see `_kept_parts`)."""
        live = self._live()
        if live is None or self._closing():
            return "closed", ""
        try:
            getattr(live, method)(*args)
        except BenchRefused as error:
            if error.code == "kept":
                detail = error.detail
                parts = (
                    _kept_parts(detail)
                    if isinstance(detail, (tuple, list))
                    else [_detail(detail)]
                )
                return error.code, json.dumps(parts)
            return error.code, _detail(error.detail)
        except OSError as error:
            log.warning("Bench %s failed: %s", method, error, exc_info=error)
            return "os-error", reason(error)
        except (
            Exception
        ) as error:  # the field says it in place (`setLimit`): not the action's guard
            self._internal(method, error)
            return "internal", f"{type(error).__name__}: {error}"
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
            self._refused(name, *failure)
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
