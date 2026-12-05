"""CI install job: a real update through the hand-over script (M7 R9, plan D9).

Run with the base commit's wheels installed in the uv tool environment (names UV_TOOL_DIR and
UV_TOOL_BIN_DIR):

    python scripts/ci_update_check.py --uv uv --constraints constraints.txt \\
        --requirements wheels-this/install-requirements.txt \\
        --base-requirements wheels-base/install-requirements.txt --label <short sha>

The two builds sit in folders of different names, and the installed build is told by the folder its
wheel came from (the dist-info's direct_url.json).
1. Update to ``--requirements`` through updates.write_handover and start_handover, with a sleeper
   standing for the app: outcome "ok" and the installed build is this one.
2. Update to the same files with a nanoapp wheel that does not exist, restore = the install of this
   build: outcome "failed ... restored" and ``nanoapp --version`` still runs.
The updates module is the checkout's (standard library only), so it also runs against the base build.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import unquote

sys.path.insert(
    0, str(Path(__file__).resolve().parent.parent / "packages" / "nanoapp-core" / "src")
)

from nanoapp_core import updates  # noqa: E402

_WAIT_SECONDS = 900


def _uv(uv: str, *args: str) -> str:
    done = subprocess.run([uv, *args], capture_output=True, text=True, check=True)
    return done.stdout.strip()


def installed_wheel_folder(uv: str) -> str:
    """The folder the tool's nanoapp was installed from (its dist-info's direct_url.json says
    which wheel; the two builds sit in folders of their own names)."""
    tool = Path(_uv(uv, "tool", "dir")) / "nanoapp"
    for path in tool.rglob("direct_url.json"):
        if (
            path.parent.name.startswith("nanoapp-")
            and path.parent.suffix == ".dist-info"
        ):
            return _folder_name(json.loads(path.read_text(encoding="utf-8"))["url"])
    raise SystemExit(f"no nanoapp dist-info direct_url.json under {tool}")


def _folder_name(wheel_url: str) -> str:
    return unquote(wheel_url).rstrip("/").split("/")[-2]


def requirements_folder(requirements: Path) -> str:
    """The folder of the nanoapp wheel an ``install-requirements.txt`` names."""
    return _folder_name(updates.read_requirements(requirements)[0].split(" @ ")[1])


def missing_requirements(requirements: Path, into: Path) -> Path:
    """The same file with a nanoapp wheel that does not exist: its install must fail."""
    rows = []
    for row in requirements.read_text(encoding="utf-8").splitlines():
        if row.startswith("nanoapp @ "):
            row = row.rsplit("/", 1)[0] + "/nanoapp-0.0.0-py3-none-any.whl"
        rows.append(row)
    into.write_text("\n".join(rows) + "\n", encoding="utf-8", newline="\n")
    return into


def version_runs(uv: str) -> str:
    name = "nanoapp.exe" if sys.platform == "win32" else "nanoapp"
    program = Path(_uv(uv, "tool", "dir", "--bin")) / name
    done = subprocess.run(
        [str(program), "--version"], capture_output=True, text=True, timeout=120
    )
    if done.returncode != 0:
        raise SystemExit(
            f"nanoapp --version failed ({done.returncode}): {done.stdout}{done.stderr}"
        )
    return done.stdout.strip()


def hand_over(
    install: list[str], restore: list[str], version: str, work: Path
) -> updates.Outcome:
    """The update step as the app hands it over: wait for the app's pid, install, restore on failure."""
    logs = work / "logs"
    sleeper = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(3)"])
    script = updates.write_handover(
        work=work / "handover",
        pid=sleeper.pid,
        install=install,
        restore=restore,
        launch=[sys.executable, "-c", "pass"],
        logs=logs,
        version=version,
    )
    updates.start_handover(script)
    sleeper.wait()  # reaped: a finished child still answers `kill -0` until then
    deadline = time.monotonic() + _WAIT_SECONDS
    while time.monotonic() < deadline:
        if (logs / "update-outcome.txt").exists():
            time.sleep(0.5)
            outcome = updates.read_outcome(logs)
            if outcome is not None:
                return outcome
        time.sleep(1)
    log = logs / "update.log"
    tail = (
        log.read_text(encoding="utf-8-sig", errors="replace")[-3000:]
        if log.exists()
        else "(no log)"
    )
    raise SystemExit(
        f"no update-outcome.txt in {_WAIT_SECONDS} s; the update log ends:\n{tail}"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--uv", default="uv")
    parser.add_argument("--constraints", type=Path, required=True)
    parser.add_argument(
        "--requirements", type=Path, required=True, help="the commit to update to"
    )
    parser.add_argument(
        "--base-requirements",
        type=Path,
        required=True,
        help="the installed commit, which restores a first update",
    )
    parser.add_argument(
        "--label", required=True, help="names the commit in the outcome"
    )
    args = parser.parse_args()
    this = requirements_folder(args.requirements)
    base = requirements_folder(args.base_requirements)
    if this == base:
        raise SystemExit(f"the two builds sit in one folder name, {this}")

    before = installed_wheel_folder(args.uv)
    print(f"installed before: {before}")
    if before != base:
        raise SystemExit(f"the installed build is {before}, expected the base's {base}")

    def command(requirements: Path) -> list[str]:
        return updates.install_command(args.uv, requirements, args.constraints)

    with tempfile.TemporaryDirectory(prefix="nanoapp-update-") as folder:
        work = Path(folder)
        outcome = hand_over(
            command(args.requirements),
            command(args.base_requirements),
            args.label,
            work / "ok",
        )
        print(f"update {args.label}: {outcome}")
        if not outcome.ok or outcome.version != args.label:
            raise SystemExit(f"the update did not end ok {args.label}: {outcome}")
        after = installed_wheel_folder(args.uv)
        if after != this:
            raise SystemExit(f"installed build {after}, not {this}")
        print(f"installed after: {after}; nanoapp --version: {version_runs(args.uv)}")

        missing = missing_requirements(args.requirements, work / "missing.txt")
        outcome = hand_over(
            command(missing), command(args.requirements), "missing", work / "failed"
        )
        print(f"update to a wheel that does not exist: {outcome}")
        if outcome.ok or outcome.restored is not True:
            raise SystemExit(f"a failed update must end failed and restored: {outcome}")
        after = installed_wheel_folder(args.uv)
        if after != this:
            raise SystemExit(
                f"after the failed update the installed build is {after}, not {this}"
            )
        print(f"restored: {after}; nanoapp --version: {version_runs(args.uv)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
