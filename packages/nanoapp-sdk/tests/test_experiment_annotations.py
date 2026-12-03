"""Annotations written as text, in unusual forms, and ones that cannot be read."""

from __future__ import annotations

import typing
from typing import Optional, Union

import pytest

from nanoapp_sdk import DeclarationError, Roles, experiment, kinds
from nanoapp_sdk.kinds import SourceMeter

if typing.TYPE_CHECKING:
    from decimal import Decimal  # only for type checkers: not importable at run time


def declare(function):
    return experiment(name="A", columns={"x": ""})(function).__nanoapp__.roles


def refused(function):
    with pytest.raises(DeclarationError) as caught:
        declare(function)
    return str(caught.value)


def test_future_annotations_resolve_to_the_right_shapes():
    def one(
        run,
        a: SourceMeter,
        b: kinds.SourceMeter | None = None,
        c: None | kinds.SourceMeter = None,
        d: Union[SourceMeter, None] = None,
        e: Optional[SourceMeter] = None,
        f: list[SourceMeter] = Roles(max=2),
        g: typing.List[SourceMeter] = Roles(max=2),
    ):
        pass

    shapes = [(role.name, role.shape, role.kind) for role in declare(one)]
    assert shapes == [
        ("a", "one", SourceMeter),
        ("b", "optional", SourceMeter),
        ("c", "optional", SourceMeter),
        ("d", "optional", SourceMeter),
        ("e", "optional", SourceMeter),
        ("f", "list", SourceMeter),
        ("g", "list", SourceMeter),
    ]


def test_a_forward_reference_inside_optional_resolves_when_the_name_is_known():
    def one(run, a: Optional["SourceMeter"] = None):
        pass

    assert declare(one)[0].shape == "optional"


def test_a_name_only_under_type_checking_is_refused_with_file_line_and_argument():
    def one(run, gate: Decimal):
        pass

    message = refused(one)
    assert message.startswith("test_experiment_annotations.py:")
    assert "'gate'" in message and "Decimal" in message
    assert "module level" in message and "NameError" not in message


def test_a_name_defined_in_a_function_is_refused_the_same_way():
    class Local(kinds.Kind):
        methods = ("read",)

    def one(run, ok: SourceMeter, meter: Local):
        pass

    message = refused(one)
    assert "'meter'" in message and "Local" in message and "module level" in message


def test_an_unresolved_forward_reference_inside_optional_is_refused():
    def one(run, meter: Optional["Nope"] = None):  # noqa: F821
        pass

    message = refused(one)
    assert message.startswith("test_experiment_annotations.py:")
    assert "'meter'" in message and "Nope" in message and "module level" in message
    assert "ForwardRef" not in message
