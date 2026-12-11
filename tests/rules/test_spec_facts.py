"""The living documents state concrete facts; this keeps them equal to the code's own values.

Each checked fact in `specs/tech_stack.html`, `roadmap.html` and `constitution.html` is wrapped in
`<span data-fact="id">text</span>` (the text is what the page shows; the span changes nothing on
screen). `FACTS` maps every id to the code value or values it must equal; a value is read from a
constant, a field or parameter default, a pyproject, or (where the code keeps none) the one file
that holds it. A failure reads "document says X, code says Y (file)". An id with no mapping fails, and
so does a mapping no document uses.

Adding a fact: wrap it in the page, add one line to `FACTS`. If the code has the value only as a
literal in a function body, give it a named module constant first.
"""

from __future__ import annotations

import ast
import dataclasses
import html
import importlib.util
import inspect
import re
import sys
import tomllib
from collections.abc import Callable
from html.parser import HTMLParser
from pathlib import Path
from types import ModuleType
from typing import Any

import nanoapp_core
import nanoapp_sdk
import nanoapp_sdk.transport.protocol
import pytest
from nanoapp_core import (
    bench,
    datafolder,
    export,
    instruments,
    names,
    record,
    runner,
    runqueue,
    samples,
    settings,
    sources,
    table,
    updates,
)
from nanoapp_core.live import LiveBench, limits
from nanoapp_sdk.tooling import manifest_model as _manifest_model

from nanoapp.bridges import plugins as plugins_bridge
from nanoapp.bridges.run import leave as run_bridge
from nanoapp.bridges import shell

REPO = Path(__file__).resolve().parent.parent.parent
SPECS = REPO / "specs"
DOCUMENTS = ("tech_stack", "roadmap", "constitution")
CI = REPO / ".github" / "workflows" / "ci.yml"
THEME = REPO / "src/nanoapp/qml/NanoApp/Theme/Theme.qml"
CORE = REPO / "packages" / "nanoapp-core" / "src" / "nanoapp_core"

Found = list[tuple[Any, str]]  # every (value, where) a fact must equal


def _load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, REPO / "scripts" / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


build_installers = _load("build_installers")
build_zip = _load("build_zip")
package_manifests = _load("package_manifests")


def _toml(path: Path) -> dict[str, Any]:
    return tomllib.loads(path.read_text(encoding="utf-8"))


def _default(function: Callable[..., Any], parameter: str) -> Any:
    return inspect.signature(function).parameters[parameter].default


def _field(cls: type, name: str) -> Any:
    return {f.name: f.default for f in dataclasses.fields(cls)}[name]


def _theme(token: str) -> Found:
    found = re.search(
        rf"readonly property int {token}: (\d+)\b", THEME.read_text(encoding="utf-8")
    )
    assert found, f"{token} is not an int token of {THEME.name}"
    return [(int(found[1]), f"Theme.qml {token}")]


def _theme_all(*tokens: str) -> Found:
    return [([_theme(t)[0][0] for t in tokens], "Theme.qml " + ", ".join(tokens))]


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _ci_job(name: str) -> str:
    """The text of one top-level job of ci.yml."""
    found = re.search(
        rf"^  {re.escape(name)}:\n(.*?)(?=^  [\w-]+:\n|\Z)", _text(CI), re.M | re.S
    )
    assert found, f"ci.yml has no job {name}"
    return found[0]


def _ci_test_limits() -> tuple[int, int, int, int]:
    """(timeout, macOS timeout, shards, macOS shards) of the `test-shares` job."""
    job = _ci_job("test-shares")
    timeout = re.search(
        r"timeout-minutes: \$\{\{ matrix\.os == 'macos-latest' && (\d+) \|\| (\d+) \}\}",
        job,
    )
    shards = re.search(
        r"matrix\.shard \}\}/\$\{\{ matrix\.os == 'macos-latest' && (\d+) \|\| (\d+) \}\}",
        job,
    )
    assert timeout and shards, (
        "the test-shares job no longer states its timeout and shards that way"
    )
    return int(timeout[2]), int(timeout[1]), int(shards[2]), int(shards[1])


def _ci_pythons(job: str) -> list[str]:
    found = re.search(r"python: \[([^\]]*)\]", _ci_job(job))
    assert found, f"ci.yml job {job} has no python list"
    return re.findall(r"\d+\.\d+", found[1])


