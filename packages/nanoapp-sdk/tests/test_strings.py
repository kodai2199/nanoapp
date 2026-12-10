"""H2b: translations live in one strings.toml per plugin; sync merges them into the manifest."""

import ast
import tomllib
from pathlib import Path

import pytest

from nanoapp_sdk.tooling import manifest, strings
from nanoapp_sdk.tooling.manifest import ManifestError

PYPROJECT = """\
[project]
name = "demo"
version = "0.1.0"

[tool.nanoapp]
entries = ["demo_plugin:measure", "demo_plugin:threshold"]
"""

CODE = """\
from nanoapp_sdk import Column, Group, Param, Plot, Role, Runs, analysis, experiment, kinds


@experiment(
    name="Gate sweep",
    columns={"vg": "V", "ids": Column("A", label={"en": "Current", "it": "Corrente"})},
    plots=[Plot("vg", "ids")],
)
def measure(
    run,
    gate: kinds.SourceMeter = Role(label="Gate", help="The gate"),
    vg_start: float = Param(0, unit="V", label="Gate from", help="Where it starts"),
    mode: str = Param("up", choices=["up", "down"], group="Sweep"),
    cycles: int = Param(1, group=Group("Advanced", folded=True)),
    plain: float = Param(1.0),
    kept: float = Param(1.0, label={"en": "Kept", "it": "Tenuto"}),
):
    run.emit(vg=0.0, ids=0.0)


@analysis(name="Threshold", columns={"vth": "V"})
def threshold(run, runs=Runs(vg="V")):
    pass
"""

STRINGS = """\
[it."demo_plugin:measure"]
name = "Scansione del gate"
columns.vg = "Vg it"
params.vg_start = { label = "Gate da", help = "Da dove parte" }
params.mode = { label = "Modo", choices.up = "Su", choices.down = "Giu" }
params.plain = "Semplice"
roles.gate = { label = "Il gate", help = "Il gate it" }
groups.Sweep = "Scansione"
groups.Advanced = "Avanzate"

[it."demo_plugin:threshold"]
name = "Soglia"

[de."demo_plugin:threshold"]
name = "Schwelle"
"""


def make(folder: Path, text: str | None = STRINGS) -> Path:
    (folder / "demo_plugin.py").write_text(CODE, encoding="utf-8")
    (folder / "pyproject.toml").write_text(PYPROJECT, encoding="utf-8")
    if text is not None:
        (folder / "strings.toml").write_text(text, encoding="utf-8")
    return folder


def block(folder: Path, entry: str = "demo_plugin:measure") -> dict:
    return next(b for b in manifest.declared_from_code(folder) if b["entry"] == entry)


def parameter(data: dict, name: str) -> dict:
    return next(p for p in data["parameters"] if p["name"] == name)


def test_the_table_is_merged_into_the_texts_the_manifest_carries(tmp_path):
    data = block(make(tmp_path))
    assert data["name"] == {"en": "Gate sweep", "it": "Scansione del gate"}
    start = parameter(data, "vg_start")
    assert start["label"] == {"en": "Gate from", "it": "Gate da"}
    assert start["help"] == {"en": "Where it starts", "it": "Da dove parte"}
    assert parameter(data, "plain")["label"] == {"en": "Plain", "it": "Semplice"}
    mode = parameter(data, "mode")
    assert mode["label"] == {"en": "Mode", "it": "Modo"}
    assert mode["choice_labels"] == {
        "up": {"en": "up", "it": "Su"},
        "down": {"en": "down", "it": "Giu"},
    }
    columns = {c["name"]: c["label"] for c in data["columns"]}
    assert columns["vg"] == {"en": "Vg", "it": "Vg it"}
    assert parameter(data, "mode")["group"] == {"en": "Sweep", "it": "Scansione"}
    cycles = parameter(data, "cycles")
    assert cycles["group"] == {"en": "Advanced", "it": "Avanzate"}
    assert cycles["folded"] is True
    gate = data["roles"][0]
    assert gate["label"] == {"en": "Gate", "it": "Il gate"}
    assert gate["help"] == {"en": "The gate", "it": "Il gate it"}


def test_more_than_one_language_and_an_untouched_declaration(tmp_path):
    make(tmp_path)
    other = block(tmp_path, "demo_plugin:threshold")
    assert other["name"] == {"en": "Threshold", "it": "Soglia", "de": "Schwelle"}


def test_without_a_table_the_manifest_is_what_the_code_says(tmp_path):
    make(tmp_path, None)
    data = block(tmp_path)
    assert data["name"] == "Gate sweep"
    assert parameter(data, "plain")["label"] == "Plain"


def test_sync_writes_the_merged_texts_and_check_follows_the_table(tmp_path):
    make(tmp_path)
    assert manifest.sync(tmp_path) is True
    written = tomllib.loads((tmp_path / "pyproject.toml").read_text("utf-8"))
    declared = written["tool"]["nanoapp"]["declared"]
    assert declared[0]["name"] == {"en": "Gate sweep", "it": "Scansione del gate"}
    assert manifest.check(tmp_path) == []
    (tmp_path / "strings.toml").write_text(
        STRINGS.replace("Scansione del gate", "Altro"), encoding="utf-8"
    )
    assert any("measure: name differs" in p for p in manifest.check(tmp_path))
    manifest.sync(tmp_path)
    assert manifest.check(tmp_path) == []


