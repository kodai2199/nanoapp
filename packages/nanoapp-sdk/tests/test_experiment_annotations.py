"""Annotations written as text, in unusual forms, and ones that cannot be read."""

from __future__ import annotations

import importlib.util
import sys
import typing
from typing import Optional, Union

import pytest

from nanoapp_sdk import DeclarationError, Roles, experiment, kinds
from nanoapp_sdk.kinds import SourceMeter

if typing.TYPE_CHECKING:
    from decimal import Decimal  # only for type checkers: not importable at run time


def declare(function):
    decl = experiment(name="A", columns={"x": ""})(function).__nanoapp__
    return [(role, decl.kinds[role.name]) for role in decl.spec.roles]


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

    shapes = [(role.name, role.shape, kind) for role, kind in declare(one)]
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

    assert declare(one)[0][0].shape == "optional"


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


@pytest.mark.skipif(
    sys.version_info < (3, 14), reason="annotations are evaluated late only from 3.14"
)
def test_a_name_only_under_type_checking_is_refused_without_the_future_import(tmp_path):
    source = (
        "from typing import TYPE_CHECKING\n"
        "from nanoapp_sdk import experiment\n"
        "if TYPE_CHECKING:\n"
        "    from decimal import Decimal\n"
        "\n"
        '@experiment(name="A", columns={"x": ""})\n'
        "def one(run, gate: Decimal):\n"
        "    pass\n"
    )
    path = tmp_path / "late_annotations.py"
    path.write_text(source)
    spec = importlib.util.spec_from_file_location("late_annotations", path)
    module = importlib.util.module_from_spec(spec)
    with pytest.raises(DeclarationError) as caught:
        spec.loader.exec_module(module)
    message = str(caught.value)
    assert message.startswith("late_annotations.py:7:")
    assert "'gate'" in message and "Decimal" in message
    assert "module level" in message and "NameError" not in message
