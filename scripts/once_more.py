"""Run pytest; when a few tests fail, run just those once more.

CI's shared runners are slower and busier than a desk: a test that waits on another process
sometimes runs out of time there and passes when run again. A failure that passes the second
time is reported as flaky (a warning on the pull request and a line in the job's summary) and
the run passes. A failure that fails again, more than ``--most`` failures, or any exit code
other than "tests failed" fails the run, as plain pytest would.

    python scripts/once_more.py [--most N] -- PYTEST_ARGS...

The second run leaves out the CI share (``NANOAPP_TEST_SHARD``: the failures are this share's
already) and the durations file (the first run's is the one kept), and appends to the coverage
data instead of starting it again.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

TESTS_FAILED = 1  # pytest.ExitCode.TESTS_FAILED
LAST_FAILED = Path(".pytest_cache") / "v" / "cache" / "lastfailed"


def again(args: list[str]) -> list[str]:
    """The pytest arguments of the second run: only the last failures, coverage appended."""
    out = [*args, "--lf", "--lfnf", "none"]
    if (
        any(a == "--cov" or a.startswith("--cov=") for a in args)
        and "--cov-append" not in args
    ):
        out.append("--cov-append")
    return out


def _pytest(args: list[str], env: dict[str, str] | None = None) -> int:
    return subprocess.run([sys.executable, "-m", "pytest", *args], env=env).returncode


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
    parser.add_argument("pytest_args", nargs=argparse.REMAINDER)
    ns = parser.parse_args(argv)
    sys.stdout.reconfigure(line_buffering=True)  # its lines between pytest's, in order
    args = ns.pytest_args[1:] if ns.pytest_args[:1] == ["--"] else ns.pytest_args

    # A clear cache: the failures counted are this run's, not an earlier one's.
    code = _pytest([*args, "--cache-clear"])
    if code != TESTS_FAILED:
        return code
    failed = _failures()
    if not failed or len(failed) > ns.most:
        print(
            f"once_more: {len(failed)} failures recorded, at most {ns.most} are run again: not run again"
        )
        return code
    print(f"once_more: running {len(failed)} failed test(s) once more")
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in ("NANOAPP_TEST_SHARD", "NANOAPP_TEST_DURATIONS")
    }
    code = _pytest(again(args), env)
    if code == 0:
        _report(failed)
    return code


if __name__ == "__main__":
    sys.exit(main())
