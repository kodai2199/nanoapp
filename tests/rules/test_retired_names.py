"""No retired word of the glossary (`specs/words.html`) comes back in the text people read.

Scanned: the app's translation sources (every <source> and <translation>), the guide, the manifest
texts of the first-party plugins, the messages of the SDK's refusals, and the specs' prose. Code,
comments, config and tests are not: only what a user or plugin author reads.
"""

from __future__ import annotations

import ast
import html
import io
import re
import subprocess
import tomllib
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from typing import NamedTuple

import pytest

REPO = Path(__file__).resolve().parent.parent.parent

# channel sense "hold": an at_end value ("zero" or "hold"), a held channel, and the Italian words for
# it. The queue's own "hold" (entry kind, hold points, held reasons) is not matched.
_HOLD_AT_END = (
    r"""(?i)at_end\s*=\s*["'(\[]+\s*["']hold["']|["']zero["']\s*,\s*["']hold["']|["']hold["']\s*,\s*["']zero["']"""
    r"""|zero\|hold|hold\|zero|\bmantieni\b"""
)
_HELD_RUN_OR_BENCH = (
    r"(?i)\bheld run|\brun (?:is |was )?held\b|\bholds? the (?:bench|instruments?|run)\b"
    r"|\b(?:bench|instruments?)(?: are| is)? held\b|\bpause holds\b"
)
_HELD_CHANNEL = (
    r"(?i)held channels?|channels? (?:are |is )?held\b|left held|\bheld at (?:\d|%)|%1 (?:is )?held\b"
    r"|mantenut[oiae]\b|canal[ei] mantenut"
)
# the fields of an experiment's form are parameters; "value" is one number (a field's value, a limit,
# a channel's set value, a stepping value of a series) and stays in that sense only.
_FORM_VALUES = (
    r"(?i)\buse (?:these|the|its|last) values|\busa(?:re)? (?:questi|i) valori|\bwith (?:its|their) values"
    r"|\bi suoi valori|\bform values|\bmodulo di valori|\bnamed with (?:your|its|the) values"
    r"|\bfatto dai valori|\bstarts? from last values|\blast values (?:in|of|used)\b|\bultimi valori"
    r"|\bvalues run|\bvalori della misura|\b(?:form|run)'s values|\b(?:form|run) values"
)

# retired word: name -> regular expression. A text that matches is a fault.
RETIRED: dict[str, str] = {
    # "Group" for line work in a project. The verbs "grouped" and "grouping" are plain English.
    "group": r"(?i)group(?!ed|ing)|gruppo|gruppi",
    "workspace": r"(?i)workspace|area di lavoro",
    "profile": r"(?i)\bprofiles?\b",
    "the core's Session": r"\bSession\b|nanoapp_core\.session\b",
    "roles. kinds": r"\broles\.[A-Z]",
    "run fields": r"(?i)run[ _-]?fields?",
    "Run again": r"Run again",
    "Look again": r"Look again",
    "Outputs to zero": r"Outputs to zero",
    "Largest step": r"Largest step",
    "Step delay": r"Step delay",
    "data directory": r"(?i)data director(?:y|ies)",
    "preferences": r"(?i)\bpreferences\b|\bpreferenz[ae]\b",
    # the section is "Instruments" (it: "Strumenti"); `bench.toml` is the old project file's name
    "bench": r"(?i)bench(?!\.toml)",
    "banco": r"(?i)\bbanc[oi]\b",
    "form values": _FORM_VALUES,
    # "Hold" is the queue's alone (hold points, held queue, Hold after run); a channel is left on or kept.
    "hold as an at_end value": _HOLD_AT_END,
    "a held channel": _HELD_CHANNEL,
    # A run waiting at a checkpoint is paused and a bench lent to a run is lent: hold is the queue's alone.
    "a held run, a held bench": _HELD_RUN_OR_BENCH,
}


class Allowed(NamedTuple):
    path: str  # regular expression on the path from the repository root
    line: str  # regular expression on the text
    reason: str


