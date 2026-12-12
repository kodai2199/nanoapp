"""Fill the package manager files of a release (M7 step 8b; plan D13, D14, D16).

uv run python scripts/package_manifests.py brew|aur|winget --zip FILE --out DIR [--url URL] [--version V]

Reads the templates in `packaging/` and writes the files a package manager takes into DIR:
  brew    nanoapp.rb                                  (Formula/nanoapp.rb of kodai2199/homebrew-nanoapp)
  aur     PKGBUILD, .SRCINFO, nanoapp.desktop, nanoapp.svg, LICENSE   (the AUR repository nanoapp-bin)
  winget  <PackageIdentifier>.yaml, .installer.yaml, .locale.en-US.yaml   (a winget-pkgs manifest folder)
`--zip` is the system's release zip (scripts/build_zip.py), the one the release lists once: its sha256 goes in. `--url` is
where the package manager will download it: the release's asset by default; a file:// or http://127.0.0.1
URL when CI checks the files before any release exists. Nothing here publishes.
"""

from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import build_installers  # noqa: E402
from build_installers import PACKAGING, REPO, fill  # noqa: E402

# The one place the winget publisher is written: PackageIdentifier is "<PUBLISHER>.NanoApp", chosen by Giulio
# before the first submission to winget-pkgs; once published it cannot change.
PUBLISHER = "kodai2199"
PACKAGE_ID = f"{PUBLISHER}.NanoApp"
GITHUB = "kodai2199/nanoapp"


def sha256(path: Path) -> str:
    """The SHA-256 of ``path``, lower case hex."""
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def release_url(version: str, name: str) -> str:
    """Where release ``version`` keeps its asset ``name``."""
    return f"https://github.com/{GITHUB}/releases/download/v{version}/{name}"


def render_formula(template: str, version: str, url: str, digest: str) -> str:
    return fill(template, {"VERSION": version, "URL": url, "SHA256": digest})


def render_pkgbuild(template: str, version: str, url: str, sums: dict[str, str]) -> str:
    """``sums`` holds the sha256 of ``ZIP``, ``DESKTOP``, ``ICON`` and ``LICENSE``."""
    return fill(
        template,
        {
            "VERSION": version,
            "URL": url,
            "SHA256": sums["ZIP"],
            "DESKTOP_SHA256": sums["DESKTOP"],
            "ICON_SHA256": sums["ICON"],
            "LICENSE_SHA256": sums["LICENSE"],
        },
    )


def render_winget(version: str, url: str, digest: str) -> dict[str, str]:
    """The three manifest files of the winget package, by file name."""
    values = {
        "PACKAGE_ID": PACKAGE_ID,
        "PUBLISHER": PUBLISHER,
        "VERSION": version,
        "URL": url,
        "SHA256": digest.upper(),
    }
    folder = PACKAGING / "winget"
    names = {
        "version.yaml": f"{PACKAGE_ID}.yaml",
        "installer.yaml": f"{PACKAGE_ID}.installer.yaml",
        "locale.en-US.yaml": f"{PACKAGE_ID}.locale.en-US.yaml",
    }
    return {
        out: fill((folder / template).read_text(encoding="utf-8"), values)
        for template, out in names.items()
    }


def write_brew(out: Path, version: str, url: str, digest: str) -> list[Path]:
    template = (PACKAGING / "homebrew" / "nanoapp.rb").read_text(encoding="utf-8")
    path = out / "nanoapp.rb"
    path.write_text(
        render_formula(template, version, url, digest), encoding="utf-8", newline="\n"
    )
    return [path]


def write_aur(out: Path, version: str, url: str, digest: str) -> list[Path]:
    """PKGBUILD and .SRCINFO, and the three small files they take beside the zip."""
    folder = PACKAGING / "aur"
    desktop = out / "nanoapp.desktop"
    icon = out / "nanoapp.svg"
    licence = out / "LICENSE"
    desktop.write_bytes((folder / "nanoapp.desktop").read_bytes())
    icon.write_bytes((REPO / "src" / "nanoapp" / "brand" / "mark.svg").read_bytes())
    licence.write_bytes((REPO / "LICENSE").read_bytes())
    sums = {
        "ZIP": digest,
        "DESKTOP": sha256(desktop),
        "ICON": sha256(icon),
        "LICENSE": sha256(licence),
    }
    written = [desktop, icon, licence]
    for name in ("PKGBUILD", ".SRCINFO"):
        template = (folder / name).read_text(encoding="utf-8")
        path = out / name
        path.write_text(
            render_pkgbuild(template, version, url, sums),
            encoding="utf-8",
            newline="\n",
        )
        written.append(path)
    return written


def write_winget(out: Path, version: str, url: str, digest: str) -> list[Path]:
    written = []
    for name, text in render_winget(version, url, digest).items():
        path = out / name
        path.write_text(text, encoding="utf-8", newline="\n")
        written.append(path)
    return written


WRITERS = {"brew": write_brew, "aur": write_aur, "winget": write_winget}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("kind", choices=sorted(WRITERS))
    parser.add_argument("--zip", type=Path, required=True, dest="archive")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--url", help="default: the release's download URL of the zip")
    parser.add_argument("--version", help="default: the app's version")
    args = parser.parse_args(argv)
    version = args.version or build_installers.app_version()
    url = args.url or release_url(version, args.archive.name)
    args.out.mkdir(parents=True, exist_ok=True)
    for path in WRITERS[args.kind](args.out, version, url, sha256(args.archive)):
        print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
