"""scripts/once_more.py: a few failed tests are run once more; one that then passes is flaky."""

import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
SCRIPT = REPO / "scripts" / "once_more.py"

# Fails on its first run in a folder and passes after.
FLAKY = """
from pathlib import Path

def test_flaky():
    mark = Path("ran-once")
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


def _once_more():
    sys.path.insert(0, str(REPO / "scripts"))
    try:
        import once_more
    finally:
        sys.path.remove(str(REPO / "scripts"))
    return once_more


def test_split_balances_the_seconds_and_never_splits_a_file():
    seconds = {"a.py": 10.0, "b.py": 6.0, "c.py": 5.0, "d.py": 4.0, "e.py": 1.0}
    groups = _once_more().split(seconds, 2)
    assert groups == [["a.py", "d.py"], ["b.py", "c.py", "e.py"]]
    assert sorted(f for g in groups for f in g) == sorted(seconds)
    assert groups == _once_more().split(dict(reversed(seconds.items())), 2)


def test_split_into_one_chunk_or_more_chunks_than_files():
    seconds = {"b.py": 1.0, "a.py": 1.0}
    assert _once_more().split(seconds, 1) == [["a.py", "b.py"]]
    assert _once_more().split(seconds, 5) == [["a.py"], ["b.py"]]
    assert _once_more().split({}, 3) == []


def test_chunks_run_every_file_and_the_failures_of_all_run_once_more(tmp_path):
    folder = _project(tmp_path, broken=BROKEN, flaky=FLAKY, fine=FINE)
    done = _run(folder, "--chunks", "3")
    assert done.returncode == 1, done.stdout
    assert "chunk 3 of 3" in done.stdout
    assert (folder / "runs").read_text() == "2"  # failed in its chunk, then again
    assert (folder / "ran-once").exists()


def test_a_chunked_run_passes_a_flaky_test(tmp_path):
    folder = _project(tmp_path, flaky=FLAKY, fine=FINE)
    done = _run(folder, "--chunks", "2")
    assert done.returncode == 0, done.stdout
    assert "flaky" in done.stdout


def test_chunks_refuse_arguments_that_name_a_test_path(tmp_path):
    folder = _project(tmp_path, fine=FINE)
    done = _run(folder, "--chunks", "2", "test_fine.py")
    assert done.returncode == 2
    assert "name no test path" in done.stderr


def test_every_xdist_group_is_declared_in_one_file():
    # --chunks keeps files whole: a group declared in two files could land in two chunks.
    import re

    files: dict[str, set[str]] = {}
    for path in REPO.glob("**/test_*.py"):
        if ".venv" in path.parts or "old" in path.parts:
            continue
        text = path.read_text("utf-8")
        for name in re.findall(r"xdist_group\(\s*[\"']([^\"']+)", text):
            files.setdefault(name, set()).add(str(path))
    assert {n: f for n, f in files.items() if len(f) > 1} == {}
