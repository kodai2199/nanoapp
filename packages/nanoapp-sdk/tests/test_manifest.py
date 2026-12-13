"""F12, F13, F14: the manifest is read without the plugin, written by sync, guarded by check."""

import sys
import tomllib

import pytest

from nanoapp_sdk import ParameterError, kinds

from nanoapp_sdk.manifest import read_table
from nanoapp_sdk.tooling import manifest
from nanoapp_sdk.tooling.manifest import BEGIN, END
from nanoapp_sdk.spec import ParamSpec, ManifestError
from nanoapp_sdk.values import fill_values

AUTHOR_PART = """\
[project]
name = "transfer-curve"
version = "0.1.0"
requires-python = ">=3.11"
dependencies = ["nanoapp-sdk"]

[tool.nanoapp]
entries = ["transfer_curve:transfer_curve"]
"""

CODE = """\
from nanoapp_sdk import Param, experiment, kinds


@experiment(
    name="Transfer curve",
    columns={"vg": "V", "vds": "V", "ids": "A"},
    plots=[("vg", "ids")],
)
def transfer_curve(
    run,
    gate: kinds.SourceMeter,
    drain: kinds.SourceMeter,
    vds: float = Param(0.1, unit="V", min=-1, max=1),
    vg_start: float = Param(-20, unit="V"),
    vg_stop: float = Param(20, unit="V"),
    step: float = Param(0.5, unit="V", min=0.001),
    settle: float = Param(0.02, unit="s", min=0),
):
    pass
"""

SOURCE_METER_METHODS = ["set_voltage", "measure_voltage", "measure_current"]
DECLARED = {
    "entry": "transfer_curve:transfer_curve",
    "kind": "experiment",
    "format": 2,
    "name": "Transfer curve",
    "roles": [
        {"name": "gate", "kind": "SourceMeter", "methods": SOURCE_METER_METHODS},
        {"name": "drain", "kind": "SourceMeter", "methods": SOURCE_METER_METHODS},
    ],
    "columns": [
        {"name": "vg", "unit": "V", "label": "Vg"},
        {"name": "vds", "unit": "V", "label": "Vds"},
        {"name": "ids", "unit": "A", "label": "Ids"},
    ],
    "plots": [["vg", "ids"]],
    "parameters": [
        {
            "name": "vds",
            "type": "float",
            "unit": "V",
            "default": 0.1,
            "min": -1.0,
            "max": 1.0,
            "label": "Vds",
        },
        {
            "name": "vg_start",
            "type": "float",
            "unit": "V",
            "default": -20.0,
            "label": "Vg start",
        },
        {
            "name": "vg_stop",
            "type": "float",
            "unit": "V",
            "default": 20.0,
            "label": "Vg stop",
        },
        {
            "name": "step",
            "type": "float",
            "unit": "V",
            "default": 0.5,
            "min": 0.001,
            "label": "Step",
        },
        {
            "name": "settle",
            "type": "float",
            "unit": "s",
            "default": 0.02,
            "min": 0.0,
            "label": "Settle",
        },
    ],
}


def plugin(tmp_path, toml=AUTHOR_PART, code=CODE, module="transfer_curve"):
    (tmp_path / "pyproject.toml").write_text(toml, encoding="utf-8", newline="\n")
    (tmp_path / f"{module}.py").write_text(code, encoding="utf-8", newline="\n")
    return tmp_path


def toml_bytes(folder):
    return (folder / "pyproject.toml").read_bytes()


# --- reading ---------------------------------------------------------------------------


def test_read_gives_plain_data_with_the_defaults_filled_in(tmp_path):
    data = read_table(plugin(tmp_path))
    assert data == {
        "name": "transfer-curve",
        "version": "0.1.0",
        "entries": ["transfer_curve:transfer_curve"],
        "systems": ["windows", "linux", "macos"],
        "requires": [],
        "declared": [],
    }


