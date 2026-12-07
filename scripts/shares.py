"""Duration-balanced shares of the test suite for CI (tests/durations.json).

python scripts/shares.py merge DIR [--into tests/durations.json]

CI splits the tests into shares that run on separate machines (root `conftest.py`, NANOAPP_TEST_SHARD=k/n).
Each share job records every test's seconds (NANOAPP_TEST_DURATIONS) in `durations-<RunnerOS>-<share>.json`
and uploads it as an artifact; `merge` reads those files, found anywhere under DIR (an artifact download
nests one folder each), and writes them as {platform: {nodeid: seconds}} where the platform is a
`sys.platform` value. `share` then deals the tests out longest first, so the shares take about the same time.
Standard library only, and it parses on Python 3.11: the root `conftest.py` imports it, and the SDK's test run
loads that on 3.11.
"""

import argparse
import json
import statistics
import sys
from pathlib import Path

PLATFORMS = {"Linux": "linux", "Windows": "win32", "macOS": "darwin"}
DEFAULT_INTO = Path(__file__).resolve().parent.parent / "tests" / "durations.json"


def share(nodeids: list[str], k: int, n: int, durations: dict[str, float]) -> set[str]:
    """The k-th (from 1) of n shares of `nodeids`, balanced by `durations`.

    Longest first, each test goes to the share with the least total so far (ties to the lowest
    index). A test with no recorded duration counts as the median of the recorded ones among
    `nodeids` (1.0 when none is). The result does not depend on the order of `nodeids`.
    """
    if not 1 <= k <= n:
        raise ValueError(f"share {k} of {n}: k must be 1 to n")
    known = [durations[nodeid] for nodeid in nodeids if nodeid in durations]
    guess = statistics.median(known) if known else 1.0
    weighted = sorted((-durations.get(nodeid, guess), nodeid) for nodeid in nodeids)
    totals = [0.0] * n
    kept: set[str] = set()
    for minus, nodeid in weighted:
        i = min(range(n), key=lambda j: (totals[j], j))
        totals[i] -= minus
        if i == k - 1:
            kept.add(nodeid)
    return kept


def quick(
    nodeids: list[str], durations: dict[str, float], over: float = 1.0
) -> set[str]:
    """The tests that took at most ``over`` seconds in CI, and those with no recorded time (new ones):
    what ``pytest --quick`` keeps. The slower ones are left to CI."""
    return {nodeid for nodeid in nodeids if durations.get(nodeid, 0.0) <= over}


def merge(paths) -> dict[str, dict[str, float]]:
    """{platform: {nodeid: seconds}} from files named `durations-<RunnerOS>-<anything>.json`.

    A nodeid in several files of one platform keeps the longest; seconds are rounded to 2 decimals.
    """
    merged: dict[str, dict[str, float]] = {}
    for path in map(Path, paths):
        runner_os = path.name.split("-")[1] if path.name.count("-") >= 2 else ""
        if runner_os not in PLATFORMS:
            raise ValueError(
                f"{path.name}: not durations-<Linux|Windows|macOS>-<name>.json"
            )
        seen = merged.setdefault(PLATFORMS[runner_os], {})
        for nodeid, seconds in json.loads(path.read_text(encoding="utf-8")).items():
            seen[nodeid] = max(seen.get(nodeid, 0.0), seconds)
    return {
        platform: {nodeid: round(seconds, 2) for nodeid, seconds in seen.items()}
        for platform, seen in merged.items()
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    merging = sub.add_parser("merge", help="merge downloaded durations-*.json files")
    merging.add_argument("directory", type=Path)
    merging.add_argument("--into", type=Path, default=DEFAULT_INTO)
    args = parser.parse_args(argv)
    result = merge(sorted(args.directory.rglob("durations-*.json")))
    if args.into.is_file():  # a platform with no file this time keeps what it had
        old = json.loads(args.into.read_text(encoding="utf-8"))
        result = {**old, **result}
    args.into.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(result, sort_keys=True, indent=1) + "\n"
    args.into.write_text(text, encoding="utf-8")
    counts = ", ".join(f"{p}: {len(t)}" for p, t in sorted(result.items()))
    print(f"{args.into}: {counts}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
