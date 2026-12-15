"""What uv says while it builds an environment, read as progress; and when it says the network failed.

uv writes these lines on stderr even without a terminal (checked with uv 0.13):
``Downloading numpy (12.3MiB)``, `` Downloaded numpy``, ``Resolved 8 packages in 5ms``,
``Prepared 7 packages in 1.2s``, ``Installed 7 packages in 9ms``; a Python it fetches is
``Downloading cpython-3.14.6-linux-x86_64-gnu (download)`` (as uv documents it; the size, when
there is one, is in a second pair of brackets). Any other line is ignored. No Qt here.
"""

import re
from dataclasses import dataclass

_SIZE = r"\d+(?:\.\d+)? ?[KMGT]?i?B"
_PYTHON = re.compile(
    r"Downloading ((?:cpython|pypy|graalpy)\S*)(?: \(download\))?(?: \(("
    + _SIZE
    + r")\))?$"
)
_PACKAGE = re.compile(r"Downloading (\S+) \((" + _SIZE + r")\)$")
_DOWNLOADED = re.compile(r"Downloaded (\S+)$")
_RESOLVED = re.compile(r"Resolved (\d+) packages?\b")
_PREPARED = re.compile(r"Prepared (\d+) packages?\b")


@dataclass(frozen=True)
class Progress:
    """One step of a build. `step` is "resolving" (the build began), "fetching" (resolved, about to
    fetch what is missing), "python" (uv fetches a Python: `name`, `size`), "downloading" (`name`, `size`
    of the package newest in flight, `done` of `total` announced so far), "installing" (`done`: packages
    prepared) or "installed"."""

    step: str
    name: str = ""
    size: str = ""
    done: int = 0
    total: int = 0

    @property
    def fraction(self) -> float:
        """How far the step is, 0 to 1; -1 when it cannot be told."""
        if self.step == "downloading" and self.total:
            return self.done / self.total
        return -1.0


class UvProgress:
    """Reads uv's lines one at a time; `feed` gives the event a line means, or None."""

    def __init__(self) -> None:
        self._flight: dict[str, str] = {}  # package -> size, in the order uv began them
        self._announced = 0
        self._done = 0

    def feed(self, line: str) -> Progress | None:
        text = line.strip()
        if python := _PYTHON.match(text):
            return Progress("python", python.group(1), python.group(2) or "")
        if package := _PACKAGE.match(text):
            name, size = package.groups()
            self._flight[name] = size
            self._announced += 1
            return self._downloading()
        if (finished := _DOWNLOADED.match(text)) and finished.group(1) in self._flight:
            del self._flight[finished.group(1)]
            self._done += 1
            return self._downloading()
        if _RESOLVED.match(text):
            return Progress("fetching")
        if prepared := _PREPARED.match(text):
            return Progress("installing", done=int(prepared.group(1)))
        if text.startswith("Installed "):
            return Progress("installed")
        return None

    def _downloading(self) -> Progress:
        name, size = next(reversed(self._flight.items()), ("", ""))
        return Progress("downloading", name, size, self._done, self._announced)


# What uv's words say of the network, lower case; the first group that matches names the cause.
_NETWORK = (
    (
        "network-timeout",
        ("timed out", "timeout", "deadline has elapsed"),
    ),
    (
        "no-connection",
        (
            "dns error",
            "failed to lookup",
            "name resolution",
            "name or service not known",
            "nodename nor servname",
            "connection refused",
            "connection reset",
            "network is unreachable",
            "tcp connect error",
            "client error (connect)",
            "error sending request",
        ),
    ),
)


def network_cause(text: str) -> str:
    """ "network-timeout" or "no-connection" when uv's `text` says the network failed, else ""."""
    low = text.lower()
    for cause, marks in _NETWORK:
        if any(mark in low for mark in marks):
            return cause
    return ""
