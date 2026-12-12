"""How long each test took in CI (tests/durations.json), for `pytest --quick`.

    python scripts/durations.py merge DIR [--into tests/durations.json]

The full CI run records every test's seconds (NANOAPP_TEST_DURATIONS) in `durations-<RunnerOS>-<name>.json`
and uploads it as an artifact; `merge` reads those files, found anywhere under DIR (an artifact download
nests one folder each), and writes them as {platform: {nodeid: seconds}} where the platform is a
`sys.platform` value. `quick` then picks the tests `--quick` keeps.
Standard library only, and it parses on Python 3.11: the root `conftest.py` imports it, and the SDK's test run
loads that on 3.11.
"""

import argparse
import json
import sys
from pathlib import Path

PLATFORMS = {"Linux": "linux", "Windows": "win32", "macOS": "darwin"}
DEFAULT_INTO = Path(__file__).resolve().parent.parent / "tests" / "durations.json"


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
