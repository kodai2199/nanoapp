"""CI install job: a real update through the hand-over script (M7 R9, plan D9).

Run after the base commit is installed as a uv tool (the environment names its UV_TOOL_DIR and
UV_TOOL_BIN_DIR):

    python scripts/ci_update_check.py --uv uv --constraints constraints.txt --commit <sha> \
        --source "nanoapp @ git+<url>@<sha>" --missing-source "nanoapp @ git+<url>@no-such-ref" \
        --base-source "nanoapp @ git+<url>@<base sha>"

1. An update to ``--source`` through updates.write_handover and start_handover, with a sleeper standing for
   the app: its outcome is "ok" and the installed commit is ``--commit``.
2. An update to ``--missing-source``, which cannot be installed, with the install of ``--source`` as its
   restore: its outcome is "failed ... restored" and ``nanoapp --version`` still runs.

The updates module is this checkout's (standard library only), so it also checks a base commit that has none.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).resolve().parent.parent / "packages" / "nanoapp-core" / "src")
)

from nanoapp_core import updates  # noqa: E402

_WAIT_SECONDS = 900


def _uv(uv: str, *args: str) -> str:
    done = subprocess.run([uv, *args], capture_output=True, text=True, check=True)
    return done.stdout.strip()


def installed_commit(uv: str) -> str:
    """The commit the tool's nanoapp was installed from (its dist-info's direct_url.json)."""
    tool = Path(_uv(uv, "tool", "dir")) / "nanoapp"
    for path in tool.rglob("direct_url.json"):
        if (
            path.parent.name.startswith("nanoapp-")
            and path.parent.suffix == ".dist-info"
        ):
            return json.loads(path.read_text(encoding="utf-8"))["vcs_info"]["commit_id"]
    raise SystemExit(f"no nanoapp dist-info with a direct_url.json under {tool}")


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
    parser.add_argument("--commit", required=True, help="the commit --source installs")
    parser.add_argument("--source", required=True)
    parser.add_argument("--missing-source", required=True)
    parser.add_argument(
        "--base-source", required=True, help="restores the base for the first update"
    )
    args = parser.parse_args()
    label = args.commit[:7]

    before = installed_commit(args.uv)
    print(f"installed before: {before}")
    if before == args.commit:
        raise SystemExit(
            "the base commit is already this commit: there is no update to make"
        )

    def command(source: str) -> list[str]:
        return updates.install_command(args.uv, "v0", args.constraints, source=source)

    with tempfile.TemporaryDirectory(prefix="nanoapp-update-") as folder:
        work = Path(folder)

        outcome = hand_over(
            command(args.source), command(args.base_source), label, work / "ok"
        )
        print(f"update to {label}: {outcome}")
        if not outcome.ok or outcome.version != label:
            raise SystemExit(f"the update did not end ok {label}: {outcome}")
        after = installed_commit(args.uv)
        if after != args.commit:
            raise SystemExit(f"installed commit is {after}, not {args.commit}")
        print(f"installed after: {after}; nanoapp --version: {version_runs(args.uv)}")

        outcome = hand_over(
            command(args.missing_source),
            command(args.source),
            "missing",
            work / "failed",
        )
        print(f"update to a ref that does not exist: {outcome}")
        if outcome.ok or outcome.restored is not True:
            raise SystemExit(f"a failed update must end failed and restored: {outcome}")
        after = installed_commit(args.uv)
        if after != args.commit:
            raise SystemExit(
                f"after the failed update the installed commit is {after}, not {args.commit}"
            )
        print(f"restored: {after}; nanoapp --version: {version_runs(args.uv)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
