"""Refresh the translations: `pyside6-lupdate` over the QML into `app_<lang>.ts`, then `pyside6-lrelease`.

    uv run python scripts/translations.py           # write the .ts and .qm files
    uv run python scripts/translations.py --check   # change nothing; exit 1 if they are out of date

The `.ts` files keep their translations between runs (lupdate merges), drop obsolete messages and
carry no line numbers (`-locations none`), so a run changes them only when a text changed. The
`.qm` files are compiled with no option, as `tests/qml_rules.stale_qm` does. Standard library and the core's
`APP_LANGUAGES` only; the Qt tools are looked for next to the running Python, then on PATH.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from nanoapp_core.languages import APP_LANGUAGES

REPO = Path(__file__).resolve().parent.parent
QML_DIR = REPO / "src" / "nanoapp" / "qml"
I18N_DIR = REPO / "src" / "nanoapp" / "i18n"
SOURCE_LANGUAGE = "en"
LANGUAGES = (
    APP_LANGUAGES  # the core's list: one source for the app, the core and this script
)


def find_tool(name: str) -> str:
    """The Qt tool `name`, next to the running Python or on PATH; SystemExit if there is none."""
    for candidate in (name, f"{name}.exe"):
        beside = Path(sys.executable).parent / candidate
        if beside.is_file():
            return str(beside)
    found = shutil.which(name)
    if found is None:
        raise SystemExit(f"{name} was not found next to the Python or on PATH")
    return found


def run(command: list[str]) -> None:
    result = subprocess.run(command, capture_output=True, text=True, timeout=300)
    if result.returncode != 0:
        raise SystemExit(
            f"{Path(command[0]).name} failed:\n{result.stdout}{result.stderr}".rstrip()
        )


def update(i18n_dir: Path) -> None:
    """Extract the QML texts into `app_<lang>.ts` of `i18n_dir`, then compile each into its `.qm`."""
    i18n_dir.mkdir(parents=True, exist_ok=True)
    lupdate = find_tool("pyside6-lupdate")
    lrelease = find_tool("pyside6-lrelease")
    for lang in LANGUAGES:
        run(
            [
                lupdate,
                "-silent",
                "-no-obsolete",
                "-locations",
                "none",
                "-extensions",
                "qml",
                "-source-language",
                SOURCE_LANGUAGE,
                "-target-language",
                lang,
                str(QML_DIR),
                "-ts",
                str(i18n_dir / f"app_{lang}.ts"),
            ]
        )
    for lang in LANGUAGES:
        run([lrelease, "-silent", str(i18n_dir / f"app_{lang}.ts")])


def _bytes(path: Path) -> bytes:
    """The file's bytes; a .ts file's line endings made uniform, as a checkout may convert them."""
    data = path.read_bytes()
    return data.replace(b"\r\n", b"\n") if path.suffix == ".ts" else data


def differences(i18n_dir: Path) -> list[str]:
    """Files of `i18n_dir` that a run of `update` would change or create."""
    with tempfile.TemporaryDirectory() as tmp:
        fresh = Path(tmp)
        for lang in LANGUAGES:
            committed = i18n_dir / f"app_{lang}.ts"
            if committed.is_file():
                shutil.copyfile(committed, fresh / committed.name)
        update(fresh)
        problems = []
        for lang in LANGUAGES:
            for suffix in (".ts", ".qm"):
                name = f"app_{lang}{suffix}"
                committed = i18n_dir / name
                if not committed.is_file():
                    problems.append(f"{name} is missing")
                elif _bytes(committed) != _bytes(fresh / name):
                    problems.append(f"{name} is out of date")
        return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--check",
        action="store_true",
        help="change nothing; exit 1 if the .ts or .qm files are out of date",
    )
    args = parser.parse_args(argv)
    if not args.check:
        update(I18N_DIR)
        return 0
    problems = differences(I18N_DIR)
    for problem in problems:
        print(problem, file=sys.stderr)
    if problems:
        print(
            "run: uv run python scripts/translations.py",
            file=sys.stderr,
        )
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