# A word of a tool, or the legitimate sense of a word: an entry names the file, the text and the reason,
# and an entry that no longer matches a text fails, so the list stays honest.
ALLOWED: list[Allowed] = [
    Allowed(
        r"^guide/(en|it)/contribute/index\.md$",
        r"uv workspace|workspace uv|--dist loadgroup",
        "the uv workspace and pytest-xdist's `--dist loadgroup`: tools' words",
    ),
    Allowed(
        r"^specs/m8_0_2_reimagine\.html$",
        r"test_workspace",
        "the name of a test file the milestone drops: a file name, not a word people read",
    ),
    Allowed(
        r"^guide/(en|it)/write/",
        r"dependency-groups|`dev` group|gruppo `dev`",
        "uv's dependency groups (`[dependency-groups]`, the `dev` group): a tool's word",
    ),
    Allowed(
        r"^guide/(en|it)/(use/experiments|write/(form|reference|languages))\.md$",
        r"(?i)group|gruppo|gruppi",
        "a form's parameter group, the heading its fields sit under (M6.4 F10), not the retired sense",
    ),
    Allowed(
        r"^guide/en/use/runs\.md$",
        r"the form with their values and units",
        "each parameter's number and unit: values in the one-number sense",
    ),
    Allowed(
        r"^specs/roadmap\.html$",
        r"stepped values runs",
        "the stepped values of a series, one number each: values in the one-number sense",
    ),
    Allowed(
        r"^guide/it/write/analysis\.md$",
        r"i suoi valori coincidono",
        "the numbers of one column, all equal: values in the one-number sense",
    ),
    Allowed(
        r"^specs/(roadmap|tech_stack|constitution)\.html$",
        r"(?i)workspace",
        "the one uv workspace that holds the app and its libraries (M0), not a data folder",
    ),
    Allowed(
        r"^specs/(roadmap|tech_stack)\.html$",
        r"(?i)\bgroups?\b",
        "M6.4's groups: the headings a form collects parameters under (F10), not line work",
    ),
    Allowed(
        r"^specs/(review_2026_12_09|m8_0_1_consolidation)\.html$",
        r"[Hh]old|[Hh]eld",
        "the design review and consolidation plan record why the channel sense of hold went",
    ),
]

# The SDK's refusals reach the screen: a run's problems show the message of a `ParameterError` or
# `LimitError`. Its `DeclarationError`s reach the author's terminal only (`sync`, `check`) and are not scanned.
_REFUSALS = {"ParameterError", "LimitError"}


class Hit(NamedTuple):
    path: str
    number: int
    name: str
    line: str


def _manifest_texts(node: object) -> list[str]:
    """The texts of a manifest a user sees: each text per language (`{en=..., it=...}`) and each `group`."""
    found: list[str] = []
    if isinstance(node, dict):
        if "en" in node:
            found.extend(v for v in node.values() if isinstance(v, str))
        for key, value in node.items():
            if key == "group" and isinstance(value, str):
                found.append(value)
            else:
                found.extend(_manifest_texts(value))
    elif isinstance(node, list):
        for item in node:
            found.extend(_manifest_texts(item))
    return found


def _texts(root: Path) -> list[tuple[str, int, str]]:
    """Every text people read under `root`, as (path, line number, text)."""
    found: list[tuple[str, int, str]] = []

    def lines(path: Path) -> None:
        rel = path.relative_to(root).as_posix()
        text = path.read_text(encoding="utf-8")
        found.extend((rel, n, line) for n, line in enumerate(text.splitlines(), 1))

    for path in sorted((root / "src/nanoapp/i18n").glob("app_*.ts")):
        rel = path.relative_to(root).as_posix()
        text = path.read_text(encoding="utf-8")
        for m in re.finditer(r"<(source|translation)[^>]*>(.*?)</\1>", text, re.S):
            found.append(
                (rel, text.count("\n", 0, m.start()) + 1, html.unescape(m.group(2)))
            )
    for path in sorted((root / "guide").glob("*/**/*.md")):
        lines(path)
    for path in sorted((root / "specs").glob("*.html")):
        if path.name != "words.html":
            lines(path)
    for path in sorted((root / "plugins").glob("*/pyproject.toml")):
        manifest = (
            tomllib.loads(path.read_text(encoding="utf-8"))
            .get("tool", {})
            .get("nanoapp", {})
        )
        rel = path.relative_to(root).as_posix()
        found.extend((rel, 0, text) for text in _manifest_texts(manifest))
    for path in sorted((root / "packages/nanoapp-sdk/src").rglob("*.py")):
        rel = path.relative_to(root).as_posix()
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") in _REFUSALS:
                strings = [
                    c.value
                    for c in ast.walk(node)
                    if isinstance(c, ast.Constant) and isinstance(c.value, str)
                ]
                found.append((rel, node.lineno, " ".join(strings)))
    return found


