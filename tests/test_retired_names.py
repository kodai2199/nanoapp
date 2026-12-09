"""No retired name of the glossary comes back (M6 words, step 6).

`specs/words.html` keeps one list of names, one per concept. The names it retires are searched for in
what the app is made of: QML (identifiers, object names, strings), the words files and the translation
sources, the Python of the app, the core, the SDK and the plugins (identifiers and strings), the data keys,
the help of the command lines, the specs with their pictures, and the README.

The words of the tools themselves are not the app's concepts and stay: an entry of `ALLOWED` names the file,
the line and the reason, and an entry that no longer matches a line fails, so the list stays honest.
"""

from __future__ import annotations

import io
import re
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from typing import NamedTuple

import pytest

REPO = Path(__file__).resolve().parent.parent

# The channel sense of "hold": an ending value ("zero" or "hold"), the held channel and its code names, and the
# Italian words that said it. The queue's own "hold" (entry kind, hold points, held reasons) is not matched.
_HOLD_ENDING = (
    r"""(?i)at_end\s*=\s*["'(\[]+\s*["']hold["']|["']zero["']\s*,\s*["']hold["']|["']hold["']\s*,\s*["']zero["']"""
    r"""|\b(?:atEnd|endingDefault|endings?|at_end)\b[^\n]*["']hold["']|zero\|hold|hold\|zero|\bmantieni\b"""
)
_HELD_CHANNEL = (
    r"(?i)held channels?|channels? (?:are |is )?held\b|left held|\bheld at (?:\d|%)|%1 (?:is )?held\b"
    r"|\bHeldChannel|started_held|holdOnly|hold_only|hold-only|mantenut[oiae]\b|canal[ei] mantenut"
)

# The fields of an experiment's form are its parameters; "value" is one number (a field's value, a limit, a
# channel's set value, the stepping value of a series) and stays in that sense only.
_FORM_VALUES = (
    r"(?i)\buse (?:these|the|its|last) values|\busa(?:re)? (?:questi|i) valori|\bwith (?:its|their) values"
    r"|\bi suoi valori|\bform of values|\bmodulo di valori|\bnamed with (?:your|its|the) values"
    r"|\bfatto dai valori|\bstarts? from the last values|\blast values (?:in|of|used)\b|\bultimi valori"
    r"|\bvalues of the run|\bvalori della misura|\b(?:form|run)'s values|\b(?:form|run) values"
)

# The retired names: name -> regular expression. An identifier, a string or a comment that matches is a fault.
RETIRED: dict[str, str] = {
    # "Group" for a line of work is the project. The verbs "grouped" and "grouping" are plain English.
    "group": r"(?i)group(?!ed|ing)|gruppo|gruppi",
    "workspace": r"(?i)workspace|area di lavoro",
    "profile": r"(?i)\bprofiles?\b",
    "the core's Session": r"\bSession\b|\bSession[A-Z]\w*|nanoapp_core\.session\b|\bsession\.py",
    "roles. for kinds": r"\broles\.[A-Z]",
    "run fields": r"(?i)run[ _-]?fields?",
    "Run again": r"Run again",
    "Look again": r"Look again|lookAgain|LookAgain",
    "Outputs to zero": r"Outputs to zero",
    "Largest step": r"Largest step",
    "Step delay": r"Step delay",
    "data directory": r"(?i)data director(?:y|ies)",
    "preferences": r"(?i)\bpreferences\b|\bpreferenz[ae]\b",
    # The fields of an experiment's form are "parameters" (parametri), not "values" (valori).
    "form values": _FORM_VALUES,
    # "Hold" is the queue's alone (hold points, a held queue, Hold after this run); a channel left on is kept.
    "hold as a channel's ending": _HOLD_ENDING,
    "a held channel": _HELD_CHANNEL,
}

# A data key that holds a plugin's name is "plugin"; "driver" is the instrument's driver, never the key.
_DRIVER_KEY = r"""["']driver["']\s*:\s*["']|^\s*driver\s*=\s*["']"""
DATA_KEYS: dict[str, str] = {
    'a key "driver" holding a plugin name': _DRIVER_KEY,
}
DATA_KEY_SCOPES = (
    "specs/",
    "plugins/",
    "packages/nanoapp-core/src/",
    "packages/nanoapp-sdk/src/",
    "bench.example.toml",
)

