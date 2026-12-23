"""Build what a release installs: the app, core and SDK wheels and `install-requirements.txt`.
uv run python scripts/build_release.py --out DIR [--base-url URL] [--sdk-base URL] [--root DIR]
A release installs its own built wheels (plan 1.3), not a Git source: uv_build packs only the
package's own folder, so the first-party plugins (with the SDK they need) and the guide are staged
into `src/nanoapp/` before the build, and neither is in Git. Steps: stage the plugins, build the
guide, `uv build` the three wheels into DIR, and write `install-requirements.txt` there, three
lines `nanoapp @ <base>/<wheel>#sha256=<hex>`, `nanoapp-core @ ...`, `nanoapp-sdk @ ...`. `--base-url` is where
the files will be (the release's download URL); the default is DIR itself as a file:// URL, for CI
and tests. `--root` is the checkout to build (default: this one). The package and release jobs both call it.

The core wheel carries the address of the SDK wheel, under `--sdk-base` or else `--base-url`: a
new plugin takes its SDK from there. Files that install wheels from a local folder but reach users
(the zip) need `--sdk-base`.
"""

from __future__ import annotations

import argparse
import hashlib
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import ship_plugins  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
REQUIREMENTS = "install-requirements.txt"
# Read by nanoapp_core.create; in the source tree only while the wheels are built.
SDK_ADDRESS = Path("packages/nanoapp-core/src/nanoapp_core/examples/sdk-address.txt")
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
    sdk_base: str | None = None,
    root: Path = REPO,
    uv: str = "uv",
) -> Path:
    """Build the wheels of the checkout ``root`` into ``out``; returns the requirements file."""
    out = out.resolve()
    root = root.resolve()
    out.mkdir(parents=True, exist_ok=True)
    for stale in [*out.glob("*.whl"), out / REQUIREMENTS]:
        stale.unlink(missing_ok=True)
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
    base = (base_url or out.as_uri()).rstrip("/")
    sdk = tomllib.loads(
        (root / "packages/nanoapp-sdk/pyproject.toml").read_text(encoding="utf-8")
    )["project"]["version"]
    sdk_wheel = f"nanoapp_sdk-{sdk}-py3-none-any.whl"
    address = root / SDK_ADDRESS
    try:
        # CI's update check also builds an older base commit, which may have no examples
        if address.parent.is_dir():
            address.write_text(
                f"{(sdk_base or base).rstrip('/')}/{sdk_wheel}\n", encoding="utf-8"
            )
        _run(
            [uv, "build", "--all-packages", "--wheel", "--out-dir", str(out)],
            root,
            "uv build",
        )
    finally:
        address.unlink(missing_ok=True)
    if not (out / sdk_wheel).is_file():
        raise SystemExit(f"the SDK wheel is not {sdk_wheel}, the name in its address")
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
    parser.add_argument(
        "--sdk-base", help="where the SDK wheel will be; default: --base-url"
    )
    parser.add_argument("--root", type=Path, default=REPO, help="checkout to build")
    parser.add_argument("--uv", default=shutil.which("uv") or "uv")
    args = parser.parse_args(argv)
    requirements = build(
        args.out, args.base_url, sdk_base=args.sdk_base, root=args.root, uv=args.uv
    )
    print(requirements.read_text(encoding="utf-8"), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