def scan(root: Path, used: set[Allowed] | None = None) -> list[Hit]:
    """Each text under `root` that holds a retired word and is not allowed, once per word."""
    hits: list[Hit] = []
    for path, number, text in _texts(root):
        names = [name for name, pattern in RETIRED.items() if re.search(pattern, text)]
        if not names:
            continue
        allowed = [
            a for a in ALLOWED if re.search(a.path, path) and re.search(a.line, text)
        ]
        if allowed:
            if used is not None:
                used.update(allowed)
            continue
        hits.extend(Hit(path, number, name, text.strip()[:110]) for name in names)
    return hits


def _show(hits: list[Hit]) -> str:
    return "\n".join(f"{h.path}:{h.number}: {h.name}: {h.line}" for h in hits[:60])


def test_no_retired_word_is_left_in_the_text_people_read() -> None:
    hits = scan(REPO)
    assert not hits, f"{len(hits)} retired words:\n{_show(hits)}"


def test_every_allowance_still_covers_a_text() -> None:
    used: set[Allowed] = set()
    scan(REPO, used)
    unused = [a for a in ALLOWED if a not in used]
    assert not unused, "allowances that cover nothing any more: " + "; ".join(
        a.reason for a in unused
    )


# The search must find one planted text of each kind, in each kind of file it looks in.
_TS = "src/nanoapp/i18n/app_it.ts"
_GUIDE = "guide/en/use/a.md"
_SPEC = "specs/m9_x.html"
_MANIFEST = "plugins/p/pyproject.toml"
_SDK = "packages/nanoapp-sdk/src/nanoapp_sdk/a.py"


def _ts(text: str, tag: str = "translation") -> str:
    return f"<TS><context><message><source>x</source><{tag}>{text}</{tag}></message></context></TS>"


def _manifest(text: str) -> str:
    return f'[[tool.nanoapp.declared]]\nname = {{ en = "{text}", it = "{text}" }}\n'


def _refusal(text: str) -> str:
    return f'raise ParameterError(f"parameter {{name}} {text}")\n'


PLANTED = [
    (_TS, _ts("Gruppo"), "group"),
    (_TS, _ts("Banco di misura"), "banco"),
    (_TS, _ts("Go to the Bench"), "bench"),
    (_GUIDE, "Open the bench.", "bench"),
    (_TS, _ts("Run again"), "Run again"),
    (_TS, _ts("Session"), "the core's Session"),
    (_TS, _ts("Open the workspace"), "workspace"),
    (_TS, _ts("The data directory"), "data directory"),
    (_TS, _ts("Use the values"), "form values"),
    (_TS, _ts("Mantieni"), "hold as an at_end value"),
    (_TS, _ts("%1 held at %2"), "a held channel"),
    (_TS, _ts("mantenuto a %1"), "a held channel"),
    (_GUIDE, "Pick a group of runs.", "group"),
    (_GUIDE, "from nanoapp_sdk import roles\nx = roles.SourceMeter", "roles. kinds"),
    (_GUIDE, 'Role(at_end=("hold", "zero"))', "hold as an at_end value"),
    ("guide/it/use/a.md", "Apri l'area di lavoro.", "workspace"),
    (_SPEC, "<p>Pick group runs.</p>", "group"),
    (_MANIFEST, _manifest("Drain group"), "group"),
    (_MANIFEST, _manifest("Profile of the gate"), "profile"),
    (_SDK, _refusal("holds a form values"), "form values"),
]


@pytest.mark.parametrize(("path", "text", "name"), PLANTED)
def test_a_planted_retired_word_is_found(
    tmp_path: Path, path: str, text: str, name: str
) -> None:
    target = tmp_path / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text + "\n", encoding="utf-8")
    assert name in {h.name for h in scan(tmp_path)}