# What is searched, from the repository root.
SOURCE_SUFFIXES = {
    ".py",
    ".qml",
    ".ts",
    ".html",
    ".md",
    ".toml",
    ".json",
    ".txt",
    ".qmltypes",
}
SKIPPED_FOLDERS = {
    ".venv",
    "__pycache__",
    ".pytest_cache",
    ".ruff_cache",
    "node_modules",
    ".git",
    "build",
    "dist",
}
# Built output, gitignored and absent on a clean checkout: its words come from `guide/`, which is searched.
# The tests' recorded times (scripts/shares.py merge) only repeat the test ids, whose names are searched.
GENERATED = ("src/nanoapp/guide", "tests/durations.json")
# The pages that list the retired names are the one place they are written on purpose.
LISTS_THEM = {
    "specs/words.html": "the glossary: it names every retired name to retire it",
    "tests/test_retired_names.py": "this test: it holds the patterns and plants the names",
}


class Allowed(NamedTuple):
    path: str  # regular expression on the path from the repository root
    line: str  # regular expression on the line
    reason: str


ALLOWED: list[Allowed] = [
    Allowed(r"\.py$", r"\.group\(", "the match method of the standard library's `re`"),
    Allowed(
        r"\.(py|toml)$",
        r"[Pp]rocess groups?\b",
        "POSIX process group: Ctrl+C reaches the whole group",
    ),
    Allowed(
        r"pyproject\.toml$",
        r"dependency-groups|dev group|\[dependency-groups\]",
        "uv's dependency groups, a word of the tool",
    ),
    Allowed(
        r"^\.github/workflows/(ci|pages)\.yml$",
        r"^\s*group: (ci-|pages)",
        "GitHub Actions `concurrency: group`",
    ),
    Allowed(
        r"^(tests/test_guide\.py|tests/test_packaging\.py|tests/test_install_scripts\.py|tests/test_selftest\.py|packages/nanoapp-core/tests/test_updates_handover\.py|packages/nanoapp-core/tests/test_analyses_real\.py|\.github/workflows/ci\.yml)$",
        r"xdist_group|loadgroup|`--dist loadgroup`",
        "pytest-xdist's own words: `xdist_group` and `--dist loadgroup` keep tests on one worker",
    ),
    Allowed(
        r"^packages/nanoapp-core/(src/nanoapp_core/(updates|sources)|tests/test_updates)\.py$",
        r"CREATE_NEW_PROCESS_GROUP",
        "Windows' own name for a process started apart from the app's",
    ),
    Allowed(
        r"^src/nanoapp/plot(math)?\.py$",
        r"\bgroup\b",
        "the SI-prefix group of a number (thousands, millions): plot code, not the app's concept",
    ),
    Allowed(
        r"^tests/test_controls_bench\.py$",
        r"isGroup|a_named_group",
        "Qt's accessibility role `Accessible.Grouping`",
    ),
    Allowed(
        r"^tests/test_polish\.py$",
        r"a_group_of_radio_buttons",
        "the accessibility role of a radio group (`Accessible.RadioButton` siblings)",
    ),
    Allowed(
        r"^\.github/workflows/(ci|pages)\.yml$",
        r"workspace",
        "uv's workspace (`uv sync` installs the workspace): the tool's word",
    ),
    Allowed(
        r"^tests/test_install_scripts\.py$",
        r"--no-emit-workspace",
        "uv's own flag, in the `uv export` that makes the constraints",
    ),
    Allowed(
        r"pyproject\.toml$",
        r"workspace",
        "uv's workspace tables and `workspace = true`: the tool's word",
    ),
    Allowed(
        r"^specs/(roadmap|tech_stack|constitution)\.html$",
        r"(?i)workspace",
        "the one uv workspace that holds the app and its libraries (M0), not the data folder",
    ),
    Allowed(
        r"^guide/en/use/runs\.md$",
        r"the parameters of the form with their values and units",
        "each parameter's number and unit: values in the one-number sense",
    ),
    Allowed(
        r"^guide/it/write/analysis\.md$",
        r"i suoi valori coincidono",
        "the numbers of one column, all equal: values in the one-number sense, not the form's parameters",
    ),
    Allowed(
        r"^guide/(en|it)/contribute/index\.md$",
        r"uv workspace|workspace uv|--dist loadgroup",
        "the uv workspace and pytest-xdist's `--dist loadgroup`, in the contribution guide: the tools' words",
    ),
    Allowed(
        r"^(tests/test_workspace\.py|tests/test_author_flow\.py|packages/nanoapp-core/tests/test_plugin_locks\.py)$",
        r"(?i)workspace",
        "the uv workspace: the SDK version its lock file records",
    ),
    Allowed(
        r"^(src/nanoapp/shots\.py|conftest\.py|packages/nanoapp-core/src/nanoapp_core/names\.py|"
        r"packages/nanoapp-core/tests/test_names\.py)$",
        r"USERPROFILE|userprofile|\bprofile\b",
        "Windows' own user profile folder (`USERPROFILE`), which holds Documents",
    ),
    Allowed(
        r"\.py$",
        r"\.groups\(\)",
        "the match method of the standard library's `re` (`match.groups()`)",
    ),
    Allowed(
        r"^guide/(en|it)/write/",
        r"dependency-groups|`dev` group|gruppo `dev`",
        "uv's dependency groups (`[dependency-groups]`, the `dev` group): the tool's word, in the SDK pages",
    ),
    Allowed(
        r"^specs/(review_2026_12_09|m8_0_1_consolidation)\.html$",
        r"[Hh]old|[Hh]eld",
        "the design review and the consolidation plan, which record why the channel sense of hold went",
    ),
    # A form's parameters sit under a heading, a "group" (M6.4 F10: `Param(group=...)`, `Group(text,
    # folded=)`, the manifest keys `group` and `folded`, the bridge's `groups`). It is not the retired
    # project sense of the word.
    Allowed(
        r"^packages/nanoapp-sdk/(src/nanoapp_sdk/(declare/params|device|__init__)\.py|public_names\.txt|"
        r"tests/test_(params|settings|file_param|group_folded|analysis_decl)\.py)$",
        r"(?i)group",
        "a form's parameter group, the heading its fields sit under (M6.4 F10): `Param(group=)`, `Group`",
    ),
    Allowed(
        r"^guide/(en|it)/(use/experiments|write/(form|reference|languages))\.md$",
        r"(?i)group|gruppo|gruppi",
        "a form's parameter group in the guide's form pages (M6.4 F10), not the retired project sense",
    ),
    Allowed(
        r"^packages/nanoapp-core/tests/plugins/lockin-sweep/(lockin_sweep\.py|pyproject\.toml)$",
        r"\bgroup\s*=",
        "a test plugin's parameter group: `Param(group=...)` and the manifest key `group` (M6.4 F10)",
    ),
    Allowed(
        r"^plugins/fet-analyses/pyproject\.toml$",
        r"\bgroup\s*=",
        "the device fields' parameter group in the generated manifest: the key `group` (M6.4 F10)",
    ),
    Allowed(
        r"^packages/nanoapp-core/tests/test_lockin_sweep_labels\.py$",
        r"(?i)group",
        "the lock-in sweep's parameter group and the manifest key `group` (M6.4 F10)",
    ),
    Allowed(
        r"^src/nanoapp/_run_fake\.py$",
        r"\"group\":|parameter groups",
        "the manifest key `group` of a parameter, as the run fake's form gives it (M6.4 F10)",
    ),
    Allowed(
        r"^src/nanoapp/bridges/run\.py$",
        r"(?i)\bgroups?\b|_groups?\b|_group_name",
        "the form's parameter groups and the key `group` the Run bridge sends to QML (M6.4 F10)",
    ),
    Allowed(
        r"^src/nanoapp/bridges/analyses\.py$",
        r"(?i)\bgroups?\b|_groups?\b",
        "the form's parameter groups, which the analysis form takes from the Run bridge (M8)",
    ),
    Allowed(
        r"^src/nanoapp/qml/NanoApp/Screens/AnalyseForm\.qml$",
        r"(?i)\bgroups?\b",
        "the form's parameter groups, which the analysis form passes on from `Analyses.formFor` (M8)",
    ),
    Allowed(
        r"^src/nanoapp/bridges/experiments\.py$",
        r"settings and groups",
        "the form's parameter groups, part of the manifest block the bridge reads (M6.4 F10)",
    ),
    Allowed(
        r"^tests/test_bridges_run_(roles|form)\.py$",
        r"(?i)group",
        "the form's parameter groups and the key `group` of a parameter (M6.4 F10)",
    ),
    Allowed(
        r"^specs/(roadmap|tech_stack)\.html$",
        r"(?i)\bgroups?\b",
        "M6.4's groups: headings a form collects its parameters under (F10), not a line of work",
    ),
    Allowed(
        r"^src/nanoapp/qml/NanoApp/Screens/(RunParametersCard|RunGroupHeading|ExperimentPage)\.qml$",
        r"(?i)group|folds?\b",
        "the form's parameter groups: the headings that fold, `Run.experiment.groups` (M6.4 F10)",
    ),
    Allowed(
        r"^src/nanoapp/i18n/app_(en|it)\.ts$",
        r"<name>RunGroupHeading</name>",
        "the translation context of the file RunGroupHeading.qml (M6.4 F10)",
    ),
    Allowed(
        r"^tests/test_experiment_page_params_m64\.py$",
        r"(?i)group",
        "the form's parameter groups and the key `group` of a parameter (M6.4 F10)",
    ),
]