def test_read_never_imports_the_plugin(tmp_path):
    folder = plugin(tmp_path, code="raise RuntimeError('the plugin was imported')\n")
    read_table(folder)
    assert "transfer_curve" not in sys.modules


def test_read_accepts_systems_and_requires(tmp_path):
    toml = AUTHOR_PART + (
        'systems = ["windows", "linux"]\n\n'
        "[[tool.nanoapp.requires]]\n"
        'name = "A VISA library"\nwhy = "talks to the instrument over GPIB"\nurl = "https://example.org/visa"\n'
    )
    data = read_table(plugin(tmp_path, toml=toml))
    assert data["systems"] == ["windows", "linux"]
    assert data["requires"] == [
        {
            "name": "A VISA library",
            "why": "talks to the instrument over GPIB",
            "url": "https://example.org/visa",
        }
    ]


@pytest.mark.parametrize(
    ("toml", "word"),
    [
        ('[project]\nname = "x"\nversion = "1"\n', "tool.nanoapp"),
        ('[project]\nname = "x"\nversion = "1"\n[tool.nanoapp]\n', "entries"),
        (
            '[project]\nname = "x"\nversion = "1"\n[tool.nanoapp]\nentries = []\n',
            "entries",
        ),
        (
            '[project]\nname = "x"\nversion = "1"\n[tool.nanoapp]\nentries = ["nocolon"]\n',
            "nocolon",
        ),
        (AUTHOR_PART + 'systems = ["windows", "amiga"]\n', "amiga"),
        (AUTHOR_PART + 'sistems = ["windows"]\n', "sistems"),
        (AUTHOR_PART + '[[tool.nanoapp.requires]]\nwhy = "no name"\n', "name"),
        (AUTHOR_PART + '[[tool.nanoapp.requires]]\nname = "x"\nlink = "y"\n', "link"),
        ("this is not toml = = =\n", "pyproject.toml"),
    ],
)
def test_a_mistaken_manifest_is_reported_by_key(tmp_path, toml, word):
    with pytest.raises(ManifestError) as caught:
        read_table(plugin(tmp_path, toml=toml))
    assert word in str(caught.value)
    assert "pyproject.toml" in str(caught.value)


def test_a_folder_without_pyproject_is_reported(tmp_path):
    with pytest.raises(ManifestError, match="pyproject.toml"):
        read_table(tmp_path)


# --- from the code ---------------------------------------------------------------------


def test_the_declared_block_of_an_experiment(tmp_path):
    declared = manifest.declared_from_code(plugin(tmp_path))
    assert declared == [DECLARED]
    assert list(declared[0]) == [
        "entry",
        "kind",
        "format",
        "name",
        "roles",
        "columns",
        "plots",
        "parameters",
    ]


def test_the_plugin_is_loaded_fresh_each_time_and_not_left_behind(tmp_path):
    folder = plugin(tmp_path)
    before = set(sys.path)
    assert manifest.declared_from_code(folder)[0]["parameters"][0]["default"] == 0.1
    (folder / "transfer_curve.py").write_text(
        CODE.replace("Param(0.1,", "Param(0.2,"), encoding="utf-8"
    )
    assert manifest.declared_from_code(folder)[0]["parameters"][0]["default"] == 0.2
    assert "transfer_curve" not in sys.modules
    assert set(sys.path) == before


def test_a_plugin_may_import_a_helper_file_of_its_own_folder(tmp_path):
    folder = plugin(tmp_path, code="from sweeps import LIMIT\n" + CODE)
    (folder / "sweeps.py").write_text("LIMIT = 20\n", encoding="utf-8")
    assert manifest.declared_from_code(folder) == [DECLARED]
    assert "sweeps" not in sys.modules


def test_a_raw_role_shows_in_the_manifest(tmp_path):
    code = (
        "from nanoapp_sdk import experiment, kinds\n"
        "@experiment(name='Ask', columns={'idn': ''})\n"
        "def ask(run, inst: kinds.Raw):\n    pass\n"
    )
    toml = AUTHOR_PART.replace("transfer_curve:transfer_curve", "asker:ask")
    declared = manifest.declared_from_code(
        plugin(tmp_path, toml=toml, code=code, module="asker")
    )
    assert declared[0]["roles"] == [
        {"name": "inst", "kind": "Raw", "methods": ["write", "query"]}
    ]


