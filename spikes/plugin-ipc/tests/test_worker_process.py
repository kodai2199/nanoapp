"""A worker that dies at start-up says why (constitution A10)."""

import os
import queue
import sys
import unittest

from tests._paths import SPIKE

from nanoapp_host.worker_process import WorkerDied, WorkerProcess

DIES = "import sys; print('boom: no such module', file=sys.stderr); sys.exit(3)"


class StartupFailureTest(unittest.TestCase):
    def test_death_before_hello_reports_exit_code_and_stderr(self):
        worker = WorkerProcess(
            "w",
            [sys.executable, "-c", DIES],
            str(SPIKE),
            dict(os.environ),
            queue.Queue(),
        )
        self.addCleanup(worker.reap)
        with self.assertRaises(WorkerDied) as caught:
            worker.wait_hello(20)
        text = str(caught.exception)
        self.assertIn("exit code 3", text)
        self.assertIn("boom: no such module", text)


if __name__ == "__main__":
    unittest.main()