class Hit(NamedTuple):
    path: str
    number: int
    name: str
    line: str


def _files(root: Path) -> list[Path]:
    """Every searched file under `root`: the source folders, the specs and their pictures, the README."""
    found: list[Path] = []
    spots = [
        root / "src",
        root / "packages",
        root / "plugins",
        root / "tests",
        root / "guide",
        root / "README.md",
        root / "bench.example.toml",
        root / ".github",
        *sorted((root / "specs").glob("*.html")),
    ]
    for spot in spots:
        if spot.is_file():
            found.append(spot)
        elif spot.is_dir():
            for path in sorted(spot.rglob("*")):
                parts = set(path.relative_to(spot).parts)
                if parts & SKIPPED_FOLDERS or not path.is_file():
                    continue
                if path.relative_to(root).as_posix().startswith(GENERATED):
                    continue
                if path.suffix in SOURCE_SUFFIXES or path.suffix == ".yml":
                    found.append(path)
    return found


def _allowed(path: str, line: str) -> list[Allowed]:
    return [a for a in ALLOWED if re.search(a.path, path) and re.search(a.line, line)]


def scan(root: Path, used: set[Allowed] | None = None) -> list[Hit]:
    """Every line under `root` that holds a retired name and is not allowed, with the name it holds."""
    hits: list[Hit] = []
    for file in _files(root):
        path = file.relative_to(root).as_posix()
        if path in LISTS_THEM:
            continue
        try:
            text = file.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        keyed = path.startswith(DATA_KEY_SCOPES) and not path.endswith("pyproject.toml")
        for number, line in enumerate(text.splitlines(), 1):
            names = [
                name for name, pattern in RETIRED.items() if re.search(pattern, line)
            ]
            if keyed:
                names += [
                    name
                    for name, pattern in DATA_KEYS.items()
                    if re.search(pattern, line)
                ]
            if not names:
                continue
            allowed = _allowed(path, line)
            if allowed:
                if used is not None:
                    used.update(allowed)
                continue
            hits.extend(Hit(path, number, name, line.strip()[:110]) for name in names)
    return hits