DRIVER_CODE = """\
from nanoapp_sdk import driver, kinds


@driver(name="My source meter", channels=("1", "2"))
class MySourceMeter(kinds.SourceMeter):
    def connect(self, address): pass
    def set_voltage(self, channel, volts): pass
    def measure_voltage(self, channel): return 0.0
    def measure_current(self, channel): return 0.0
    def write(self, command): pass
    def query(self, command): return ""
"""


def test_the_declared_block_of_a_driver(tmp_path):
    toml = AUTHOR_PART.replace("transfer_curve:transfer_curve", "meter:MySourceMeter")
    declared = manifest.declared_from_code(
        plugin(tmp_path, toml=toml, code=DRIVER_CODE, module="meter")
    )
    assert declared == [
        {
            "entry": "meter:MySourceMeter",
            "kind": "driver",
            "format": 2,
            "name": "My source meter",
            "kinds": [kinds.SourceMeter.describe(), kinds.Raw.describe()],
            "channels": [
                {"name": "1", "kinds": ["SourceMeter", "Raw"]},
                {"name": "2", "kinds": ["SourceMeter", "Raw"]},
            ],
        }
    ]
    assert list(declared[0]) == [
        "entry",
        "kind",
        "format",
        "name",
        "kinds",
        "channels",
    ]


@pytest.mark.parametrize(
    ("entry", "code"),
    [
        ("missing_file:thing", CODE),
        ("transfer_curve:missing_name", CODE),
        ("transfer_curve:plain", "plain = 3\n"),
        ("transfer_curve:broken", "import nothing_like_this_exists\n"),
    ],
)
def test_an_entry_that_cannot_be_loaded_is_named(tmp_path, entry, code):
    toml = AUTHOR_PART.replace("transfer_curve:transfer_curve", entry)
    with pytest.raises(ManifestError) as caught:
        manifest.declared_from_code(plugin(tmp_path, toml=toml, code=code))
    assert entry in str(caught.value)


# --- writing ---------------------------------------------------------------------------


def nanoapp_of(text):
    return tomllib.loads(text)["tool"]["nanoapp"]


def test_render_reads_back_as_the_same_data():
    text = manifest.render([DECLARED])
    assert text.startswith(BEGIN + "\n")
    assert text.rstrip("\n").endswith(END)
    assert nanoapp_of(text)["declared"] == [DECLARED]


def test_render_writes_one_inline_table_per_line_as_on_the_spec_page():
    lines = manifest.render([DECLARED]).splitlines()
    assert "[[tool.nanoapp.declared]]" in lines
    assert 'entry = "transfer_curve:transfer_curve"' in lines
    assert (
        '  { name = "gate", kind = "SourceMeter", '
        'methods = ["set_voltage", "measure_voltage", "measure_current"] },'
    ) in lines
    assert (
        '  { name = "vds", type = "float", unit = "V", default = 0.1, min = -1.0, max = 1.0, '
        'label = "Vds" },' in lines
    )
    assert (
        '  { name = "vg_start", type = "float", unit = "V", default = -20.0, '
        'label = "Vg start" },' in lines
    )
    assert 'plots = [["vg", "ids"]]' in lines


