"""The `experiment` and `driver` decorators and the manifests derived from them."""

import inspect
import typing
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Any

from .roles import Role

_TYPE_NAMES: dict[type, str] = {float: "float", int: "int", str: "str", bool: "bool"}


class Param:
    """Default value plus optional unit and bounds of an experiment parameter."""

    def __init__(
        self,
        default: Any,
        unit: str | None = None,
        min: float | None = None,
        max: float | None = None,
    ):
        self.default = default
        self.unit = unit
        self.min = min
        self.max = max


@dataclass
class ParamSpec:
    name: str
    type: type
    param: Param

    def coerce(self, value: Any) -> Any:
        """Check the type (ints are accepted for floats) and the bounds."""
        wanted = self.type
        if wanted is float and isinstance(value, int) and not isinstance(value, bool):
            value = float(value)
        if not isinstance(value, wanted) or (
            wanted is not bool and isinstance(value, bool)
        ):
            raise ValueError(
                f"{self.name}: expected {_TYPE_NAMES[wanted]}, got {value!r}"
            )
        if self.param.min is not None and value < self.param.min:
            raise ValueError(
                f"{self.name}: {value} is below the minimum {self.param.min}"
            )
        if self.param.max is not None and value > self.param.max:
            raise ValueError(
                f"{self.name}: {value} is above the maximum {self.param.max}"
            )
        return value


@dataclass
class ExperimentSpec:
    func: Callable
    name: str
    plots: list[list[str]]
    params: list[ParamSpec] = field(default_factory=list)
    roles: list[tuple[str, type[Role]]] = field(default_factory=list)

    def manifest(self) -> dict:
        return {
            "name": self.name,
            "kind": "experiment",
            "params": [
                {
                    "name": p.name,
                    "type": _TYPE_NAMES[p.type],
                    "unit": p.param.unit,
                    "default": p.coerce(p.param.default),
                    "min": p.param.min,
                    "max": p.param.max,
                }
                for p in self.params
            ],
            "roles": [{"name": n, "role": cls._role_name} for n, cls in self.roles],
            "plots": self.plots,
        }

    def resolve(self, given: dict | None) -> dict:
        """Defaults plus `given`, type-checked. Raises ValueError for unknown names or bad values."""
        given = dict(given or {})
        unknown = set(given) - {p.name for p in self.params}
        if unknown:
            raise ValueError(f"unknown parameter(s): {', '.join(sorted(unknown))}")
        return {
            p.name: p.coerce(given.get(p.name, p.param.default)) for p in self.params
        }


def _derive_spec(
    func: Callable, name: str, plots: Iterable[Iterable[str]]
) -> ExperimentSpec:
    try:
        hints = typing.get_type_hints(func)
    except Exception:
        hints = {}
    spec = ExperimentSpec(func, name, [list(pair) for pair in plots])
    parameters = list(inspect.signature(func).parameters.values())
    for parameter in parameters[1:]:  # the first one is `run`
        annotation = hints.get(parameter.name, parameter.annotation)
        if isinstance(annotation, type) and issubclass(annotation, Role):
            spec.roles.append((parameter.name, annotation))
        elif isinstance(parameter.default, Param):
            kind = (
                annotation
                if annotation in _TYPE_NAMES
                else type(parameter.default.default)
            )
            if kind not in _TYPE_NAMES:
                raise TypeError(
                    f"{func.__name__}: parameter {parameter.name!r} has no usable type"
                )
            spec.params.append(ParamSpec(parameter.name, kind, parameter.default))
        else:
            raise TypeError(
                f"{func.__name__}: parameter {parameter.name!r} needs a roles.* annotation "
                "or a Param default"
            )
    return spec


def experiment(
    name: str, plots: Iterable[Iterable[str]] = ()
) -> Callable[[Callable], Callable]:
    """Mark a plain function as an experiment. The function itself is returned unchanged."""

    def decorate(func: Callable) -> Callable:
        func.__nanoapp_experiment__ = _derive_spec(func, name, plots)  # type: ignore[attr-defined]
        return func

    return decorate


def get_spec(func: Callable) -> ExperimentSpec:
    spec = getattr(func, "__nanoapp_experiment__", None)
    if spec is None:
        raise TypeError(f"{func!r} is not decorated with @experiment")
    return spec


def driver(name: str, channels: Iterable[str]) -> Callable[[type], type]:
    """Class decorator for a role subclass: names the driver and lists its channels."""

    def decorate(cls: type) -> type:
        cls._sdk_driver = {"name": name, "channels": list(channels)}  # type: ignore[attr-defined]
        return cls

    return decorate


def driver_manifest(cls: type) -> dict:
    info = cls._sdk_driver  # type: ignore[attr-defined]
    role = next(c._role_name for c in cls.__mro__ if "_role_name" in c.__dict__)
    return {
        "name": info["name"],
        "kind": "driver",
        "role": role,
        "channels": info["channels"],
    }
