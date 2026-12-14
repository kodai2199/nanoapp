"""CI lint step: the plugin index passes its schema, and its Git addresses answer (M8.1 R11, P6).

uv run python scripts/check_index.py [--file plugins-index.toml] [--base origin/master]

The schema (`nanoapp_core.index.parse`: ids unique, https addresses, English and Italian) is checked
every time, offline. `git ls-remote --tags` is asked of each address only when the file differs
from `--base`'s copy (or that cannot be read); an empty `--base` checks the schema alone.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

from nanoapp_core import index

REPO = Path(__file__).resolve().parent.parent


def _answers(url: str) -> bool:
    try:
        done = subprocess.run(
            ["git", "ls-remote", "--tags", "--", url],
            capture_output=True,
            timeout=60,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return done.returncode == 0


def check(
    text: str, base: str | None, answers: Callable[[str], bool] = _answers
) -> list[str]:
    """What is wrong with ``text``: the schema's faults, else addresses that do not answer
    (asked only when ``text`` differs from ``base``, the master's copy, None when unknown)."""
    try:
        entries = index.parse(text)
    except ValueError as error:
        return [str(error)]
    if text == base:
        return []
    addresses = sorted({entry.git for entry in entries})
    return [f"cannot list the tags of {url}" for url in addresses if not answers(url)]


def _base_text(ref: str, file: Path) -> str | None:
    done = subprocess.run(
        ["git", "show", f"{ref}:{file.relative_to(REPO).as_posix()}"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        cwd=REPO,
        check=False,
    )
    return done.stdout if done.returncode == 0 else None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--file", type=Path, default=REPO / "plugins-index.toml")
    parser.add_argument("--base", default="origin/master", help="empty: schema only")
    args = parser.parse_args(argv)
    text = args.file.read_text(encoding="utf-8")
    if not args.base:
        problems = check(text, text)  # nothing to compare: the schema alone
    else:
        problems = check(text, _base_text(args.base, args.file.resolve()))
    for problem in problems:
        print(f"{args.file.name}: {problem}", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
