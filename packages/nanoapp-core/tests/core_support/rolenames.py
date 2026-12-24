"""Tests name roles, the instruments name channels: bind roles (for every experiment), and let
the instruments' parts take a role's name for the channel it is bound to."""

import dataclasses
import functools
import inspect

from nanoapp_core.live.views import RoleView

_PARTS = ("channels", "connections", "loans", "walks", "zeroing")


class _Names:
    """Role -> the key the instruments hold its channel under now (an instrument renamed
    since the bind is followed)."""

    def __init__(self, live):
        self.live = live
        self.texts = {}

    def __getitem__(self, name):
        return self.live.channels.channel_key(self.texts[name])

    def get(self, name, default=None):
        text = self.texts.get(name)
        if text is None:
            return default
        return self.live.channels.channel_key(text)


def declared_roles(live):
    """Every role the installed experiments declare, the first declaration of a name."""
    found = {}
    for plugin in live.connections.plugins:
        for entry in plugin.entries:
            if entry.kind == "experiment":
                for decl in entry.spec.roles:
                    found.setdefault(decl.name, decl)
    return found


def bind_roles(live, roles):
    """Bind `roles` (role -> "instrument:channel", or a list of them) for the experiment,
    and let `live`'s parts take role names."""
    declared = declared_roles(live)
    live.channels.bind_scope(
        "", {n: v for n, v in roles.items() if n in declared}, list(declared.values())
    )
    texts = {}
    for role, value in roles.items():
        if isinstance(value, str):
            texts[role] = value
        else:  # a list role: `role[i]` names the i-th channel
            for place, text in enumerate(value):
                texts[f"{role}[{place}]"] = text
    names = getattr(live, "role_names", None)
    if names is None:  # the first time: the parts start taking names
        names = live.role_names = _Names(live)
        for part in _PARTS:
            _wrap(getattr(live, part), names)
    names.texts = texts


def _wrap(part, names):
    for name, method in inspect.getmembers(part, inspect.ismethod):
        if name.startswith("_"):
            continue
        wanted = [
            p.name
            for p in inspect.signature(method).parameters.values()
            if p.name in ("role", "roles")
        ]
        if not wanted:
            continue
        setattr(part, name, _taking_names(method, wanted, names))


def _taking_names(method, wanted, names):
    signature = inspect.signature(method)

    def named(value):
        if isinstance(value, str):
            return names.get(value, value)
        if isinstance(value, (list, tuple)):
            return [names.get(v, v) if isinstance(v, str) else v for v in value]
        return value

    @functools.wraps(method)
    def call(*args, **kwargs):
        bound = signature.bind(*args, **kwargs)
        for key in wanted:
            if key in bound.arguments:
                bound.arguments[key] = named(bound.arguments[key])
        return method(*bound.args, **bound.kwargs)

    return call


def role_view(live, view, name):
    """The view of the channel `name` is bound to, shown under the role's name; a role
    bound to nothing shows as an empty row."""
    key = live.role_names.get(name, name)
    found = [r for r in view.roles if r.name == key]
    if not found:
        return RoleView(
            name,
            "",
            None,
            (),
            None,
            (),
            "none",
            False,
            None,
            (),
            None,
            False,
            None,
            None,
            role=name,
        )
    return dataclasses.replace(found[0], name=name, role=name)