@pytest.mark.parametrize(
    ("table", "words"),
    [
        (
            '[it."demo_plugin:measur"]\nname = "x"\n',
            ["demo_plugin:measur", "demo_plugin:measure"],
        ),
        (
            '[it."demo_plugin:measure"]\nparams.vg_strat = "x"\n',
            ["vg_strat", "vg_start"],
        ),
        ('[it."demo_plugin:measure"]\ncolumns.idz = "x"\n', ["idz", "ids"]),
        ('[it."demo_plugin:measure"]\nroles.gat = "x"\n', ["gat", "gate"]),
        ('[it."demo_plugin:measure"]\ngroups.Sweap = "x"\n', ["Sweap", "Sweep"]),
        (
            '[it."demo_plugin:measure"]\nparams.mode = { choices.sideways = "x" }\n',
            ["sideways", "up"],
        ),
        ('[it."demo_plugin:measure"]\nparams.mode = { colour = "x" }\n', ["colour"]),
        ('[it."demo_plugin:measure"]\nnaem = "x"\n', ["naem", "name"]),
    ],
)
def test_a_key_that_names_nothing_declared_is_refused_with_the_nearest_name(
    tmp_path, table, words
):
    make(tmp_path, table)
    with pytest.raises(ManifestError) as caught:
        manifest.declared_from_code(tmp_path)
    for word in words:
        assert word in str(caught.value)
    assert any(
        "names nothing declared" in p or "not a key" in p
        for p in manifest.check(tmp_path)
    )


@pytest.mark.parametrize(
    "table",
    [
        '[en."demo_plugin:measure"]\nname = "Again"\n',
        '[it."demo_plugin:measure"]\nparams.kept = "Altro"\n',
        '[it."demo_plugin:measure"]\ncolumns.ids = "Altro"\n',
        '[en."demo_plugin:measure"]\nparams.vg_start = "Gate from"\n',
    ],
)
def test_the_same_text_given_inline_and_in_the_table_is_refused(tmp_path, table):
    make(tmp_path, table)
    with pytest.raises(
        ManifestError, match="both in the declaration and in strings.toml"
    ):
        manifest.declared_from_code(tmp_path)
    assert any("both in the declaration" in p for p in manifest.check(tmp_path))
    with pytest.raises(ManifestError):
        manifest.sync(tmp_path)


def test_the_default_language_may_be_given_in_the_table_when_the_code_has_none(
    tmp_path,
):
    make(tmp_path, '[en."demo_plugin:measure"]\nparams.plain = "Plain one"\n')
    assert parameter(block(tmp_path), "plain")["label"] == "Plain one"


def test_a_translation_with_no_text_to_translate_is_refused(tmp_path):
    make(tmp_path, '[it."demo_plugin:measure"]\nparams.plain = { help = "Aiuto" }\n')
    with pytest.raises(ManifestError, match="params.plain.help.*no 'en' text"):
        manifest.declared_from_code(tmp_path)


def test_a_text_that_is_not_text_is_refused(tmp_path):
    make(tmp_path, '[it."demo_plugin:measure"]\nparams.plain = 3\n')
    with pytest.raises(ManifestError, match="params.plain"):
        manifest.declared_from_code(tmp_path)


def test_a_table_that_is_not_toml_is_refused_with_its_file(tmp_path):
    make(tmp_path, "[it\n")
    with pytest.raises(ManifestError, match="strings.toml"):
        manifest.declared_from_code(tmp_path)


def test_the_module_parses_on_python_3_11():
    source = Path(strings.__file__).read_text(encoding="utf-8")
    ast.parse(source, feature_version=(3, 11))


@pytest.mark.parametrize(
    ("key", "words"),
    [
        ("IT", ["'IT'", "write 'it'"]),
        ("it_IT", ["'it_IT'", "write 'it'"]),
        ("it-IT", ["write 'it'"]),
        ("italiano", ["'italiano'", "two-letter lowercase code"]),
        ("e", ["two-letter"]),
    ],
)
def test_a_language_key_that_is_not_a_lowercase_code_is_refused(tmp_path, key, words):
    make(tmp_path, f'[{key}."demo_plugin:measure"]\nname = "Scansione"\n')
    with pytest.raises(ManifestError) as caught:
        manifest.declared_from_code(tmp_path)
    for word in words:
        assert word in str(caught.value)
    assert any("two-letter" in p or "write '" in p for p in manifest.check(tmp_path))


@pytest.mark.parametrize(
    ("table", "hint"),
    [
        (
            '[it."demo_plugin:measure"]\nname = "Scansione\nparams.plain = "x"\n',
            "closing quote",
        ),
        ('[it."demo_plugin:measure"\nname = "x"\n', "closing ']'"),
        ('[it."demo_plugin:measure"]\nname "x"\n', "needs '='"),
        ('[it."demo_plugin:measure"]\nname =\n', "between double quotes"),
    ],
)
def test_a_syntax_error_names_file_and_line_and_the_usual_slip(tmp_path, table, hint):
    make(tmp_path, table)
    with pytest.raises(ManifestError) as caught:
        manifest.declared_from_code(tmp_path)
    text = str(caught.value)
    assert "strings.toml:" in text and hint in text
    line = int(text.split("strings.toml:")[1].split(":")[0])
    assert line in (1, 2)
    assert "`" in text  # the line itself
    assert "(at line" not in text


def test_choices_on_a_parameter_without_choices_say_so(tmp_path):
    make(tmp_path, '[it."demo_plugin:measure"]\nparams.plain = { choices.a = "A" }\n')
    with pytest.raises(ManifestError) as caught:
        manifest.declared_from_code(tmp_path)
    assert "'plain' has no choices" in str(caught.value)
    assert "none" not in str(caught.value)
