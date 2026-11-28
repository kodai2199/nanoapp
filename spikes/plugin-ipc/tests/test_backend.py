from tests._paths import SPIKE  # noqa: F401

import queue
import time
import unittest

from PySide6.QtCore import QCoreApplication

from backend import Backend

MANIFEST = {"name": "Fake", "params": [], "plots": [["x", "y"]]}


class FakeSession:
    def __init__(self) -> None:
        self.events: queue.Queue = queue.Queue()
        self.calls: list[tuple] = []
        self.start_error: Exception | None = None
        self.state = "idle"

    def open(self) -> dict:
        self.calls.append(("open",))
        return MANIFEST

    def start(self, params: dict) -> None:
        self.calls.append(("start", params))
        if self.start_error:
            raise self.start_error

    def abort(self) -> None:
        self.calls.append(("abort",))

    def close(self) -> None:
        self.calls.append(("close",))


class BackendTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QCoreApplication.instance() or QCoreApplication([])

    def setUp(self) -> None:
        self.session = FakeSession()
        self.backend = Backend(self.session)
        self.batches: list[list] = []
        self.logs: list[str] = []
        self.starts = 0
        self.backend.pointsAppended.connect(self.batches.append)
        self.backend.logLine.connect(self.logs.append)
        self.backend.runStarted.connect(self._count_start)

    def _count_start(self) -> None:
        self.starts += 1

    def put(self, name: str, data: dict) -> None:
        self.session.events.put((name, data))

    def test_open_publishes_manifest(self) -> None:
        seen = []
        self.backend.manifestChanged.connect(lambda: seen.append(self.backend.manifest))
        self.backend.open()
        self.backend.close()
        self.assertEqual(self.backend.manifest, MANIFEST)
        self.assertEqual(seen, [MANIFEST])
        self.assertEqual(self.session.calls, [("open",), ("close",)])

    def test_points_burst_is_one_emission(self) -> None:
        self.backend.start({})
        for i in range(5):
            self.put(
                "run.points",
                {"points": [{"x": 2 * i, "y": 0}, {"x": 2 * i + 1, "y": 0}]},
            )
        self.backend.drain()
        self.assertEqual(len(self.batches), 1)
        self.assertEqual([p["x"] for p in self.batches[0]], list(range(10)))
        self.assertEqual(self.backend.pointCount, 10)
        self.backend.drain()
        self.assertEqual(len(self.batches), 1)

    def test_run_state_transitions(self) -> None:
        self.assertEqual(self.backend.runState, "idle")
        self.assertFalse(self.backend.running)
        self.backend.start({})
        self.assertEqual(self.backend.runState, "running")
        self.assertTrue(self.backend.running)
        self.backend.abort()
        self.assertEqual(self.backend.runState, "aborting")
        self.assertTrue(self.backend.running)
        self.assertIn(("abort",), self.session.calls)
        self.put("run.state", {"state": "running", "error": None})
        self.backend.drain()
        self.assertEqual(self.backend.runState, "aborting")
        self.put("run.state", {"state": "aborted", "error": None})
        self.backend.drain()
        self.assertEqual(self.backend.runState, "aborted")
        self.assertFalse(self.backend.running)

    def test_failed_fills_error_text(self) -> None:
        self.backend.start({})
        error = {
            "type": "KeyError",
            "message": "boom",
            "traceback": "Traceback...\nKeyError: boom",
        }
        self.put("run.state", {"state": "failed", "error": error})
        self.backend.drain()
        self.assertEqual(self.backend.runState, "failed")
        self.assertFalse(self.backend.running)
        self.assertEqual(
            self.backend.errorText, "KeyError: boom\nTraceback...\nKeyError: boom"
        )

    def test_start_resets_and_emits_run_started(self) -> None:
        self.backend.start({})
        self.put("run.points", {"points": [{"x": 1, "y": 1}]})
        self.put("run.progress", {"done": 1, "total": 2})
        self.put(
            "run.state",
            {
                "state": "failed",
                "error": {"type": "E", "message": "m", "traceback": ""},
            },
        )
        self.backend.drain()
        self.assertEqual(self.backend.pointCount, 1)
        self.assertEqual(self.backend.progress, 0.5)
        self.assertEqual(self.backend.errorText, "E: m")
        self.starts = 0
        self.backend.start({"vds": 0.2})
        self.assertEqual(self.starts, 1)
        self.assertEqual(self.backend.pointCount, 0)
        self.assertEqual(self.backend.progress, 0.0)
        self.assertEqual(self.backend.errorText, "")
        self.assertEqual(self.backend.runState, "running")
        self.assertEqual(self.session.calls[-1], ("start", {"vds": 0.2}))

    def test_start_error_lands_in_error_text(self) -> None:
        for exc in (ValueError("vds out of range"), RuntimeError("already running")):
            self.session.start_error = exc
            self.backend.start({"vds": 9})
            self.assertEqual(self.backend.errorText, str(exc))
            self.assertEqual(self.backend.runState, "idle")
        self.assertEqual(self.starts, 0)

    def test_monitor_keeps_latest_per_instrument(self) -> None:
        changes = []
        self.backend.monitorChanged.connect(lambda: changes.append(1))
        for v in (0.1, 0.2, 0.3):
            self.put(
                "monitor",
                {
                    "instrument": "smu",
                    "channels": {"a": {"voltage": v, "current": 0.0}},
                },
            )
        self.put(
            "monitor",
            {
                "instrument": "other",
                "channels": {"a": {"voltage": 9.0, "current": 1.0}},
            },
        )
        self.backend.drain()
        self.assertEqual(self.backend.monitor["smu"]["a"]["voltage"], 0.3)
        self.assertEqual(self.backend.monitor["other"]["a"]["voltage"], 9.0)
        self.assertEqual(len(changes), 1)

    def test_log_events_become_log_lines(self) -> None:
        self.put("log", {"worker": "sim-smu", "line": "hello"})
        self.put("log", {"worker": "transfer-curve", "line": "world"})
        self.backend.drain()
        self.assertEqual(self.logs, ["[sim-smu] hello", "[transfer-curve] world"])

    def test_timer_drains_without_direct_call(self) -> None:
        self.backend.open()
        self.put("log", {"worker": "w", "line": "tick"})
        for _ in range(100):
            self.app.processEvents()
            if self.logs:
                break
            time.sleep(0.005)
        self.backend.close()
        self.assertEqual(self.logs, ["[w] tick"])


if __name__ == "__main__":
    unittest.main()
