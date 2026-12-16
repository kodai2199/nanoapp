"""What the experiments' and instruments-list tests share: a plugin folder with its manifest, and
the live instruments' views as plain values."""

from __future__ import annotations

from pathlib import Path

from nanoapp_core.live.views import (
    InstrumentsView,
    Choice,
    InstrumentView,
    RoleView,
    SearchView,
    ZeroView,
)
from nanoapp_sdk.spec import FORMAT
from nanoapp_sdk.tooling import manifest


def declare(ref: str, name: str, roles, parameters=()) -> dict:
    return {
        "format": FORMAT,
        "entry": ref,
        "kind": "experiment",
        "name": name,
        "roles": [{"name": n, "kind": k} for n, k in roles],
        "columns": [{"name": "vg", "unit": "V"}, {"name": "ids", "unit": "A"}],
        "plots": [["vg", "ids"]],
        "in_name": [],
        "parameters": list(parameters),
    }


def make(root: Path, folder: str, blocks: list[dict], sync: bool = True) -> Path:
    path = root / folder
    path.mkdir(parents=True)
    entries = ", ".join(f'"{b["entry"]}"' for b in blocks)
    text = f'[project]\nname = "{folder}"\nversion = "2.0"\n\n'
    text += f"[tool.nanoapp]\nentries = [{entries}]\n"
    if sync:
        text += "\n" + manifest.render(blocks)
    (path / "pyproject.toml").write_text(text, encoding="utf-8")
    return path


def role(name="gate", kind="SourceMeter", channel="smu1:a", **kw) -> RoleView:
    fields = dict(
        name=name,
        kind=kind,
        needed_by=("Demo",),
        channel=channel,
        choices=(Choice("smu1:a", "smu1", "a", name),),
        missing=None,
        limits=(),
        limits_state="set",
        accepted=False,
        warning_remaining=None,
        readings=(),
        setting=None,
        can_set=True,
        cannot_set_why=None,
        walk=None,
        output=None,
    )
    fields.update(kw)
    fields.setdefault(
        "uses", (("", fields.get("role") or fields["name"], fields.get("index")),)
    )
    return RoleView(**fields)


def instrument(name="smu1", state="connected") -> InstrumentView:
    return InstrumentView(
        name, "drv", "Driver", "addr", False, state, None, None, ("a",), True, None
    )


def view(
    roles=None, instruments=None, zero=None, paused=False, lent=False
) -> InstrumentsView:
    return InstrumentsView(
        instruments=tuple(instruments if instruments is not None else [instrument()]),
        roles=tuple(roles if roles is not None else [role()]),
        ready=True,
        next="",
        waiting=(),
        search=SearchView(False),
        drivers=(),
        zero=zero or ZeroView("idle"),
        problems=(),
        paused=paused,
        lent=lent,
    )
