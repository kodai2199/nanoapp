"""Qt's incremental garbage collector stays off: with it, opening a popup can end the app in a segfault."""

import os
import subprocess
import sys


def test_importing_the_app_turns_the_incremental_collector_off() -> None:
    env = {k: v for k, v in os.environ.items() if k != "QV4_GC_TIMELIMIT"}
    code = "import os, nanoapp; print(os.environ['QV4_GC_TIMELIMIT'])"
    done = subprocess.run(
        [sys.executable, "-c", code],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert done.stdout.strip() == "0"
