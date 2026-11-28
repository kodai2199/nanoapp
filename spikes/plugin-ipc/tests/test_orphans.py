"""Killing the host must not leave a worker process behind (M0 spec, F6).

A host process opens a session and prints the process ids of its workers. The test kills
the host without any clean-up and waits for the workers to exit on their own: each one
must notice that its stdin closed.
"""

import json
import os
import subprocess
import sys
import time
import unittest

from tests._paths import SPIKE

HOST = """
import json, sys, time
from pathlib import Path
sys.path.insert(0, {host!r})
from nanoapp_host.session import Session
spike = Path({spike!r})
session = Session(spike / "bench.toml", spike / "plugins" / "transfer-curve", isolated={isolated})
session.open()
print(json.dumps(session.worker_pids()), flush=True)
time.sleep(300)
"""


def alive(pid: int) -> bool:
    """True while a process with this id exists."""
    if sys.platform == "win32":
        import ctypes

        synchronize, wait_timeout = 0x00100000, 0x00000102
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(synchronize, False, pid)
        if not handle:
            return False
        try:
            return kernel32.WaitForSingleObject(handle, 0) == wait_timeout
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def force_kill(pid: int) -> None:
    """Clean-up for a failed test, so a leftover worker does not outlive the suite."""
    if sys.platform == "win32":
        subprocess.run(
            ["taskkill", "/PID", str(pid), "/T", "/F"],
            capture_output=True,
            check=False,
        )
        return
    try:
        os.kill(pid, 9)
    except ProcessLookupError:
        pass


class OrphanTest(unittest.TestCase):
    def check(self, isolated: bool) -> None:
        script = HOST.format(
            host=str(SPIKE / "host"), spike=str(SPIKE), isolated=isolated
        )
        host = subprocess.Popen(
            [sys.executable, "-c", script], stdout=subprocess.PIPE, text=True
        )
        self.addCleanup(host.stdout.close)
        self.addCleanup(host.kill)
        line = host.stdout.readline()
        self.assertTrue(line, "the host exited before its workers were up")
        pids = json.loads(line)
        for pid in pids:
            self.addCleanup(force_kill, pid)
        self.assertEqual(len(pids), 2, "one driver worker and one experiment worker")
        self.assertNotIn(host.pid, pids)
        self.assertEqual([pid for pid in pids if not alive(pid)], [])

        host.kill()
        host.wait(10)

        deadline = time.monotonic() + 10
        while time.monotonic() < deadline and any(alive(pid) for pid in pids):
            time.sleep(0.1)
        self.assertEqual([pid for pid in pids if alive(pid)], [], "workers left behind")

    def test_workers_in_the_app_environment_exit(self):
        self.check(isolated=False)

    def test_workers_in_their_own_environments_exit(self):
        self.check(isolated=True)


if __name__ == "__main__":
    unittest.main()
