"""scripts/once_more.py: a few failed tests are run once more; one that then passes is flaky."""

import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
SCRIPT = REPO / "scripts" / "once_more.py"

# Fails on its first run in a folder and passes after; writes the share it saw to seen-share.
FLAKY = """
import os
from pathlib import Path

def test_flaky():
    mark = Path("ran-once")
    Path("seen-share").write_text(os.environ.get("NANOAPP_TEST_SHARD", ""))
    first = not mark.exists()
    mark.write_text("")
    assert not first
"""
BROKEN = """
from pathlib import Path

def test_broken():
    runs = Path("runs")
    runs.write_text(str(int(runs.read_text() or "0") + 1) if runs.exists() else "1")
    assert False
"""
FINE = "def test_fine():\n    pass\n"


def _run(
    folder: Path, *args: str, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess:
    base = {
        k: v for k, v in os.environ.items() if not k.startswith(("GITHUB_", "PYTEST_"))
    }
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args, "--", "-q"],
        cwd=folder,
        env={**base, **(env or {})},
        capture_output=True,
        text=True,
        timeout=120,
    )


def _project(tmp_path: Path, **files: str) -> Path:
    (tmp_path / "pytest.ini").write_text("[pytest]\n")
    for name, body in files.items():
        (tmp_path / f"test_{name}.py").write_text(body)
    return tmp_path


def test_a_test_that_passes_when_run_again_passes_the_run_and_is_named_flaky(tmp_path):
    folder = _project(tmp_path, flaky=FLAKY, fine=FINE)
    summary = tmp_path / "summary.md"
    done = _run(
        folder, env={"GITHUB_ACTIONS": "true", "GITHUB_STEP_SUMMARY": str(summary)}
    )
    assert done.returncode == 0, done.stdout
    assert "::warning title=Flaky test::test_flaky.py::test_flaky" in done.stdout
    assert "`test_flaky.py::test_flaky`" in summary.read_text()


def test_the_second_run_is_of_the_failures_only_and_outside_the_share(tmp_path):
    folder = _project(tmp_path, flaky=FLAKY, fine=FINE)
    done = _run(folder, env={"NANOAPP_TEST_SHARD": "1/1"})
    assert done.returncode == 0, done.stdout
    assert "1 passed" in done.stdout.split("once more")[-1]
    assert (folder / "seen-share").read_text() == ""


def test_a_test_that_fails_again_fails_the_run(tmp_path):
    folder = _project(tmp_path, broken=BROKEN)
    done = _run(folder)
    assert done.returncode == 1
    assert (folder / "runs").read_text() == "2"
    assert "Flaky" not in done.stdout


def test_more_failures_than_the_most_are_not_run_again(tmp_path):
    folder = _project(tmp_path, broken=BROKEN, flaky=FLAKY)
    done = _run(folder, "--most", "1")
    assert done.returncode == 1
    assert (folder / "runs").read_text() == "1"


def test_failures_of_an_earlier_run_are_not_counted(tmp_path):
    folder = _project(tmp_path, broken=BROKEN)
    _run(folder)
    (folder / "test_broken.py").write_text(FINE.replace("test_fine", "test_broken"))
    (folder / "test_flaky.py").write_text(FLAKY)
    done = _run(folder, "--most", "1")
    assert done.returncode == 0, done.stdout


def test_a_run_that_passes_or_cannot_start_is_run_once(tmp_path):
    folder = _project(tmp_path, fine=FINE)
    assert _run(folder).returncode == 0
    usage = subprocess.run(
        [sys.executable, str(SCRIPT), "--", "--no-such-option"],
        cwd=folder,
        capture_output=True,
        text=True,
    )
    assert usage.returncode == 4


def test_the_second_run_appends_to_the_coverage():
    sys.path.insert(0, str(REPO / "scripts"))
    try:
        import once_more
    finally:
        sys.path.remove(str(REPO / "scripts"))
    assert once_more.again(["-n", "auto", "--cov", "--cov-report="]) == [
        "-n", "auto", "--cov", "--cov-report=", "--lf", "--lfnf", "none", "--cov-append",
    ]  # fmt: skip
    assert once_more.again(["-q"]) == ["-q", "--lf", "--lfnf", "none"]
