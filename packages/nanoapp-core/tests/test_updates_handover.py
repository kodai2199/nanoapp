"""The hand-over script run for real on the system the tests run on."""

from __future__ import annotations

import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from nanoapp_core import updates

pytestmark = pytest.mark.xdist_group("handover")

_DEADLINE = 30.0


def _evidence(tmp_path: Path) -> str:
    """What the folder holds when a wait times out; on Windows also what the script says
    when run in the foreground (the started one has no console to say it on)."""
    lines = [
        f"{path.relative_to(tmp_path)} ({path.stat().st_size} bytes)"
        for path in sorted(tmp_path.rglob("*"))
        if path.is_file()
    ]
    for log in sorted(tmp_path.rglob("update*.*")):
        if log.parent.name == "logs":
            lines.append(f"-- {log.name}:\n{log.read_text('utf-8-sig', 'replace')}")
    script = tmp_path / "work" / "update.ps1"
    if sys.platform == "win32" and script.exists():
        try:
            done = subprocess.run(
                ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass"]
                + ["-File", str(script)],
                capture_output=True,
                text=True,
                timeout=60,
                check=False,
            )
            lines.append(f"-- script run in the foreground: exit {done.returncode}")
            lines += [f"stdout: {done.stdout}", f"stderr: {done.stderr}"]
            lines.append("-- files after that run:")
            lines += [
                str(path.relative_to(tmp_path))
                for path in sorted(tmp_path.rglob("*"))
                if path.is_file()
            ]
        except (OSError, subprocess.TimeoutExpired) as error:
            lines.append(f"-- script run in the foreground failed: {error!r}")
    return "\n".join(lines)


def _wait_for(condition, what: str, tmp_path: Path | None = None) -> None:
    end = time.monotonic() + _DEADLINE
    while not condition():
        if time.monotonic() > end:
            extra = f"\n{_evidence(tmp_path)}" if tmp_path else ""
            pytest.fail(f"timed out waiting for {what}{extra}")
        time.sleep(0.05)


def _python(code: str) -> list[str]:
    return [sys.executable, "-c", code]


def _run_handover(
    tmp_path: Path, install_code: str, restore_code: str = "pass"
) -> tuple[Path, Path, float, float]:
    """Start the script behind a sleeper; return (logs, marker, sleeper end, install time)."""
    logs = tmp_path / "logs"
    marker = tmp_path / "launched.txt"
    ended = tmp_path / "sleeper-ended.txt"
    installed = tmp_path / "install-ran.txt"
    restored = tmp_path / "restore-ran.txt"
    sleeper = subprocess.Popen(
        _python(
            "import time, pathlib; time.sleep(1.5); "
            f"pathlib.Path({str(ended)!r}).write_text(str(time.time()))"
        )
    )
    # The script waits on the pid; a child nobody has waited for stays a zombie that still
    # "exists", so reap it as soon as it ends.
    reaper = threading.Thread(target=sleeper.wait, daemon=True)
    reaper.start()
    script = updates.write_handover(
        work=tmp_path / "work",
        pid=sleeper.pid,
        install=_python(
            "import time, pathlib; "
            f"pathlib.Path({str(installed)!r}).write_text(str(time.time())); "
            f"{install_code}"
        ),
        restore=_python(
            "import pathlib; "
            f"pathlib.Path({str(restored)!r}).write_text('back'); print('restoring'); "
            f"{restore_code}"
        ),
        launch=_python(
            f"import pathlib; pathlib.Path({str(marker)!r}).write_text('up')"
        ),
        logs=logs,
        version="0.8.0",
    )
    updates.start_handover(script)
    outcome = logs / "update-outcome.txt"
    _wait_for(
        lambda: outcome.exists() and marker.exists(),
        "the outcome and the launch",
        tmp_path,
    )
    reaper.join(timeout=_DEADLINE)
    assert not reaper.is_alive()
    return (
        logs,
        marker,
        float(ended.read_text(encoding="utf-8")),
        float(installed.read_text(encoding="utf-8")),
    )


def test_a_good_install_waits_for_the_app_then_says_ok_and_launches(
    tmp_path: Path,
) -> None:
    logs, marker, ended, installed = _run_handover(
        tmp_path, "print('installing nanoapp 0.8.0')"
    )
    assert installed >= ended  # the installer began only after the app had ended
    assert (logs / "update-outcome.txt").read_text(
        encoding="utf-8-sig"
    ).splitlines() == ["ok 0.8.0"]
    assert "installing nanoapp 0.8.0" in (logs / "update.log").read_text(
        encoding="utf-8-sig"
    )
    assert marker.read_text(encoding="utf-8") == "up"


