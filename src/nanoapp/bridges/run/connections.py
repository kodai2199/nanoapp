"""The connections bridge: the roles of the experiment the page has open, the channels that fit
each, and the one it is wired to.

`roles` is `[{name, kind, label, shape, choice, how, candidates}]`: `choice` is `"instrument:channel"`
or `""`, `how` says where it came from (`saved`, `label`, `last` or `""`), `candidates` are the
fitting channels `[{channel, label, limits}]` (`limits` is `{name: value}` the channel carries).
`olderRolesNote` is true once for a project that still holds a bench file of an older NanoApp.
`open(experiment)` resolves the roles and binds them for the page, `choose(role, channel)` saves
the choice (project and user) and binds it, `close()` unbinds the page.
"""

from __future__ import annotations

from typing import Any

from nanoapp_core import wiring
from nanoapp_core.bench import OLD_BENCH_FILE_NAME  # noqa: F401  (named in the docstring of the core)

from nanoapp.bridges.base import Bridge, action, state
from nanoapp.bridges.context import AppContext
from nanoapp.bridges.shell import Shell
