"""Write the logo files from `src/nanoapp/logo.json`: `LogoSpec.qml` and the SVGs in `src/nanoapp/brand/`.

    uv run python scripts/logo.py           # write the generated files
    uv run python scripts/logo.py --check   # change nothing; exit 1 naming the files that are out of date

The design is in `specs/logo.html`; the work is in `nanoapp.logo`. Standard library only.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "src"))


def _bytes(path: Path) -> bytes | None:
    """The file's bytes with line endings made uniform, as a checkout may convert them; None if absent."""
    if not path.is_file():
        return None
    return path.read_bytes().replace(b"\r\n", b"\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--check",
        action="store_true",
        help="change nothing; exit 1 naming the generated files that are out of date",
    )
    args = parser.parse_args(argv)
    from nanoapp import logo

    try:
        files = logo.outputs(logo.load())
    except ValueError as error:
        print(f"logo.json: {error}", file=sys.stderr)
        return 1
    stale = [p for p, text in files.items() if _bytes(p) != text.encode("utf-8")]
    if args.check:
        for path in stale:
            print(
                f"{path.relative_to(REPO).as_posix()} is out of date", file=sys.stderr
            )
        if stale:
            print("run: uv run python scripts/logo.py", file=sys.stderr)
        return 1 if stale else 0
    for path in stale:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(files[path].encode("utf-8"))
        print(f"wrote {path.relative_to(REPO).as_posix()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
