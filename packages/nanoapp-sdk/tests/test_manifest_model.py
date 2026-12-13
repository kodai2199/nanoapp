"""The manifest model: what is written is what is read, field for field."""

from pathlib import Path

import pytest

from nanoapp_sdk import kinds

from nanoapp_sdk.tooling import manifest
from nanoapp_sdk.tooling.manifest_model import (
    DriverSpec,
    KindSpec,
    ManifestError,
    spec_from_data,
)

ROOT = Path(__file__).resolve().parents[3]
PLUGINS = sorted(
    folder
    for where in ("plugins", "packages/nanoapp-core/tests/plugins")
    for folder in (ROOT / where).iterdir()
    if (folder / "pyproject.toml").is_file()
)


@pytest.mark.parametrize("folder", PLUGINS, ids=lambda folder: folder.name)
def test_a_generated_manifest_reads_into_specs_that_write_it_back(folder):
    written = manifest._read(folder)["declared"]
    found = manifest.Manifest.read(folder)
    assert [spec.to_data() for spec in found.specs] == written
    assert [spec_from_data(spec.to_data()) for spec in found.specs] == list(found.specs)


def test_a_kind_declared_in_code_reads_back_from_its_data():
    spec = kinds.SourceMeter.spec()
    assert KindSpec.from_data(spec.to_data()) == spec
    assert spec.to_data() == kinds.SourceMeter.describe()
    assert spec.zeroable and spec.limit_pairs[0][0] == "max_voltage"


def _driver_block(**keys):
    block = {
        "entry": "m:D",
        "kind": "driver",
        "format": 2,
        "name": "D",
        "kinds": [
            KindSpec("Meter", methods=("read",)).to_data(),
            KindSpec("Other", methods=("go",)).to_data(),
        ],
        "channels": [{"name": "a", "kinds": ["Meter"]}],
    }
    return {**block, **keys}


def test_a_driver_says_which_channel_plays_which_kind():
    driver = DriverSpec.from_data(_driver_block())
    assert driver.offered("a") == ("Meter",)
    assert driver.offered() == ("Meter", "Other")
    assert driver.plays("a", "Meter", ["read"]) is None
    assert driver.plays("a", "Other", ()).code == "wrong-kind"
    assert driver.plays("z", "Meter", ()).code == "unknown-channel"
    assert driver.plays("a", "Meter", ["read", "zap"]).facts["lacking"] == ["zap"]


@pytest.mark.parametrize(
    ("block", "words"),
    [
        ({"entry": "m:x", "kind": "toaster", "format": 2, "name": "x"}, "toaster"),
        (
            {"entry": "m:x", "kind": "experiment", "format": 1, "name": "x"},
            "out of date",
        ),
        (
            {
                "entry": "m:x",
                "kind": "experiment",
                "format": 2,
                "name": "x",
                "roles": [{"name": "s[0]", "kind": "K"}],
            },
            "must not have",
        ),
        (
            _driver_block(entry="m:x", channels=[{"name": "a", "kinds": ["Gone"]}]),
            "not among kinds",
        ),
        ({"entry": "m:x", "kind": "analysis", "format": 2, "name": "x"}, "runs"),
    ],
)
def test_a_damaged_block_is_refused_naming_the_entry_and_the_field(block, words):
    with pytest.raises(ManifestError, match=r"m:x: .*" + words):
        spec_from_data(block)