def test_render_survives_awkward_text_and_every_type():
    awkward = {
        "entry": "m:f",
        "kind": "experiment",
        "name": 'He said "hi" \\ µA\ttab\nnew line',
        "roles": [],
        "columns": [{"name": "t", "unit": "°C"}],
        "plots": [],
        "parameters": [
            {"name": "n", "type": "int", "default": 3, "min": -5, "choices": [1, 3]},
            {"name": "hold", "type": "bool", "default": False},
            {
                "name": "way",
                "type": "str",
                "default": "up",
                "choices": ["up", "down"],
                "help": 'a "quoted" word',
            },
            {"name": "tiny", "type": "float", "default": 1e-12, "max": 1e22},
        ],
    }
    driver_block = {
        "entry": "m:D",
        "kind": "driver",
        "name": "D",
        "kinds": ["Raw"],
        "channels": ["1"],
    }
    assert nanoapp_of(manifest.render([awkward, driver_block]))["declared"] == [
        awkward,
        driver_block,
    ]
    assert (
        nanoapp_of(manifest.render([]) + "[tool.nanoapp]\n").get("declared", []) == []
    )


def test_sync_adds_the_generated_part_and_leaves_the_authors_part_alone(tmp_path):
    folder = plugin(tmp_path)
    assert manifest.sync(folder) is True
    after = toml_bytes(folder)
    assert after.startswith(AUTHOR_PART.encode())
    data = read_table(folder)
    assert data["declared"] == [DECLARED]
    assert data["entries"] == ["transfer_curve:transfer_curve"]
    assert manifest.sync(folder) is False
    assert toml_bytes(folder) == after


def test_sync_replaces_only_what_is_between_the_markers(tmp_path):
    head = AUTHOR_PART + "\n# my own comment, with tabs\t\tand trailing spaces   \n"
    tail = '\n[tool.other]\nkeep = "this"   # exactly\n'
    stale = f'{BEGIN}\n[[tool.nanoapp.declared]]\nentry = "old:old"\nkind = "experiment"\nname = "Old"\n{END}\n'
    folder = plugin(tmp_path, toml=head + stale + tail)
    assert manifest.sync(folder) is True
    after = toml_bytes(folder).decode()
    assert after.startswith(head) and after.endswith(tail)
    assert read_table(folder)["declared"] == [DECLARED]
    assert tomllib.loads(after)["tool"]["other"] == {"keep": "this"}


def test_sync_keeps_windows_line_endings_outside_the_markers(tmp_path):
    folder = plugin(tmp_path)
    crlf = AUTHOR_PART.replace("\n", "\r\n").encode()
    (folder / "pyproject.toml").write_bytes(crlf)
    manifest.sync(folder)
    assert toml_bytes(folder).startswith(crlf)
    assert read_table(folder)["declared"] == [DECLARED]


def test_sync_refuses_a_damaged_generated_part(tmp_path):
    with pytest.raises(ManifestError, match="nanoapp"):
        manifest.sync(plugin(tmp_path, toml=AUTHOR_PART + BEGIN + "\n"))
    by_hand = (
        AUTHOR_PART
        + '\n[[tool.nanoapp.declared]]\nentry = "transfer_curve:transfer_curve"\n'
    )
    with pytest.raises(ManifestError, match="declared"):
        manifest.sync(plugin(tmp_path, toml=by_hand))


# --- checking --------------------------------------------------------------------------


def test_check_passes_after_sync_and_changes_nothing(tmp_path):
    folder = plugin(tmp_path)
    manifest.sync(folder)
    before = toml_bytes(folder)
    assert manifest.check(folder) == []
    assert toml_bytes(folder) == before
    manifest.check_plugin(folder)


def test_check_fails_before_the_first_sync(tmp_path):
    folder = plugin(tmp_path)
    before = toml_bytes(folder)
    problems = manifest.check(folder)
    assert problems and "python -m nanoapp_sdk sync" in problems[-1]
    assert toml_bytes(folder) == before


def test_check_says_what_differs_when_the_code_has_changed(tmp_path):
    folder = plugin(tmp_path)
    manifest.sync(folder)
    (folder / "transfer_curve.py").write_text(
        CODE.replace('Param(0.5, unit="V"', 'Param(0.25, unit="V"'), encoding="utf-8"
    )
    problems = manifest.check(folder)
    text = " ".join(problems)
    assert "transfer_curve:transfer_curve" in text
    assert "step" in text
    assert "python -m nanoapp_sdk sync" in problems[-1]
    with pytest.raises(AssertionError, match="step"):
        manifest.check_plugin(folder)
    assert manifest.sync(folder) is True
    assert manifest.check(folder) == []


