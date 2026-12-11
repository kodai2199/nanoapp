"""`nanoapp --self-test` (M7 step 5, R4): one real run of the transfer curve, and each stage's failure with fakes.

The real run builds the plugins' environments, so it takes a while and keeps to one worker.
Nothing here reads or writes a real home folder: the self-test works in a temporary folder.
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from nanoapp import selftest


@pytest.fixture
def lines() -> list[str]:
    return []


@pytest.mark.xdist_group("selftest")
def test_the_self_test_runs_the_transfer_curve_for_real(
    lines: list[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(
        "TMPDIR", str(tmp_path)
    )  # the temporary folder is made, and removed, here
    monkeypatch.setattr(tempfile, "tempdir", None)
    assert selftest.run(out=lines.append) == 0, lines
    assert [line.split(" (")[0].split(":")[0] for line in lines] == [
        "uv found",
        "plugins found",
        "environments ready",
        "run finished",
    ]
    assert lines[-1].startswith("run finished: ") and lines[-1].endswith(" points")
    assert int(lines[-1].split()[2]) > 0
    assert list(tmp_path.iterdir()) == [], "the temporary folder is removed"


def fake_stages(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every stage passes, without a process; a test breaks one."""
    monkeypatch.setattr(selftest, "_check_uv", lambda: "uv found")
    monkeypatch.setattr(selftest, "_plugin_folders", lambda settings: [])
    monkeypatch.setattr(
        selftest, "_find_plugins", lambda folders: ("plugins found (2)", [])
    )
    monkeypatch.setattr(selftest, "_prepare", lambda needed: "environments ready")
    monkeypatch.setattr(
        selftest, "_execute", lambda folders, work: "run finished: 5 points"
    )


def test_every_stage_prints_its_line(
    lines: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_stages(monkeypatch)
    assert selftest.run(out=lines.append) == 0
    assert lines == [
        "uv found",
        "plugins found (2)",
        "environments ready",
        "run finished: 5 points",
    ]


def boom(reason: str):
    def stage(*args: object) -> str:
        raise selftest._Failed(reason)

    return stage


@pytest.mark.parametrize(
    ("name", "stage", "word"),
    [
        ("_check_uv", "uv", "no uv"),
        ("_find_plugins", "plugins", "no plugin"),
        ("_prepare", "environments", "no environment"),
        ("_execute", "run", "no run"),
    ],
)
def test_a_failing_stage_is_named_and_stops_the_rest(
    lines: list[str], monkeypatch: pytest.MonkeyPatch, name: str, stage: str, word: str
) -> None:
    fake_stages(monkeypatch)
    monkeypatch.setattr(selftest, name, boom(word))
    assert selftest.run(out=lines.append) == 1
    assert lines[-1] == f"self-test failed at {stage}: {word}"
    assert not any(line.startswith("run finished") for line in lines)


def test_an_unexpected_error_is_one_line_not_a_traceback(
    lines: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_stages(monkeypatch)

    def bad(folders: object, work: object) -> str:
        raise RuntimeError("disk\nfull")

    monkeypatch.setattr(selftest, "_execute", bad)
    assert selftest.run(out=lines.append) == 1
    assert lines[-1] == "self-test failed at run: RuntimeError: disk full"


def test_the_temporary_folder_is_removed_after_a_failure(
    lines: list[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TMPDIR", str(tmp_path))
    monkeypatch.setattr(tempfile, "tempdir", None)
    fake_stages(monkeypatch)
    monkeypatch.setattr(selftest, "_execute", boom("no run"))
    assert selftest.run(out=lines.append) == 1
    assert list(tmp_path.iterdir()) == []


def test_a_missing_uv_says_so(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(selftest.environments, "find_uv", lambda: "/nowhere/uv")
    with pytest.raises(selftest._Failed, match="uv not found"):
        selftest._check_uv()


def test_a_plugin_that_is_missing_or_unusable_is_named(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Found:
        def __init__(self, name: str, problem: str | None = None) -> None:
            self.name, self.problem = name, problem

    monkeypatch.setattr(
        selftest.plugins, "find", lambda folders: [Found("sim-source-meter")]
    )
    with pytest.raises(selftest._Failed, match="transfer-curve not found"):
        selftest._find_plugins([])
    monkeypatch.setattr(
        selftest.plugins,
        "find",
        lambda folders: [
            Found("sim-source-meter"),
            Found("transfer-curve", "no\nlock"),
        ],
    )
    with pytest.raises(
        selftest._Failed, match="transfer-curve cannot be used: no lock"
    ):
        selftest._find_plugins([])


def test_an_environment_that_cannot_be_built_is_named(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Found:
        name = "sim-source-meter"
        folder = Path("/nowhere")

    def refuse(name: str, folder: Path) -> Path:
        raise selftest.environments.EnvironmentProblem(name, "build-failed", "it broke")

    monkeypatch.setattr(selftest.environments, "ensure", refuse)
    with pytest.raises(
        selftest._Failed, match="environment of sim-source-meter: it broke"
    ):
        selftest._prepare([Found()])  # type: ignore[list-item]


def test_a_run_that_did_not_finish_gives_the_last_word_of_the_core(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuses(argv: list[str]) -> int:
        print("one line\nerror: no such thing")
        return 1

    monkeypatch.setattr(selftest.cli, "main", refuses)
    with pytest.raises(selftest._Failed, match=r"exit 1\): error: no such thing"):
        selftest._execute([], tmp_path)


def test_a_run_folder_without_points_fails(tmp_path: Path) -> None:
    with pytest.raises(selftest._Failed, match="expected one run folder, found 0"):
        selftest._points(tmp_path)


def test_the_command_line_prints_stages_and_a_failure_on_stderr(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from nanoapp.app import main

    def failing(*, out: object) -> int:
        out("uv found")  # type: ignore[operator]
        out("self-test failed at plugins: nothing")  # type: ignore[operator]
        return 1

    monkeypatch.setattr(selftest, "run", failing)
    assert main(["--self-test"]) == 1
    out, err = capsys.readouterr()
    assert out == "uv found\n"
    assert err == "self-test failed at plugins: nothing\n"


def test_finding_the_plugins_does_not_import_qt(tmp_path: Path) -> None:
    code = (
        "import sys\n"
        "from pathlib import Path\n"
        "from nanoapp import selftest\n"
        "folders = selftest._plugin_folders(Path(sys.argv[1]))\n"
        "assert any(f.name == 'plugins' for f in folders), folders\n"
        "assert 'PySide6' not in sys.modules\n"
    )
    done = subprocess.run(
        [sys.executable, "-c", code, str(tmp_path)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert done.returncode == 0, done.stderr[-400:]