def _version_key(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def _install_pythons() -> Found:
    found: Found = []
    for script in ("install.sh", "install.ps1"):
        for version in re.findall(r"--python['\",\s]+(\d+\.\d+)", _text(REPO / script)):
            found.append((version, script))
    assert found, "the install scripts no longer name a Python"
    return found


def _zip_pattern() -> str:
    """`NanoApp-<v>-<windows|macos|linux>-<arch>.zip`, from `zip_name`'s own parts."""
    name = build_zip.zip_name("<v>")
    system, arch = build_zip.system(), build_zip.arch()
    assert name == f"NanoApp-<v>-{system}-{arch}.zip", name
    systems = [*dict.fromkeys(build_zip._SYSTEMS.values()), "linux"]
    return f"NanoApp-<v>-<{'|'.join(systems)}>-<arch>.zip"


def _brew_tap() -> Found:
    script = REPO / "scripts" / "ci_publish_homebrew.sh"
    tap = re.search(r"github\.com/([\w.-]+/homebrew-[\w.-]+)\.git", _text(script))
    assert tap, "ci_publish_homebrew.sh no longer names the tap"
    return [
        (tap[1], script.name),
        (
            f"{package_manifests.PUBLISHER}/homebrew-nanoapp",
            "package_manifests.PUBLISHER",
        ),
    ]


def _brew_install() -> Found:
    formula = (REPO / "packaging" / "homebrew" / "nanoapp.rb").stem
    owner, tap = _brew_tap()[0][0].split("/")
    return [
        (
            f"brew install {owner}/{tap.removeprefix('homebrew-')}/{formula}",
            "ci_publish_homebrew.sh + nanoapp.rb",
        )
    ]


def _aur() -> Found:
    pkgbuild = REPO / "packaging" / "aur" / "PKGBUILD"
    name = re.search(r"^pkgname=(\S+)", _text(pkgbuild), re.M)
    assert name, "PKGBUILD has no pkgname"
    publish = _text(REPO / "scripts" / "ci_publish_aur.sh")
    assert f"/{name[1]}.git" in publish, (
        "ci_publish_aur.sh pushes to another repository than PKGBUILD's"
    )
    return [(name[1], "packaging/aur/PKGBUILD")]


def _shipped_plugins() -> Found:
    folders = {p.parent.name for p in (REPO / "plugins").glob("*/pyproject.toml")}
    return [(folders, "plugins/*/pyproject.toml")]


def _qt_package() -> Found:
    dependencies = _toml(REPO / "pyproject.toml")["project"]["dependencies"]
    return [
        (
            [
                re.split(r"[<>=!~ ]", d)[0]
                for d in dependencies
                if d.startswith("pyside6")
            ][0],
            "pyproject.toml",
        )
    ]


def _versions(*paths: str) -> Found:
    return [(_toml(REPO / p)["project"]["version"], p) for p in paths]


APPIMAGE = build_installers.appimage_name("NanoApp-1.0.0-linux-x86_64.zip")


def _fact(value: Any, where: str) -> Found:
    return [(value, where)]


# id -> the code values it must equal, as (value, where) pairs. Lazily evaluated.
FACTS: dict[str, Callable[[], Found]] = {
    # Versions, formats and protocol.
    "python-app": lambda: [
        (
            _toml(REPO / "pyproject.toml")["project"]["requires-python"].removeprefix(
                ">="
            ),
            "pyproject.toml",
        )
    ],
    "python-sdk": lambda: [
        (
            _toml(REPO / "packages/nanoapp-sdk/pyproject.toml")["project"][
                "requires-python"
            ].removeprefix(">="),
            "packages/nanoapp-sdk/pyproject.toml",
        )
    ],
    "install-python": _install_pythons,
    "protocol": lambda: _fact(
        nanoapp_sdk.transport.protocol.PROTOCOL,
        "nanoapp_sdk/transport/protocol.py PROTOCOL",
    ),
    "record-format": lambda: _fact(
        record.RECORD_FORMAT, "nanoapp_core/record.py RECORD_FORMAT"
    ),
    "manifest-format": lambda: _fact(
        _manifest_model.FORMAT, "nanoapp_sdk/tooling/manifest_model.py FORMAT"
    ),
    "sdk-version": lambda: [
        (nanoapp_sdk.__version__, "nanoapp_sdk/__init__.py __version__"),
        *_versions("packages/nanoapp-sdk/pyproject.toml"),
    ],
    "app-version": lambda: [
        (nanoapp_core.__version__, "nanoapp_core/__init__.py __version__"),
        *_versions("pyproject.toml", "packages/nanoapp-core/pyproject.toml"),
    ],
    "licence-app": lambda: [
        (_toml(REPO / "pyproject.toml")["project"]["license"], "pyproject.toml")
    ],
    "licence-sdk": lambda: [
        (
            _toml(REPO / "packages/nanoapp-sdk/pyproject.toml")["project"]["license"],
            "packages/nanoapp-sdk/pyproject.toml",
        )
    ],
    "qt-package": _qt_package,
    "first-party-plugins": _shipped_plugins,
    # Time limits and counts.
    "t-hello": lambda: [
        (
            _field(runner.RunSettings, "hello_timeout"),
            "nanoapp_core/runner.py RunSettings.hello_timeout",
        ),
        (
            _default(instruments.Instruments.__init__, "hello_timeout"),
            "nanoapp_core/instruments.py hello_timeout",
        ),
    ],
    "t-connect": lambda: _fact(
        _field(bench.Instrument, "connect_timeout"),
        "nanoapp_core/bench.py Instrument.connect_timeout",
    ),
    "t-call": lambda: _fact(
        _field(bench.Instrument, "call_timeout"),
        "nanoapp_core/bench.py Instrument.call_timeout",
    ),
    "t-check-every": lambda: _fact(
        _field(bench.Instrument, "check_every"),
        "nanoapp_core/bench.py Instrument.check_every",
    ),
    "t-stop-grace": lambda: _fact(
        _field(runner.RunSettings, "stop_grace"),
        "nanoapp_core/runner.py RunSettings.stop_grace",
    ),
    "t-git": lambda: [
        (
            _default(sources.add_git, "timeout"),
            "nanoapp_core/sources.py add_git(timeout)",
        ),
        (
            _default(sources.update, "timeout"),
            "nanoapp_core/sources.py update(timeout)",
        ),
        (
            plugins_bridge.GIT_TIMEOUT,
            "nanoapp/bridges/plugins.py GIT_TIMEOUT",
        ),
    ],
    "t-update-check": lambda: _fact(
        _default(updates.fetch_releases, "timeout"),
        "nanoapp_core/updates.py fetch_releases(timeout)",
    ),
    "limits-wait-max": lambda: _fact(
        limits._MAX_STEP_DELAY, "nanoapp_core/live/limits.py _MAX_STEP_DELAY"
    ),
    "warning-seconds": lambda: _fact(
        _default(LiveBench.__init__, "warning_seconds"),
        "nanoapp_core/live/bench.py LiveBench(warning_seconds)",
    ),
    "leave-after": lambda: _fact(
        run_bridge.LEAVE_FORCE_AFTER, "nanoapp/bridges/run.py LEAVE_FORCE_AFTER"
    ),
    "series-max": lambda: _fact(
        runqueue.MAX_SERIES, "nanoapp_core/runqueue.py MAX_SERIES"
    ),
    "png-dpi": lambda: _fact(export._DPI, "nanoapp_core/export.py _DPI"),
    # The run record and the data folder.
    "record-common-keys": lambda: _fact(
        list(record.COMMON_KEYS), "nanoapp_core/record.py COMMON_KEYS"
    ),
    "record-ending-keys": lambda: _fact(
        list(record.ENDING_KEYS), "nanoapp_core/record.py ENDING_KEYS"
    ),
    "data-folder": lambda: _fact(
        f"Documents/{names.SystemFolders(Path('s'), Path('l'), Path('Documents')).data.name}/",
        "nanoapp_core/names.py SystemFolders.data",
    ),
    "run-file": lambda: _fact(record.RUN_FILE, "nanoapp_core/record.py RUN_FILE"),
    "points-file": lambda: _fact(table.POINTS, "nanoapp_core/table.py POINTS"),
    "log-file": lambda: _fact(record.LOG, "nanoapp_core/record.py LOG"),
    "journal-file": lambda: _fact(record.JOURNAL, "nanoapp_core/record.py JOURNAL"),
    "inputs-dir": lambda: _fact(
        record.INPUTS_DIR + "/", "nanoapp_core/record.py INPUTS_DIR"
    ),
    "exports-dir": lambda: _fact(
        record.EXPORTS_DIR + "/", "nanoapp_core/record.py EXPORTS_DIR"
    ),
    "settings-file": lambda: [
        (datafolder.SETTINGS, "nanoapp_core/datafolder.py SETTINGS"),
        (settings.SETTINGS_FILE, "nanoapp_core/settings.py SETTINGS_FILE"),
    ],
    "instruments-file": lambda: _fact(
        settings.INSTRUMENTS_FILE, "nanoapp_core/settings.py INSTRUMENTS_FILE"
    ),
    "bench-file": lambda: _fact(
        datafolder._BENCH_FILE, "nanoapp_core/datafolder.py _BENCH_FILE"
    ),
    "plugins-file": lambda: _fact(
        sources.RECORD_FILE, "nanoapp_core/sources.py RECORD_FILE"
    ),
    "samples-file": lambda: _fact(
        samples.SAMPLES_FILE, "nanoapp_core/samples.py SAMPLES_FILE"
    ),
    "damaged-suffix": lambda: [
        (settings.DAMAGED_SUFFIX, "nanoapp_core/settings.py DAMAGED_SUFFIX"),
        (bench.DAMAGED_SUFFIX, "nanoapp_core/bench.py DAMAGED_SUFFIX"),
    ],
    # Install and release names.
    "winget-id": lambda: [
        (package_manifests.PACKAGE_ID, "scripts/package_manifests.py PACKAGE_ID"),
        (updates.WINGET_ID, "nanoapp_core/updates.py WINGET_ID"),
    ],
    "brew-tap": _brew_tap,
    "brew-install": _brew_install,
    "aur-package": _aur,
    "setup-exe": lambda: _fact(
        build_installers.SETUP_NAME, "scripts/build_installers.py SETUP_NAME"
    ),
    "command-file": lambda: _fact(
        build_installers.COMMAND_NAME, "scripts/build_installers.py COMMAND_NAME"
    ),
    "shell-installer": lambda: _fact(
        build_installers.SHELL_NAME, "scripts/build_installers.py SHELL_NAME"
    ),
    "zip-name": lambda: _fact(_zip_pattern(), "scripts/build_zip.py zip_name"),
    "appimage-arch": lambda: _fact(
        APPIMAGE.removeprefix("NanoApp-1.0.0-").removesuffix(".AppImage"),
        "scripts/build_installers.py appimage_name",
    ),
    # CI.
    "ci-test-timeout": lambda: _fact(
        _ci_test_limits()[0], ".github/workflows/ci.yml test-shares timeout-minutes"
    ),
    "ci-test-timeout-macos": lambda: _fact(
        _ci_test_limits()[1], ".github/workflows/ci.yml test-shares timeout-minutes"
    ),
    "ci-shards": lambda: _fact(
        _ci_test_limits()[2], ".github/workflows/ci.yml test-shares shards"
    ),
    "ci-shards-macos": lambda: _fact(
        _ci_test_limits()[3], ".github/workflows/ci.yml test-shares shards"
    ),
    "ci-sdk-python-min": lambda: _fact(
        min(_ci_pythons("sdk"), key=_version_key), ".github/workflows/ci.yml sdk python"
    ),
    "ci-sdk-python-max": lambda: _fact(
        max(_ci_pythons("sdk"), key=_version_key), ".github/workflows/ci.yml sdk python"
    ),
    "ci-plugin-python-min": lambda: _fact(
        min(_ci_pythons("plugin"), key=_version_key),
        ".github/workflows/ci.yml plugin python",
    ),
    "ci-plugin-python-max": lambda: _fact(
        max(_ci_pythons("plugin"), key=_version_key),
        ".github/workflows/ci.yml plugin python",
    ),
    # The look.
    "theme-text-sizes": lambda: _theme_all(
        "textDisplay", "textCardTitle", "textName", "textBody", "textDetail", "textCaps"
    ),
    "theme-radii": lambda: _theme_all("radiusSmall", "radiusMedium", "radiusLarge"),
    "theme-control-height": lambda: _theme("controlHeight"),
    "theme-grid": lambda: _theme("space1"),
    "theme-selection-ring": lambda: _theme("selectionRingWidth"),
    "theme-focus-ring": lambda: _theme("focusWidth"),
    "theme-duration-fast": lambda: _theme("durationFast"),
    "theme-duration-normal": lambda: _theme("durationNormal"),
    "theme-target-size": lambda: _theme("controlHeightSmall"),
    "window-width": lambda: _fact(
        shell.DEFAULT_SIZE[0], "nanoapp/bridges/shell.py DEFAULT_SIZE"
    ),
    "window-height": lambda: _fact(
        shell.DEFAULT_SIZE[1], "nanoapp/bridges/shell.py DEFAULT_SIZE"
    ),
    "window-min-width": lambda: _theme("windowMinWidth"),
    "window-min-height": lambda: _theme("windowMinHeight"),
}


class _Anchors(HTMLParser):
    """The `data-fact` spans of a page: (id, the text the span shows)."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.found: list[tuple[str, str]] = []
        self._open: list[
            tuple[str, list[str]]
        ] = []  # (id, text so far), innermost last
        self._depth: list[int] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        fact = dict(attrs).get("data-fact")
        if tag == "span" and fact is not None:
            self._open.append((fact, []))
            self._depth.append(0)
        elif self._depth and tag == "span":
            self._depth[-1] += 1

    def handle_endtag(self, tag: str) -> None:
        if tag != "span" or not self._open:
            return
        if self._depth[-1]:
            self._depth[-1] -= 1
            return
        fact, parts = self._open.pop()
        self._depth.pop()
        self.found.append((fact, "".join(parts)))

    def handle_data(self, data: str) -> None:
        for _, parts in self._open:
            parts.append(data)


def _anchors(document: str) -> list[tuple[str, str]]:
    parser = _Anchors()
    parser.feed(_text(SPECS / f"{document}.html"))
    parser.close()
    return parser.found


ANCHORS = [(doc, fact, shown) for doc in DOCUMENTS for fact, shown in _anchors(doc)]
NUMBERS = {"two": "2", "six": "6"}


def _tokens(shown: str) -> list[str]:
    return [t for t in re.findall(r"[\w.\-]+", shown) if t != "and"]


def _says(shown: str, value: Any) -> bool:
    """Whether the page's text states `value`; lists and sets are read word by word."""
    shown = html.unescape(shown).strip()
    if isinstance(value, (set, frozenset)):
        return set(_tokens(shown)) == {str(v) for v in value}
    if isinstance(value, (list, tuple)):
        return _tokens(shown) == [str(v) for v in value]
    if isinstance(value, float):
        value = f"{value:g}"
    return NUMBERS.get(shown, shown) == str(value)


@pytest.mark.parametrize(
    ("document", "fact", "shown"), ANCHORS, ids=[f"{d}:{f}" for d, f, _ in ANCHORS]
)
def test_the_document_states_what_the_code_says(
    document: str, fact: str, shown: str
) -> None:
    assert fact in FACTS, (
        f"{document}.html: data-fact {fact!r} has no mapping in tests/rules/test_spec_facts.py"
    )
    for value, where in FACTS[fact]():
        assert _says(shown, value), (
            f"{document}.html: fact {fact!r}: document says {shown.strip()!r}, code says {value!r} ({where})"
        )


def test_every_mapping_is_used_by_a_document() -> None:
    used = {fact for _, fact, _ in ANCHORS}
    assert sorted(set(FACTS) - used) == [], (
        "mapped but in no document: remove the mapping or restore the anchor"
    )


# The record's key lists are constants; the runner's own code must agree with them.


def _runner_tree() -> ast.Module:
    return ast.parse(_text(CORE / "runner.py"))


def test_the_runner_starts_a_record_with_the_common_keys() -> None:
    starts = [
        {k.value for k in node.keys if isinstance(k, ast.Constant)}
        for node in ast.walk(_runner_tree())
        if isinstance(node, ast.Dict)
        and {"in_name", "made_by"}
        <= {k.value for k in node.keys if isinstance(k, ast.Constant)}
    ]
    assert len(starts) == 1, "the runner builds the record's first keys in one dict"
    assert starts[0] == set(record.COMMON_KEYS) | {"error"}, (
        f"runner.py starts a record with {sorted(starts[0])}; record.COMMON_KEYS says {list(record.COMMON_KEYS)}"
    )


def test_the_runner_ends_a_record_with_the_ending_keys() -> None:
    closes = [
        {kw.arg for kw in node.keywords if kw.arg}
        for node in ast.walk(_runner_tree())
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "close"
        and {"state", "ended"} <= {kw.arg for kw in node.keywords}
    ]
    assert len(closes) == 1, "the runner closes the record in one call"
    assert closes[0] - {"source"} <= set(record.ENDING_KEYS), (
        f"runner.py ends a record with {sorted(closes[0])}; record.ENDING_KEYS says {list(record.ENDING_KEYS)}"
    )