def test_check_reports_a_mistake_in_the_authors_part_and_an_entry_that_cannot_load(
    tmp_path,
):
    assert "amiga" in " ".join(
        manifest.check(plugin(tmp_path, toml=AUTHOR_PART + 'systems = ["amiga"]\n'))
    )
    toml = AUTHOR_PART.replace("transfer_curve:transfer_curve", "transfer_curve:nope")
    assert "transfer_curve:nope" in " ".join(
        manifest.check(plugin(tmp_path, toml=toml))
    )


def test_check_plugin_defaults_to_the_folder_of_the_calling_test(tmp_path):
    folder = plugin(tmp_path)
    manifest.sync(folder)
    test_file = folder / "test_it.py"
    test_file.write_text(
        "from nanoapp_sdk.tooling import manifest\n\ndef call():\n    manifest.check_plugin()\n",
        encoding="utf-8",
    )
    namespace = {"__file__": str(test_file)}
    exec(
        compile(test_file.read_text(encoding="utf-8"), str(test_file), "exec"),
        namespace,
    )
    namespace["call"]()
    (folder / "transfer_curve.py").write_text(
        CODE.replace("Param(0.1,", "Param(0.3,"), encoding="utf-8"
    )
    with pytest.raises(AssertionError):
        namespace["call"]()


# --- F13: one set of rules, from the manifest alone -----------------------------------

RULES_CODE = """\
from nanoapp_sdk import Param, experiment


@experiment(name="Rules", columns={"x": ""})
def rules(
    run,
    vds: float = Param(0.1, min=-1, max=1),
    count: int = Param(3, min=1),
    hold: bool = Param(False),
    way: str = Param("up", choices=["up", "down"]),
    gain: float = Param(1, choices=[1, 10]),
):
    pass
"""

VALUES = [
    ("vds", 0.5), ("vds", 1), ("vds", -1.0), ("vds", 1.5), ("vds", "0.5"), ("vds", True), ("vds", float("nan")),
    ("count", 1), ("count", 0), ("count", 2.0), ("count", True),
    ("hold", True), ("hold", 1), ("hold", "yes"),
    ("way", "down"), ("way", "sideways"), ("way", 3),
    ("gain", 10), ("gain", 5.0),
    ("nothing", 1),
]  # fmt: skip


def verdict(parameters, name, value):
    try:
        return ("accepted", fill_values(parameters, {name: value})[name])
    except ParameterError:
        return ("refused", None)


def test_values_get_the_same_verdict_from_the_manifest_as_from_the_code(tmp_path):
    toml = AUTHOR_PART.replace("transfer_curve:transfer_curve", "rules_plugin:rules")
    folder = plugin(tmp_path, toml=toml, code=RULES_CODE, module="rules_plugin")
    manifest.sync(folder)
    from_manifest = [
        ParamSpec.from_data(table)
        for table in read_table(folder)["declared"][0]["parameters"]
    ]
    assert "rules_plugin" not in sys.modules
    namespace = {}
    exec(RULES_CODE, namespace)
    from_code = list(namespace["rules"].__nanoapp__.spec.parameters)
    assert from_manifest == from_code
    verdicts = [verdict(from_manifest, name, value) for name, value in VALUES]
    assert verdicts == [verdict(from_code, name, value) for name, value in VALUES]
    assert [v[0] for v in verdicts].count("accepted") == 7


# --- in_name ---------------------------------------------------------------------------


NAMED = CODE.replace(
    '    plots=[("vg", "ids")],\n',
    '    plots=[("vg", "ids")],\n    in_name=("vds",),\n',
)


