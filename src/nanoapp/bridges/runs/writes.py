"""The jobs of the Runs bridge that read or write run folders, and which folders they hold."""

from __future__ import annotations

from collections.abc import Callable, Collection
from pathlib import Path
from typing import Any

from nanoapp.bridges.base import one_line, refusal
from nanoapp.bridges.runs.common import _nothing


class Writes:
    """Owns which run folders the jobs in flight read or write (an export, notes, a trash),
    by launch key. It launches through `launch` and asks `launching(key)` whether one is
    still flying; a refusal goes through `refuse(action, code, detail)`."""

    def __init__(
        self,
        launch: Callable[..., None],
        launching: Callable[[str], bool],
        refuse: Callable[[str, str, str], None],
    ) -> None:
        self._launch = launch
        self._launching = launching
        self._refuse = refuse
        self._writing: dict[str, frozenset[Path]] = {}  # launch key -> folders it holds

    def launch(
        self,
        key: str,
        work: Callable[[], Any],
        done: Callable[[Any], None],
        failed: Callable[[BaseException], None],
        busy: Collection[Path] = (),
    ) -> None:
        """Launch, remembering the run folders it reads or writes while it flies."""
        self._writing[key] = frozenset(busy)
        self._launch(key, work, done, failed)

    def release(self) -> None:
        """Forget the folders held; the callbacks go into the bridge: let them go, or only
        a cyclic collection frees it."""
        self._writing = {}
        self._launch = self._refuse = _nothing
        self._launching = lambda key: False

    def keys(self, *prefixes: str) -> list[str]:
        """The keys of the jobs held that start with one of `prefixes`."""
        return [key for key in self._writing if key.startswith(prefixes)]

    def busy(self) -> set[Path]:
        """The run folders a job reads or writes now (an export, notes)."""
        self._writing = {
            key: paths for key, paths in self._writing.items() if self._launching(key)
        }
        return {path for paths in self._writing.values() for path in paths}

    def refuse_busy(self, action: str, paths: Collection[Path]) -> bool:
        """Refuse (`busy`) when a run in `paths` is being written."""
        busy = self.busy()
        for path in paths:
            if path in busy:
                self._refuse(action, "busy", str(path))
                return True
        return False

    def told(
        self, action: str, code: Callable[[BaseException], str] | None = None
    ) -> Callable[[BaseException], None]:
        """What a launch does with its error: `refused(action, code, sentence)`, the code from
        `code` or the kit's (a write's: not-writable, os-error, invalid, internal)."""

        def tell(error: BaseException) -> None:
            found = code(error) if code else refusal(error, (), action)[0]
            self._refuse(action, found, one_line(error))

        return tell