def _show(hits: list[Hit]) -> str:
    return "\n".join(f"{h.path}:{h.number}: {h.name}: {h.line}" for h in hits[:60])


def test_no_retired_name_is_left_in_the_app_the_specs_or_the_readme() -> None:
    hits = scan(REPO)
    assert not hits, f"{len(hits)} retired names:\n{_show(hits)}"


def test_every_allowance_still_covers_a_line() -> None:
    used: set[Allowed] = set()
    scan(REPO, used)
    unused = [a for a in ALLOWED if a not in used]
    assert not unused, "allowances that cover nothing any more: " + "; ".join(
        a.reason for a in unused
    )


def test_every_allowance_gives_its_reason() -> None:
    assert all(len(a.reason) >= 20 for a in ALLOWED)
    assert all(len(reason) >= 20 for reason in LISTS_THEM.values())


# What the search must catch: one planted line of each kind, in the kind of file it is looked for in.
PLANTED = [
    ("src/nanoapp/qml/NanoApp/Screens/A.qml", 'property string lastGroup: ""', "group"),
    ("src/nanoapp/qml/NanoApp/Screens/A.qml", 'text: qsTr("Group")', "group"),
    ("src/nanoapp/qml/NanoApp/Screens/A.qml", 'objectName: "groupCard"', "group"),
    ("src/nanoapp/i18n/app_it.ts", "<translation>Gruppo</translation>", "group"),
    ("src/nanoapp/bridges/a.py", 'data = {"last_group": name}', "group"),
    (
        "packages/nanoapp-core/src/nanoapp_core/a.py",
        "def open_workspace(): ...",
        "workspace",
    ),
    (
        "packages/nanoapp-sdk/src/nanoapp_sdk/a.py",
        'PROFILE = "profile.json"',
        "profile",
    ),
    ("plugins/p/a.py", "class Session: ...", "the core's Session"),
    (
        "plugins/p/a.py",
        "from nanoapp_sdk import roles\nx = roles.SourceMeter",
        "roles. for kinds",
    ),
    ("src/nanoapp/qml/NanoApp/Screens/A.qml", 'qsTr("Run fields")', "run fields"),
    ("src/nanoapp/qml/NanoApp/Screens/A.qml", 'qsTr("Run again")', "Run again"),
    ("src/nanoapp/qml/NanoApp/Screens/A.qml", 'qsTr("Look again")', "Look again"),
    (
        "src/nanoapp/qml/NanoApp/Screens/A.qml",
        'qsTr("Outputs to zero")',
        "Outputs to zero",
    ),
    ("src/nanoapp/qml/NanoApp/Screens/A.qml", 'qsTr("Largest step")', "Largest step"),
    ("src/nanoapp/qml/NanoApp/Screens/A.qml", 'qsTr("Step delay")', "Step delay"),
    (
        "src/nanoapp/qml/NanoApp/Screens/A.qml",
        'Text { text: qsTr("Session") }',
        "the core's Session",
    ),
    ("specs/m9_x.html", "<p>Pick a group of runs.</p>", "group"),
    ("README.md", "The data directory holds runs.", "data directory"),
    ("src/nanoapp/qml/A.qml", 'qsTr("Use these values")', "form values"),
    (
        "src/nanoapp/i18n/app_it.ts",
        "<translation>Usa questi valori</translation>",
        "form values",
    ),
    ("src/nanoapp/qml/A.qml", 'qsTr("a form of values and a plot")', "form values"),
    (
        "src/nanoapp/qml/A.qml",
        'qsTr("An experiment with its values, data, plot")',
        "form values",
    ),
    (
        "src/nanoapp/qml/A.qml",
        'qsTr("in this project, named with your values")',
        "form values",
    ),
    (
        "src/nanoapp/i18n/app_it.ts",
        "<translation>dagli ultimi valori</translation>",
        "form values",
    ),
    (
        "src/nanoapp/i18n/app_it.ts",
        "<translation>con i suoi valori, i dati</translation>",
        "form values",
    ),
    (
        "src/nanoapp/qml/A.qml",
        'qsTr("its form starts from the last values")',
        "form values",
    ),
    (
        "plugins/p/a.py",
        'gate: kinds.SourceMeter = Role(at_end=("hold", "zero"))',
        "hold as a channel's ending",
    ),
    (
        "src/nanoapp/qml/NanoApp/Screens/A.qml",
        'if (pick.atEnd === "hold")',
        "hold as a channel's ending",
    ),
    (
        "src/nanoapp/bridges/a.py",
        'if endings == ("hold",):',
        "hold as a channel's ending",
    ),
    (
        "src/nanoapp/i18n/app_it.ts",
        "<translation>Mantieni</translation>",
        "hold as a channel's ending",
    ),
    ("src/nanoapp/qml/A.qml", 'qsTr("%1 held at %2")', "a held channel"),
    ("src/nanoapp/qml/A.qml", 'qsTr("a held channel")', "a held channel"),
    (
        "src/nanoapp/i18n/app_it.ts",
        "<translation>mantenuto a %1</translation>",
        "a held channel",
    ),
    ("src/nanoapp_core/a.py", "class HeldChannel: ...", "a held channel"),
    ("src/nanoapp_core/a.py", 'row["started_held"] = []', "a held channel"),
    ("src/nanoapp/bridges/a.py", '"holdOnly": role.hold_only', "a held channel"),
    (
        "plugins/p/bench.toml",
        'driver = "sim-source-meter"',
        'a key "driver" holding a plugin name',
    ),
    (
        "specs/m9_x.html",
        '"instruments": [{"name": "smu1", "driver": "sim-source-meter"}]',
        'a key "driver" holding a plugin name',
    ),
]


