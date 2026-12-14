"""F20: the public names of the SDK, written in ``public_names.txt`` and guarded here.

Adding or removing a public name must be done on purpose: change the code and the
file together, in the same commit.
"""

import dataclasses
import importlib
from pathlib import Path

import pytest

from nanoapp_sdk import testing

from nanoapp_sdk.runtime import engine as _engine

from nanoapp_sdk.runtime import run as _run

MODULES = [
    "nanoapp_sdk",
    "nanoapp_sdk.tooling.manifest",
    "nanoapp_sdk.declare.params",
    "nanoapp_sdk.manifest",
    "nanoapp_sdk.spec",
    "nanoapp_sdk.values",
    "nanoapp_sdk.file",
    "nanoapp_sdk.kinds",
    "nanoapp_sdk.testing",
]
NAMES_FILE = Path(__file__).resolve().parent.parent / "public_names.txt"


def public(cls):
    return {name for name in vars(cls) if not name.startswith("_")}


def names_in_code():
    names = set()
    for module in MODULES:
        names |= {f"{module}.{n}" for n in importlib.import_module(module).__all__}
    names |= {f"run.{n}" for n in public(_run.Run)}
    names |= {f"result.{f.name}" for f in dataclasses.fields(_engine.Result)}
    names |= {f"error.{f.name}" for f in dataclasses.fields(_engine.RunError)}
    names |= {f"handle.{n}" for n in public(testing._Handle)}
    return names


def names_in_file():
    lines = (line.split("#")[0].strip() for line in NAMES_FILE.read_text().split("\n"))
    return [line for line in lines if line]


def test_the_list_of_public_names_matches_the_code():
    in_code, in_file = names_in_code(), set(names_in_file())
    added, removed = sorted(in_code - in_file), sorted(in_file - in_code)
    assert not (added or removed), (
        "The public names of the SDK changed.\n"
        f"  added in the code, missing from public_names.txt: {added}\n"
        f"  removed from the code, still in public_names.txt: {removed}\n"
        "If this is on purpose, update packages/nanoapp-sdk/public_names.txt "
        "to match; if not, undo the change."
    )


def test_the_file_is_sorted_and_has_no_repeats():
    names = names_in_file()
    assert names == sorted(set(names))


@pytest.mark.parametrize("module", MODULES)
def test_all_is_sorted_and_every_name_in_it_exists(module):
    loaded = importlib.import_module(module)
    assert loaded.__all__ == sorted(loaded.__all__)
    missing = [name for name in loaded.__all__ if not hasattr(loaded, name)]
    assert missing == []
