"""A hand-edited manifest fails with a ManifestError naming the place, never a KeyError."""

import copy
from dataclasses import fields

import pytest
from nanoapp_sdk.spec import FORMAT

from nanoapp_sdk import spec
from nanoapp_sdk.spec import ManifestError, spec_from_data

PARAMETER = {
    "name": "p",
    "type": "float",
    "unit": "V",
    "default": 1.0,
    "min": 0.0,
    "choices": [1.0, 2.0],
    "label": {"en": "P"},
    "when": {"name": "q", "values": [True]},
}
KIND = {
    "name": "dc",
    "methods": ["set_level"],
    "limits": ["max"],
    "limit_units": {"max": "V"},
    "readings": [["voltage", "V", "read"]],
    "setting": ["level", "V", "set_level"],
    "zero": 0.0,
    "at_end": ["zero"],
    "by_methods": True,
}
BLOCKS = [
    {
        "entry": "m:E",
        "kind": "experiment",
        "format": FORMAT,
        "name": "E",
        "roles": [
            {
                "name": "s",
                "kind": "dc",
                "methods": ["set_level"],
                "shape": "list",
                "min": 1,
                "max": 3,
                "at_end": ["keep"],
                "settings": [PARAMETER],
            }
        ],
        "columns": [{"name": "x", "unit": "V", "label": "X"}],
        "plots": [["x", "x"], {"x": "x", "y": "x"}],
        "layout": True,
        "in_name": ["p"],
        "parameters": [PARAMETER],
    },
    {
        "entry": "m:D",
        "kind": "driver",
        "format": FORMAT,
        "name": "D",
        "kinds": [KIND],
        "channels": [{"name": "a", "kinds": ["dc"]}],
        "simulated": True,
    },
    {
        "entry": "m:A",
        "kind": "analysis",
        "format": FORMAT,
        "name": "A",
        "runs": {
            "argument": "runs",
            "min": 1,
            "columns": {"x": "V", "y": {"unit": "A", "optional": True}},
        },
        "columns": [{"name": "x", "unit": "V"}],
        "plots": [],
        "parameters": [PARAMETER],
    },
]
JUNK = [None, 3, -1, 2.5, "x", True, [], {}, [1], [[]], {"a": 1}, ["x", "y", "z"]]


def _damaged(node, path=()):
    """Every copy of `node` with one value (at any depth) swapped for junk, or dropped."""
    if isinstance(node, dict):
        for key, value in node.items():
            without = copy.deepcopy(node)
            del without[key]
            yield without
            for junk in JUNK:
                yield {**copy.deepcopy(node), key: junk}
            for inner in _damaged(value):
                yield {**copy.deepcopy(node), key: inner}
    elif isinstance(node, list):
        for index, value in enumerate(node):
            for inner in _damaged(value):
                yield [
                    *copy.deepcopy(node[:index]),
                    inner,
                    *copy.deepcopy(node[index + 1 :]),
                ]


@pytest.mark.parametrize("block", BLOCKS, ids=lambda block: block["kind"])
def test_the_undamaged_blocks_are_read(block):
    assert spec_from_data(block).to_data() == block


@pytest.mark.parametrize("block", BLOCKS, ids=lambda block: block["kind"])
def test_a_damaged_block_is_a_manifest_error_or_still_a_block(block):
    for damaged in _damaged(block):
        try:
            spec_from_data(damaged)
        except ManifestError:
            pass


@pytest.mark.parametrize(
    "cls",
    [
        spec.ParamSpec,
        spec.When,
        spec.KindSpec,
        spec.ChannelSpec,
        spec.DriverSpec,
        spec.RoleSpec,
        spec.ColumnSpec,
        spec.ExperimentSpec,
        spec.AnalysisSpec,
    ],
)
def test_every_field_of_a_spec_has_a_reader_and_no_reader_is_left_over(cls):
    assert set(cls._readers) == {item.name for item in fields(cls)}
