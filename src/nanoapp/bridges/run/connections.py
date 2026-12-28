"""The connections bridge: the roles of the experiment the page has open, the channels that fit
each, and the one chosen.

`roles` is `[{name, kind, kindLabel, label, shape, choice, how, candidates}]`: `choice` is
`"instrument:channel"` or `""` (a list role: its saved channels joined by `, `), `how` says where
it came from (`saved`, `label`, `last` or `""`), and `candidates` is `[{channel, label, limits, atEnds}]`,
the channels that can play the role (`label` is what the channel is wired to, `limits` the
`{name: value}` it carries). `open(ref)` resolves the roles of the experiment and binds them
on the live instruments for the page, `choose(role, channel)` saves the choice (the project's
`connections.toml` and the user's last choice) and binds it, `close()` unbinds the page.
"""

from __future__ import annotations

import errno
import os
from collections.abc import Mapping
from typing import Any

from nanoapp_core import wiring
from nanoapp_core.errors import Refused
from nanoapp_core.problems import Problem
from nanoapp_core.wiring import Candidate
from PySide6.QtCore import QObject

from nanoapp_core.plotmodel import say
from nanoapp.bridges.base import Bridge, action, state
from nanoapp.bridges.context import AppContext, log
from nanoapp.bridges.experiments import _kind_label
from nanoapp.bridges.shell import Shell


