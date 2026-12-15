"""Tests name roles, the bench names channels: bind roles (for every experiment), and let
the bench's parts take a role's name for the channel it is bound to."""

import dataclasses
import functools
import inspect

_PARTS = ("channels", "connections", "loans", "walks", "zeroing")


def bind_roles(live, roles):
    """Bind `roles` (role -> "instrument:channel", or a list of them) for every experiment,
    then let `live`'s parts take the role names."""
    live.channels.bind_scope("", roles)
    channels = live.channels
    found = {}
    for role, value in roles.items():
        if isinstance(value, str):
            found[role] = channels.channel_key(value)
        else:  # a list role: `role[i]` names the i-th channel
            for place, text in enumerate(value):
                found[f"{role}[{place}]"] = channels.channel_key(text)
    names = getattr(live, "role_names", None)
    if names is None:  # the first time: the parts start taking names
        names = live.role_names = {}
        for part in _PARTS:
            _wrap(getattr(live, part), names)
    names.clear()
    names.update(found)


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
    """The view of the channel `name` is bound to, shown under the role's name."""
    key = live.role_names.get(name, name)
    (found,) = [r for r in view.roles if r.name == key]
    return dataclasses.replace(found, name=name, role=name)