@pytest.mark.parametrize(
    ("path", "text"),
    [
        (_GUIDE, "Bring outputs to zero first."),
        (_GUIDE, "Roles grouped by kind."),
        ("specs/tech_stack.html", "<p>One uv workspace holds the app.</p>"),
        # the queue's own "hold": hold points, held queue, Hold after run
        (_TS, _ts("Hold after run")),
        (_TS, _ts("Held here, as you asked")),
        (_TS, _ts("Attendi dopo questa misura")),
        (_TS, _ts("%1 kept on at %2")),
        # the single-number sense of "value" stays
        (_TS, _ts("enter a value")),
        (_TS, _ts("%1 below the lowest value, %2")),
        # the words of code, comments and config are not scanned
        ("src/nanoapp/a.py", "group = url.group(1)"),
        ("src/nanoapp/qml/A.qml", 'property string lastGroup: ""'),
        (".github/workflows/ci.yml", "# group the jobs"),
        ("specs/words.html", "<p>group, workspace</p>"),
    ],
)
def test_the_words_outside_the_visible_text_pass(
    tmp_path: Path, path: str, text: str
) -> None:
    target = tmp_path / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text + "\n", encoding="utf-8")
    assert scan(tmp_path) == []


def _help_of(main, argv: list[str]) -> str:
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        main(argv)
    return out.getvalue() + err.getvalue()


def _words(text: str) -> list[str]:
    return [name for name, pattern in RETIRED.items() if re.search(pattern, text)]


def test_the_help_of_the_core_command_line_holds_no_retired_word() -> None:
    from nanoapp_core import cli

    commands = list(cli._parser()._subparsers._group_actions[0].choices)
    assert {"plugins", "instruments", "run", "runs", "show", "export"} <= set(commands)
    for argv in ([], ["--help"], *([command, "--help"] for command in commands)):
        text = _help_of(cli.main, argv)
        assert text, argv
        assert _words(text) == [], (argv, _words(text))


def test_the_help_of_the_sdk_command_line_holds_no_retired_word() -> None:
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


_KEPT = (
    "bench.toml",
    "source.bench",
    '["source"]["bench"]',
    '"source": {"bench"',
    '["source"] = {"bench"',
    '["source"]) == {"bench"}',
)
_RECORD_KEY_FILES = (
    "packages/nanoapp-core/src/nanoapp_core/record.py",
    "packages/nanoapp-core/tests/test_record_format.py",
    "packages/nanoapp-core/tests/test_record_source_boundary.py",
    "packages/nanoapp-core/tests/test_analyses_run.py",
    "packages/nanoapp-core/tests/core_support/analyses.py",
    "tests/bridges/test_bridges_runs_open.py",
)


def _kept(rel: str, line: str) -> str:
    """`line` without the two old names that stay: the project file `bench.toml` and the record's `bench` key."""
    for kept in _KEPT:
        line = line.replace(kept, "")
    return line.replace('"bench"', "") if rel in _RECORD_KEY_FILES else line


def _tracked_files() -> list[str]:
    out = subprocess.run(
        ["git", "ls-files", "-z"], cwd=REPO, check=True, capture_output=True, text=True
    )
    return [
        p
        for p in out.stdout.split("\0")
        if p and not p.startswith(("old/", "examples/"))
    ]


def test_bench_and_banco_are_gone_from_every_name_and_text() -> None:
    """The section is `instruments` (it: `strumenti`): its old name is in no path, identifier or text.

    Only the old project file's name `bench.toml` stays, where the code ignores that file, and this test.
    """
    old = re.compile(r"(?i)bench|banco")
    found = []
    for rel in _tracked_files():
        if rel == "tests/rules/test_retired_names.py":
            continue
        if old.search(rel):
            found.append(f"{rel}: the path")
        path = REPO / rel
        if rel.endswith((".png", ".qm", ".ico", ".icns")) or not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        for number, line in enumerate(text.splitlines(), 1):
            if old.search(_kept(rel, line)):
                found.append(f"{rel}:{number}: {line.strip()[:90]}")
    assert not found, f"{len(found)} old names:\n" + "\n".join(found[:40])