class ExperimentConnections(Bridge):
    """Which channel plays each role of the open experiment, for the page that shows them."""

    roles = state("QVariantList", [])
    experiment = state(str, "")

    def __init__(
        self,
        context: AppContext,
        shell: Shell,
        instruments: Any,
        experiments: Any,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(context, parent)
        self._shell = shell
        self._instruments = instruments
        self._experiments = experiments
        self._choices: dict[str, wiring.Choice] = {}
        self._lists: dict[str, list[str]] = {}
        self._kept: set[str] = set()  # list roles whose channels the project saved
        self._decls: tuple[Any, ...] = ()
        self._labels: Mapping[str, Any] = {}
        self._scope = ""
        self._chosen: dict[str, list[str]] | None = None  # `chosen`, read once
        shell.projectChanged.connect(self.close)
        shell.userChanged.connect(self.close)
        instruments.instrumentsChanged.connect(self._show)
        experiments.offersChanged.connect(self._follow)

    # Python side, for the Run bridge.

    def rows(self) -> list[dict[str, Any]]:
        """One row per channel that fits a role of the open experiment (`role[i]` per place of a
        list), the chosen one first: the channels the form's picks are offered."""
        found = []
        for role in self.roles:
            names = [c for c in role["choice"].split(", ") if c]
            kept = role["name"] in self._kept
            chosen = set(names)
            names += [
                c["channel"] for c in role["candidates"] if c["channel"] not in names
            ]
            ends = {c["channel"]: c["atEnds"] for c in role["candidates"]}
            for place, channel in enumerate(names):
                listed = role["shape"] == "list"
                row = {
                    "name": f"{role['name']}[{place}]" if listed else role["name"],
                    "role": role["name"],
                    "channel": channel,
                    "kindLabel": role["kindLabel"],
                    "chosen": channel in chosen,
                    "atEnds": ends.get(channel, []),
                    "keepOnly": bool(ends.get(channel)) and "zero" not in ends[channel],
                }
                if channel not in ends:  # saved, and gone: never offered, never sent
                    row["missingCode"] = "not-on-instruments"
                if kept:  # a saved list: only its channels start picked
                    row["saved"] = channel in chosen
                found.append(row)
        return found

    def chosen(self) -> Mapping[str, list[str]]:
        """What the project saved for the open experiment: each role's channels, under the
        instruments' current names."""
        if self._chosen is None:
            current = self._instruments.channel_key
            self._chosen = {
                role: [current(c) for c in ([v] if isinstance(v, str) else v)]
                for role, v in self._saved().items()
            }
        return self._chosen

    def project_gone(self) -> Problem | None:
        """The problem of a project whose folder is no longer there (renamed elsewhere):
        nothing saved in it can be read."""
        user, project = self._shell.current_user(), self._shell.project
        if user is None or not project or (user.folder / project).is_dir():
            return None
        why = os.strerror(errno.ENOENT)
        return Problem("save-folder", {"project": project, "why": why})

    def forget_chosen(self) -> None:
        """Read the file again the next time."""
        self._chosen = None

    # QML.

    @action("open", str)
    def open(self, ref: str) -> None:
        """Resolve the roles of experiment `ref` and bind them on the instruments for the page."""
        self.close()
        offer = self._experiments.offer(ref)
        spec = self._experiments.spec(offer.ref) if offer is not None else None
        if offer is None or spec is None:
            return
        self._scope = offer.ref
        self._decls, self._labels = tuple(spec.roles), offer.kind_labels
        saved, current = self._saved(), self._instruments.channel_key
        kept = wiring.saved_lists(self._decls, current, saved)
        self._lists = {
            d.name: kept.get(d.name, []) for d in self._decls if d.shape == "list"
        }
        self._kept = set(kept)
        self._choices = wiring.resolve_picks(
            self._decls, self._instruments.fitting, current, saved, self._last()
        )
        self._bind()
        self.assign(experiment=ref)
        self._show()

    @action("choose", str, str)
    def choose(self, role: str, channel: str) -> None:
        """Choose `channel` ("instrument:channel"; "" for none) for `role`: saved for the project,
        remembered as the user's last choice and bound on the instruments. A list role takes channels
        joined by `, `."""
        decl = next((d for d in self._decls if d.name == role), None)
        user, project = self._shell.current_user(), self._shell.project
        if decl is None:
            raise Refused(Problem("not-found", {"name": role}))
        if user is None or not project:
            raise Refused(Problem("closed"))
        channels = [c.strip() for c in channel.split(",") if c.strip()]
        data, listed = self._context.data_folder, decl.shape == "list"
        # written first: a refused write is said, and nothing here reads as saved
        wiring.choose(
            data.connections_path(user, project),
            self._scope,
            role,
            channels if listed else channel or None,
        )
        self.forget_chosen()
        if listed:
            self._lists[role] = channels
            self._kept.add(role)
        else:
            self._choices[role] = wiring.Choice(
                channel or None, "saved" if channel else ""
            )
        self._bind()
        self._show()
        if channel and not listed:
            after = wiring.remember(user.settings, self._scope, role, channel)
            self._shell.adopt_user(data.save_settings(user, after))

    @action("close")
    def close(self) -> None:
        """The page is shut: what it chose is no longer bound, and nothing is shown."""
        scope, self._scope, self._decls = self._scope, "", ()
        self._choices, self._lists, self._kept = {}, {}, set()
        self.forget_chosen()
        if scope:
            self._instruments.attempt("channels.unbind_scope", scope)
        self.assign(roles=[], experiment="")

    # Inside.

    def _follow(self) -> None:
        """The open experiment's plugin was replaced, with other roles: resolve and bind them again."""
        offer = self._experiments.offer(self._scope) if self._scope else None
        spec = self._experiments.spec(offer.ref) if offer is not None else None
        if spec is None:
            return
        roles = [(d.name, d.kind, d.shape) for d in spec.roles]
        if roles != [(d.name, d.kind, d.shape) for d in self._decls]:
            self.open(self._scope)

    def _saved(self) -> Mapping[str, Any]:
        user, project = self._shell.current_user(), self._shell.project
        if user is None or not project:
            return {}
        try:
            path = self._context.data_folder.connections_path(user, project)
            return wiring.load_connections(path).get(self._scope, {})
        except (ValueError, OSError) as error:
            log.warning("Connections not read: %s", error)
            return {}

    def _last(self) -> Mapping[str, str]:
        user = self._shell.current_user()
        return user.settings.last_channels.get(self._scope, {}) if user else {}

    def _bind(self) -> None:
        """What the page chose is what the live instruments hold for it."""
        roles: dict[str, Any] = {n: c.channel for n, c in self._choices.items()}
        roles.update(self._lists)
        failure = self._instruments.attempt(
            "channels.bind_scope", self._scope, roles, self._decls
        )
        if failure is not None:
            raise Refused(failure)

    def _show(self) -> None:
        """The roles as QML reads them, with the limits the instruments carry now."""
        if not self._scope:
            return
        self.forget_chosen()
        language, current = self._context.language, self._instruments.channel_key
        limits = {i["name"]: i.get("limits", {}) for i in self._instruments.instruments}
        shown = []
        for decl in self._decls:
            candidates = [
                {
                    "channel": c.channel,
                    "label": c.wired_to,
                    "limits": _limits_of(limits, c),
                    "atEnds": list(c.at_end),
                }
                for c in self._instruments.fitting(decl.kind)
            ]
            if decl.shape == "list":
                held = self._lists.get(decl.name, ())
                choice, how = ", ".join(map(current, held)), "saved"
            else:
                picked = self._choices.get(decl.name, wiring.Choice())
                choice = current(picked.channel) if picked.channel else ""
                how = picked.how
            shown.append(
                {
                    "name": decl.name,
                    "kind": decl.kind,
                    "kindLabel": _kind_label(decl.kind, language, self._labels),
                    "label": say(decl.label, language) or decl.name,
                    "shape": decl.shape,
                    "choice": choice,
                    "how": how if choice else "",
                    "candidates": candidates,
                }
            )
        self.assign(roles=shown)

    def relabel(self) -> None:
        """The language changed: the role labels again."""
        self._show()


def _limits_of(
    limits: Mapping[str, Mapping[str, Mapping[str, float]]], found: Candidate
) -> dict[str, float]:
    """The limits `found` carries: its instrument's own, then its channel's."""
    name, _, channel = found.channel.partition(":")
    table = limits.get(name, {})
    return {**table.get("", {}), **(table.get(channel, {}) if channel else {})}