def test_in_name_is_written_only_when_it_is_not_empty(tmp_path):
    assert "in_name" not in manifest.declared_from_code(plugin(tmp_path))[0]
    folder = plugin(tmp_path, code=NAMED)
    block = manifest.declared_from_code(folder)[0]
    assert block["in_name"] == ["vds"]
    manifest.sync(folder)
    assert 'in_name = ["vds"]' in (folder / "pyproject.toml").read_text("utf-8")
    assert read_table(folder)["declared"] == [block]
    assert manifest.check(folder) == []


def test_check_notices_a_stale_in_name(tmp_path):
    folder = plugin(tmp_path)
    manifest.sync(folder)
    (folder / "transfer_curve.py").write_text(NAMED, encoding="utf-8")
    problems = manifest.check(folder)
    assert any("in_name differs" in problem for problem in problems)


SIMULATED_CODE = DRIVER_CODE.replace(
    'channels=("1", "2"))', 'channels=("1", "2"), simulated=True)'
)
FINDING_CODE = DRIVER_CODE + (
    "    def discover(self): return [('SIM::1', 'first'), 'SIM::2']\n"
)


def declared_of(tmp_path, code):
    tmp_path.mkdir(exist_ok=True)
    toml = AUTHOR_PART.replace("transfer_curve:transfer_curve", "meter:MySourceMeter")
    return manifest.declared_from_code(
        plugin(tmp_path, toml=toml, code=code, module="meter")
    )


def test_a_simulated_driver_says_so_after_its_channels_and_only_then(tmp_path):
    (block,) = declared_of(tmp_path, SIMULATED_CODE)
    assert block["simulated"] is True
    assert list(block) == [
        "entry",
        "kind",
        "format",
        "name",
        "kinds",
        "channels",
        "simulated",
    ]
    (plain,) = declared_of(tmp_path / "plain", DRIVER_CODE)
    assert "simulated" not in plain


def test_the_manifest_of_a_driver_that_does_not_say_it_is_byte_for_byte_as_before(
    tmp_path,
):
    (block,) = declared_of(tmp_path, DRIVER_CODE)
    lines = manifest.render([block]).splitlines()
    assert lines[:6] == [
        BEGIN,
        "[[tool.nanoapp.declared]]",
        'entry = "meter:MySourceMeter"',
        'kind = "driver"',
        "format = 2",
        'name = "My source meter"',
    ]
    assert lines[-5:] == [
        "channels = [",
        '  { name = "1", kinds = ["SourceMeter", "Raw"] },',
        '  { name = "2", kinds = ["SourceMeter", "Raw"] },',
        "]",
        END,
    ]


def test_a_simulated_driver_is_written_and_read_back(tmp_path):
    folder = tmp_path / "plugin"
    folder.mkdir()
    plugin(
        folder,
        toml=AUTHOR_PART.replace(
            "transfer_curve:transfer_curve", "meter:MySourceMeter"
        ),
        code=SIMULATED_CODE,
        module="meter",
    )
    assert manifest.sync(folder) is True
    assert "simulated = true" in (folder / "pyproject.toml").read_text(encoding="utf-8")
    assert read_table(folder)["declared"][0]["simulated"] is True
    assert manifest.check(folder) == []


def test_check_compares_simulated_like_the_other_declared_fields(tmp_path):
    folder = tmp_path / "plugin"
    folder.mkdir()
    plugin(
        folder,
        toml=AUTHOR_PART.replace(
            "transfer_curve:transfer_curve", "meter:MySourceMeter"
        ),
        code=SIMULATED_CODE,
        module="meter",
    )
    manifest.sync(folder)
    (folder / "meter.py").write_text(DRIVER_CODE, encoding="utf-8")
    sys.modules.pop("meter", None)
    problems = manifest.check(folder)
    assert any("simulated differs" in problem for problem in problems)


def test_a_driver_with_discover_says_so_and_one_without_does_not(tmp_path):
    (block,) = declared_of(tmp_path, FINDING_CODE)
    assert block["discover"] is True
    (plain,) = declared_of(tmp_path / "plain", DRIVER_CODE)
    assert "discover" not in plain
