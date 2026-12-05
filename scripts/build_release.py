"""Build what a release installs: the app, core and SDK wheels and `install-requirements.txt`.
uv run python scripts/build_release.py --out DIR [--base-url URL] [--root DIR] [--plain]
A release installs its own built wheels (plan 1.3), not a Git source: uv_build packs only the
package's own folder, so the first-party plugins (with the SDK they need) and the guide are staged
into `src/nanoapp/` before the build, and neither is in Git. Steps: stage the plugins, build the
guide, `uv build` the three wheels into DIR, and write `install-requirements.txt` there, three
lines `nanoapp @ <base>/<wheel>#sha256=<hex>`, `nanoapp-core @ ...`, `nanoapp-sdk @ ...`. `--base-url` is where
the files will be (the release's download URL); the default is DIR itself as a file:// URL, for CI
and tests. `--root` is the checkout to build (default: this one); `--plain` skips the plugins and
the guide (an older commit CI only needs to run). The package and release jobs both call it.
"""

from __future__ import annotations

import argparse
import hashlib
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import ship_plugins  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
REQUIREMENTS = "install-requirements.txt"
# Requirement name and the start of its wheel's file name, in install order.
WHEELS = (
    ("nanoapp", "nanoapp-"),
    ("nanoapp-core", "nanoapp_core-"),
    ("nanoapp-sdk", "nanoapp_sdk-"),
)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _run(command: list[str], cwd: Path, what: str) -> None:
    done = subprocess.run(command, cwd=cwd, check=False)
    if done.returncode != 0:
        raise SystemExit(f"{what} failed (exit {done.returncode})")


def build(
    out: Path,
    base_url: str | None = None,
    *,
    root: Path = REPO,
    plain: bool = False,
    uv: str = "uv",
) -> Path:
    """Build the wheels of the checkout ``root`` into ``out``; returns the requirements file."""
    out = out.resolve()
    root = root.resolve()
    out.mkdir(parents=True, exist_ok=True)
    for stale in [*out.glob("*.whl"), out / REQUIREMENTS]:
        stale.unlink(missing_ok=True)
    if not plain:
        ship_plugins.stage(
            root / "src" / "nanoapp" / "plugins",
            root / "plugins",
            root / "packages" / "nanoapp-sdk",
        )
        _run(
            [sys.executable, str(root / "scripts" / "guide.py"), "build"],
            root,
            "the guide build",
        )
    _run(
        [uv, "build", "--all-packages", "--wheel", "--out-dir", str(out)],
        root,
        "uv build",
    )
    base = (base_url or out.as_uri()).rstrip("/")
    lines = []
    for name, prefix in WHEELS:
        found = sorted(out.glob(f"{prefix}*.whl"))
        if len(found) != 1:
            raise SystemExit(f"expected one {prefix}*.whl in {out}, found {len(found)}")
        lines.append(f"{name} @ {base}/{found[0].name}#sha256={_sha256(found[0])}")
    requirements = out / REQUIREMENTS
    requirements.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return requirements


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--out", type=Path, required=True, help="folder for the files")
    parser.add_argument(
        "--base-url", help="where the files will be; default: --out as a file:// URL"
    )
    parser.add_argument("--root", type=Path, default=REPO, help="checkout to build")
    parser.add_argument(
        "--plain", action="store_true", help="no plugins and no guide (older commits)"
    )
    parser.add_argument("--uv", default=shutil.which("uv") or "uv")
    args = parser.parse_args(argv)
    requirements = build(
        args.out, args.base_url, root=args.root, plain=args.plain, uv=args.uv
    )
    print(requirements.read_text(encoding="utf-8"), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
