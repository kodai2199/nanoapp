"""The verdict of one required check "Tests (<os>)", from the share jobs of its own system only.
python scripts/ci_gate.py (in the `tests` job of ci.yml, once per system)
Reads OS, SHARES (the result of the whole `test-shares` matrix, the fallback), COVERAGE, GH_TOKEN,
GITHUB_REPOSITORY, GITHUB_RUN_ID and GITHUB_RUN_ATTEMPT.
The matrix result mixes the systems: one macOS share that never got a runner (GitHub: "The job was not
acquired by Runner of type hosted even after multiple attempts") made it "cancelled" and failed the Linux
and Windows checks too. A run cancelled by a newer one never gets here: the job's `if` is `!cancelled()`.
Standard library only; talks GitHub through the `gh` CLI.
"""

import json
import os
import re
import subprocess
import sys

LEG = re.compile(r"^Tests \((?P<system>[^,()]+), \d+/\d+\)$")
LINUX = "ubuntu-latest"


def own_legs(jobs: list[dict], system: str) -> list[str]:
    """The conclusions of `system`'s share jobs ("" while one still has none)."""
    legs = []
    for job in jobs:
        found = LEG.match(job.get("name", ""))
        if found and found.group("system") == system:
            legs.append(job.get("conclusion") or "")
    return legs


def verdict(
    system: str, legs: list[str], shares: str, coverage: str
) -> tuple[bool, str]:
    """(passed, why). `legs` are `own_legs`; `shares` and `coverage` the needed jobs' results."""
    if not legs:
        # The jobs could not be listed: the matrix as a whole is all there is to go by.
        return (
            shares == "success",
            f"No share jobs listed for {system}; the whole matrix: {shares}.",
        )
    total = len(legs)
    failed = sum(1 for leg in legs if leg in ("failure", "timed_out"))
    if failed:
        return False, f"{failed} of {total} shares on {system} failed."
    unfinished = sorted({leg or "none" for leg in legs if leg != "success"})
    if unfinished:
        return False, (
            f"Shares on {system} did not run to the end ({', '.join(unfinished)}), "
            "usually no runner was free: re-run the failed jobs."
        )
    if system == LINUX and coverage != "success":
        return False, f"All {total} shares passed, but coverage: {coverage}."
    return True, f"All {total} shares on {system} passed."


def listed_jobs() -> list[dict]:
    """This run attempt's jobs, name and conclusion; empty when GitHub does not answer."""
    path = (
        f"repos/{os.environ['GITHUB_REPOSITORY']}/actions/runs/{os.environ['GITHUB_RUN_ID']}"
        f"/attempts/{os.environ.get('GITHUB_RUN_ATTEMPT', '1')}/jobs"
    )
    try:
        done = subprocess.run(
            ["gh", "api", "--paginate", path, "--jq", ".jobs[] | {name, conclusion}"],
            capture_output=True,
            text=True,
            check=True,
        )
    except (subprocess.CalledProcessError, KeyError, OSError):
        return []
    return [json.loads(line) for line in done.stdout.splitlines() if line.strip()]


def main() -> int:
    system = os.environ["OS"]
    passed, why = verdict(
        system,
        own_legs(listed_jobs(), system),
        os.environ.get("SHARES", ""),
        os.environ.get("COVERAGE", ""),
    )
    print(why if passed else f"::error::{why}")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