@pytest.mark.parametrize(("path", "line", "name"), PLANTED)
def test_a_planted_retired_name_is_found(
    tmp_path: Path, path: str, line: str, name: str
) -> None:
    target = tmp_path / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(line + "\n", encoding="utf-8")
    assert name in {h.name for h in scan(tmp_path)}


@pytest.mark.parametrize(
    ("path", "line"),
    [
        ("src/nanoapp/a.py", "found = url.group(1)"),
        ("src/nanoapp/qml/A.qml", "Accessible.role: Accessible.Grouping"),
        ("src/nanoapp/qml/A.qml", "// the roles grouped by kind"),
        ("pyproject.toml", "[dependency-groups]"),
        ("src/nanoapp/plot.py", "group = math.floor(math.log10(biggest) / 3) * 3"),
        ("packages/nanoapp-core/src/nanoapp_core/a.py", "# the whole process group"),
        ("specs/tech_stack.html", "<p>One uv workspace holds the app.</p>"),
        ("src/nanoapp/qml/A.qml", 'qsTr("Bring outputs to zero first.")'),
        ("src/nanoapp/qml/A.qml", 'qsTr("Largest jump")'),
        # the queue's own "hold": hold points, a held queue, Hold after this run
        ("src/nanoapp/qml/A.qml", 'qsTr("Hold after this run")'),
        ("src/nanoapp/qml/A.qml", 'qsTr("Held here, as you asked")'),
        ("src/nanoapp/qml/A.qml", 'qsTr("Hold before this run")'),
        ("src/nanoapp/bridges/queue.py", 'if entry.kind == "hold":'),
        ("src/nanoapp/bridges/queue.py", "queue.hold_after = True  # a hold point"),
        (
            "src/nanoapp/i18n/app_it.ts",
            "<translation>Attendi dopo questa misura</translation>",
        ),
        ("src/nanoapp/qml/A.qml", 'qsTr("%1 kept on at %2")'),
        # the single-number sense of "value" stays
        ("src/nanoapp/qml/A.qml", 'qsTr("enter a value")'),
        ("src/nanoapp/qml/A.qml", 'qsTr("%1 is below the lowest value, %2")'),
        ("src/nanoapp/qml/A.qml", 'qsTr("One run for each value of a parameter")'),
        ("src/nanoapp/i18n/app_it.ts", "<translation>Valori</translation>"),
        ("src/nanoapp/qml/A.qml", 'qsTr("Use these parameters")'),
    ],
)
def test_the_tools_own_words_pass(tmp_path: Path, path: str, line: str) -> None:
    target = tmp_path / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(line + "\n", encoding="utf-8")
    assert scan(tmp_path) == []