def test_a_failed_install_says_so_with_its_exit_code_and_still_launches(
    tmp_path: Path,
) -> None:
    logs, marker, ended, installed = _run_handover(
        tmp_path, "print('no such package'); raise SystemExit(3)"
    )
    assert installed >= ended
    assert (logs / "update-outcome.txt").read_text(
        encoding="utf-8-sig"
    ).splitlines() == ["failed 0.8.0 3 restored"]
    assert "no such package" in (logs / "update.log").read_text(encoding="utf-8-sig")
    assert marker.exists()
    outcome = updates.read_outcome(logs)
    assert outcome is not None
    assert not outcome.ok
    assert "no such package" in outcome.reason


def test_an_ended_pid_does_not_hold_the_script_back(tmp_path: Path) -> None:
    logs = tmp_path / "logs"
    marker = tmp_path / "launched.txt"
    script = updates.write_handover(
        work=tmp_path / "work",
        pid=2**22 + 12345,  # no such process
        install=_python("print('x')"),
        restore=_python("print('never')"),
        launch=_python(
            f"import pathlib; pathlib.Path({str(marker)!r}).write_text('up')"
        ),
        logs=logs,
        version="1.0.0",
    )
    updates.start_handover(script)
    _wait_for(marker.exists, "the launch", tmp_path)
    assert (logs / "update-outcome.txt").read_text(encoding="utf-8-sig").split() == [
        "ok",
        "1.0.0",
    ]


def test_a_failed_install_runs_restore_and_says_restored(tmp_path: Path) -> None:
    logs, marker, _, _ = _run_handover(tmp_path, "raise SystemExit(3)", "pass")
    line = (logs / "update-outcome.txt").read_text(encoding="utf-8-sig").splitlines()
    assert line == ["failed 0.8.0 3 restored"]
    assert (tmp_path / "restore-ran.txt").read_text(encoding="utf-8") == "back"
    assert "restoring" in (logs / "update.log").read_text(encoding="utf-8-sig")
    assert marker.exists()
    outcome = updates.read_outcome(logs)
    assert outcome is not None
    assert (outcome.ok, outcome.restored) == (False, True)


def test_a_failed_restore_says_not_restored_and_still_launches(tmp_path: Path) -> None:
    logs, marker, _, _ = _run_handover(
        tmp_path, "raise SystemExit(3)", "raise SystemExit(4)"
    )
    line = (logs / "update-outcome.txt").read_text(encoding="utf-8-sig").splitlines()
    assert line == ["failed 0.8.0 3 not-restored"]
    assert (tmp_path / "restore-ran.txt").exists()
    assert marker.exists()


def test_a_good_install_does_not_run_restore(tmp_path: Path) -> None:
    _run_handover(tmp_path, "pass")
    assert not (tmp_path / "restore-ran.txt").exists()


@pytest.mark.skipif(sys.platform == "win32", reason="runs the sh script")
def test_an_app_that_outlives_the_wait_is_not_updated_and_not_relaunched(
    tmp_path: Path,
) -> None:
    logs = tmp_path / "logs"
    touched = tmp_path / "touched"
    touched.mkdir()
    sleeper = subprocess.Popen(_python("import time; time.sleep(60)"))
    try:
        script = updates.write_handover(
            work=tmp_path / "work",
            pid=sleeper.pid,
            install=_python(
                f"import pathlib; pathlib.Path({str(touched / 'install')!r}).write_text('x')"
            ),
            restore=_python(
                f"import pathlib; pathlib.Path({str(touched / 'restore')!r}).write_text('x')"
            ),
            launch=_python(
                f"import pathlib; pathlib.Path({str(touched / 'launch')!r}).write_text('x')"
            ),
            logs=logs,
            version="0.8.0",
            wait_seconds=1,
        )
        done = subprocess.run(
            ["/bin/sh", str(script)], capture_output=True, timeout=_DEADLINE
        )
        assert done.returncode == 0
        assert sleeper.poll() is None  # the script never touches the app
    finally:
        sleeper.kill()
        sleeper.wait()
    assert (logs / "update-outcome.txt").read_text(encoding="utf-8").split() == [
        "skipped",
        "0.8.0",
        "busy",
    ]
    assert list(touched.iterdir()) == []
    outcome = updates.read_outcome(logs)
    assert outcome == updates.Outcome(False, "0.8.0", "the app did not close", None)


def test_the_log_of_a_second_run_does_not_leak_into_the_reason(
    tmp_path: Path,
) -> None:
    _run_handover(tmp_path, "print('first trouble'); raise SystemExit(3)")
    logs = tmp_path / "logs"
    (logs / "update-outcome.txt").unlink()
    (tmp_path / "launched.txt").unlink()
    _run_handover(tmp_path, "print('second trouble'); raise SystemExit(4)")
    outcome = updates.read_outcome(logs)
    assert outcome is not None and not outcome.ok
    assert "second trouble" in outcome.reason
    assert "first trouble" not in outcome.reason
