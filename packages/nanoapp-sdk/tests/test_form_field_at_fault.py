"""M6.4 review fixes to ``_form``: the field at fault, every problem, kinds, endings."""

import hashlib

import pytest

from nanoapp_sdk import (
    File,
    Param,
    ParameterError,
    Role,
    Roles,
    Settings,
    experiment,
    kinds,
)
from nanoapp_sdk.declare.form import PluginError, build_form, collect_form, run_check


class DC(kinds.Kind):
    methods = ("set_level", "level")
    setting = ("level", "V", "set_level")
    level = "level"
    at_end = ("zero", "keep")


class Source(Settings):
    use: str = Param("fixed", choices=("fixed", "inner"))
    value: float = Param(0.0, unit="V", min=0, max=5, when=("use", "fixed"))


def make(check=None):
    @experiment(name="Rev", columns={"x": "V"}, check=check)
    def rev(
        run,
        gate: DC = Role(at_end=("keep", "zero")),
        sources: list[DC] = Roles(min=1, max=2, each=Source),
        x: float = Param(1.0, max=5),
        table: File = Param(suffixes=(".csv",), max_kb=5),
        trim: float = Param(0.0, max=1, when=("x", [2.0])),
    ):
        pass

    return rev.__nanoapp__


def pick(channel, kind="DC", **more):
    return {"channel": channel, "kind": kind, **more}


FILE = {"name": "a.csv", "data": "MQ==", "sha256": hashlib.sha256(b"1").hexdigest()}
ROLES = {"gate": pick("R:1"), "sources": [pick("R:2")]}


def fields(problems):
    return [p["field"] for p in problems]


def test_the_blame_goes_to_the_parameter_at_fault_not_to_the_first_key():
    spec = make()
    _form, problems = collect_form(spec, {"x": 2}, ROLES)  # the file is missing
    assert fields(problems) == ["table"]
    with pytest.raises(ParameterError) as caught:
        build_form(spec, {"x": 2}, ROLES)
    assert caught.value.field == "table"
    _form, problems = collect_form(spec, {"x": 9, "table": FILE, "zz": 1}, ROLES)
    assert fields(problems) == ["zz", "x"]


def test_a_hidden_parameter_is_not_checked_and_a_shown_one_is():
    spec = make()
    _form, problems = collect_form(spec, {"table": FILE, "trim": 99}, ROLES)
    assert problems == []  # trim shows only when x is 2.0
    _form, problems = collect_form(spec, {"table": FILE, "x": 2, "trim": 99}, ROLES)
    assert fields(problems) == ["trim"]


def test_every_parameter_and_role_problem_is_listed_in_order():
    spec = make()
    roles = {
        "gate": pick("R:1", kind="Other"),
        "sources": [pick("R:2", settings={"value": 9}), "junk", pick("R:3")],
        "ghost": None,
    }
    form, problems = collect_form(spec, {"x": 9}, roles)
    assert form is None
    assert fields(problems) == [
        "x",
        "table",
        "ghost",
        "gate",
        "sources",
        "sources[0].value",
        "sources[1]",
    ]


def test_with_only_role_problems_the_form_is_still_built_without_them():
    spec = make()
    roles = {"sources": [pick("R:2"), "junk"]}
    form, problems = collect_form(spec, {"table": FILE}, roles)
    assert fields(problems) == ["gate", "sources[1]"]
    assert form.gate is None and [p.field() for p in form.sources] == ["sources[0]"]


def test_a_pick_of_another_kind_is_a_problem_on_that_pick():
    spec = make()
    _form, problems = collect_form(
        spec, {"table": FILE}, {**ROLES, "gate": pick("R:1", kind="Voltmeter")}
    )
    assert fields(problems) == ["gate"]
    assert "Voltmeter" in problems[0]["message"] and "DC" in problems[0]["message"]


def test_a_pick_carries_its_ending_its_own_else_the_roles_first():
    spec = make()
    roles = {"gate": pick("R:1"), "sources": [pick("R:2", at_end="keep"), pick("R:3")]}
    form = build_form(spec, {"table": FILE}, roles)
    assert form.gate.at_end == "keep"  # the role's first ending
    assert [p.at_end for p in form.sources] == ["keep", "zero"]
    roles["gate"]["at_end"] = "zero"
    assert build_form(spec, {"table": FILE}, roles).gate.at_end == "zero"


def test_an_ending_the_role_does_not_allow_is_a_problem_on_the_pick():
    spec = make()
    roles = {"gate": pick("R:1", at_end="park"), "sources": [pick("R:2")]}
    _form, problems = collect_form(spec, {"table": FILE}, roles)
    assert fields(problems) == ["gate"] and "park" in problems[0]["message"]


@pytest.mark.parametrize("bad", [["a"], {"a": 1}, 5, None, ("t", 1)])
def test_a_field_that_is_not_text_is_the_unknown_field_error(bad):
    def check(form):
        return [(bad, "message")]

    spec = make(check)
    form = build_form(spec, {"table": FILE}, ROLES)
    with pytest.raises(PluginError) as caught:
        run_check(spec, form)
    assert "unknown field" in str(caught.value)
    assert caught.value.error.file.endswith("test_form_field_at_fault.py")
    assert caught.value.error.line == check.__code__.co_firstlineno