def test_a_search_folder_with_an_environment_is_not_walked(tmp_path: Path) -> None:
    other = tmp_path / "plugins" / "p" / ".venv" / "lib" / "a.py"
    other.parent.mkdir(parents=True)
    other.write_text("group = 1\n", encoding="utf-8")
    assert scan(tmp_path) == []


def _help_of(main, argv: list[str]) -> str:
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        main(argv)
    return out.getvalue() + err.getvalue()


def _words(text: str) -> list[str]:
    return [name for name, pattern in RETIRED.items() if re.search(pattern, text)]


def test_the_help_of_the_core_command_line_holds_no_retired_name() -> None:
    from nanoapp_core import cli

    commands = list(cli._parser()._subparsers._group_actions[0].choices)
    assert {"plugins", "bench", "run", "runs", "show", "export"} <= set(commands)
    for argv in ([], ["--help"], *([command, "--help"] for command in commands)):
        text = _help_of(cli.main, argv)
        assert text, argv
        assert _words(text) == [], (argv, _words(text))


def test_the_help_of_the_sdk_command_line_holds_no_retired_name() -> None:
    from nanoapp_sdk.tooling import cli

    for argv in (
        ["--help"],
        ["sync", "--help"],
        ["check", "--help"],
        ["run", "--help"],
    ):
        text = _help_of(cli.main, argv)
        assert text, argv
        assert _words(text) == [], (argv, _words(text))
