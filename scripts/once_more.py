"""Run pytest; when a few tests fail, run just those once more.

CI's shared runners are slower and busier than a desk: a test that waits on another process
sometimes runs out of time there and passes when run again. A failure that passes the second
time is reported as flaky (a warning on the pull request and a line in the job's summary) and
the run passes. A failure that fails again, more than ``--most`` failures, or any exit code
other than "tests failed" fails the run, as plain pytest would.

    python scripts/once_more.py [--most N] [--chunks N] -- PYTEST_ARGS...

The second run leaves out the durations file (the first run's is the one kept), and appends to
the coverage data instead of starting it again.

``--chunks N`` runs the test files the arguments select in N groups, one pytest run (so fresh
xdist workers) each: Qt keeps memory per app instance for the life of its process, and one run
of the whole suite grows each worker past what a CI runner has. The groups are balanced by the
seconds in tests/durations.json. A file is never split, which also keeps whole every
``xdist_group`` (groups are declared per file: tests/rules checks it). The failures of all the
groups are run once more together.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SECONDS = 0.05  # a test with no recorded time
TESTS_FAILED = 1  # pytest.ExitCode.TESTS_FAILED
LAST_FAILED = Path(".pytest_cache") / "v" / "cache" / "lastfailed"


def again(args: list[str]) -> list[str]:
    """The pytest arguments of the second run: only the last failures, coverage appended."""
    return _with_cov_append([*args, "--lf", "--lfnf", "none"])


def _with_cov_append(args: list[str]) -> list[str]:
    """``args``, with coverage appended to the data instead of started again."""
    if (
        any(a == "--cov" or a.startswith("--cov=") for a in args)
        and "--cov-append" not in args
    ):
        return [*args, "--cov-append"]
    return args


def _pytest(args: list[str], env: dict[str, str] | None = None) -> int:
    return subprocess.run([sys.executable, "-m", "pytest", *args], env=env).returncode


def split(seconds: dict[str, float], chunks: int) -> list[list[str]]:
    """The files in ``chunks`` groups of about equal seconds (``{file: seconds}``): the slowest
    file goes to the lightest group so far, ties by name, so the same input splits the same way.
    A file is never split. Groups left empty are dropped; each group's files are sorted."""
    groups: list[list[str]] = [[] for _ in range(chunks)]
    load = [0.0] * chunks
    for name in sorted(seconds, key=lambda n: (-seconds[n], n)):
        i = min(range(chunks), key=lambda g: (load[g], g))
        groups[i].append(name)
        load[i] += seconds[name]
    return [sorted(g) for g in groups if g]


def _file_seconds(args: list[str]) -> dict[str, float]:
    """{test file: recorded seconds of the tests the arguments select}, from a collect-only run."""
    env = {k: v for k, v in os.environ.items() if k != "NANOAPP_TEST_DURATIONS"}
    extra = ["--no-cov"] if any(a.startswith("--cov") for a in args) else []
    # Another -q or -v would change the node-id lines to "file: count" or a tree.
    args = [a for a in args if not re.fullmatch(r"-[qv]+|--quiet|--verbose", a)]
    run = subprocess.run(
        [sys.executable, "-m", "pytest", *args, "--co", "-q", "-n", "0", *extra],
        env=env,
        capture_output=True,
        text=True,
    )
    try:
        recorded = json.loads((ROOT / "tests" / "durations.json").read_text("utf-8"))
        recorded = recorded.get(sys.platform, {})
    except OSError, ValueError:
        recorded = {}
    out: dict[str, float] = {}
    for line in run.stdout.splitlines():
        if "::" in line:
            name = line.split("::", 1)[0]
            out[name] = out.get(name, 0.0) + recorded.get(line, DEFAULT_SECONDS)
    if run.returncode and not out:
        sys.stdout.write(run.stdout + run.stderr)
    return out


def _chunked(args: list[str], chunks: int) -> tuple[int, list[str]]:
    """Run each group of files in its own pytest run: (exit code, the failures of all of them)."""
    files = _file_seconds(args)
    if not files:  # nothing collected or a collection error: plain pytest reports it
        return _pytest([*args, "--cache-clear"]), _failures()
    groups = split(files, chunks)
    target = os.environ.get("NANOAPP_TEST_DURATIONS")
    durations: dict[str, float] = {}
    failed: list[str] = []
    code = 0
    for i, group in enumerate(groups, 1):
        print(f"once_more: chunk {i} of {len(groups)}: {len(group)} file(s)")
        env = dict(os.environ)
        part = f"{target}.chunk{i}" if target else None
        if part:
            env["NANOAPP_TEST_DURATIONS"] = part
        run_args = [*args, "--cache-clear", *group]
        run_code = _pytest(run_args if i == 1 else _with_cov_append(run_args), env)
        if part and Path(part).is_file():
            durations.update(json.loads(Path(part).read_text("utf-8")))
            Path(part).unlink()
        if run_code == TESTS_FAILED:
            code = TESTS_FAILED
            failed += _failures()
        elif run_code:
            return run_code, []
    if target:
        Path(target).write_text(
            json.dumps(dict(sorted(durations.items())), indent=1) + "\n", "utf-8"
        )
    return code, sorted(set(failed))


def _failures() -> list[str]:
    try:
        return sorted(json.loads(LAST_FAILED.read_text("utf-8")))
    except OSError, ValueError:
        return []


def _report(flaky: list[str]) -> None:
    for nodeid in flaky:
        print(f"once_more: flaky, passed when run again: {nodeid}")
        if os.environ.get("GITHUB_ACTIONS") == "true":
            print(
                f"::warning title=Flaky test::{nodeid} failed, then passed when run again"
            )
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write("### Flaky tests: failed, then passed when run again\n\n")
            f.writelines(f"- `{nodeid}`\n" for nodeid in flaky)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--most", type=int, default=5, help="run again only up to this many failures"
    )
    parser.add_argument(
        "--chunks",
        type=int,
        default=1,
        help="run the test files in this many pytest runs",
    )
    parser.add_argument("pytest_args", nargs=argparse.REMAINDER)
    ns = parser.parse_args(argv)
    sys.stdout.reconfigure(line_buffering=True)  # its lines between pytest's, in order
    args = ns.pytest_args[1:] if ns.pytest_args[:1] == ["--"] else ns.pytest_args

    # A clear cache: the failures counted are this run's, not an earlier one's.
    if ns.chunks > 1:
        named = [
            a
            for a in args
            if not a.startswith("-") and (a in ("::",) or "::" in a or Path(a).exists())
        ]
        if named:
            parser.error(
                f"--chunks needs pytest arguments that name no test path: {named}"
            )
        code, failed = _chunked(args, ns.chunks)
    else:
        code = _pytest([*args, "--cache-clear"])
        failed = _failures() if code == TESTS_FAILED else []
    if code != TESTS_FAILED:
        return code
    if not failed or len(failed) > ns.most:
        print(
            f"once_more: {len(failed)} failures recorded, at most {ns.most} are run again: not run again"
        )
        return code
    print(f"once_more: running {len(failed)} failed test(s) once more")
    env = {k: v for k, v in os.environ.items() if k != "NANOAPP_TEST_DURATIONS"}
    # Chunked: the cache holds only the last chunk's failures, so name the tests.
    code = _pytest(
        _with_cov_append([*args, *failed]) if ns.chunks > 1 else again(args), env
    )
    if code == 0:
        _report(failed)
    return code


if __name__ == "__main__":
    sys.exit(main())
