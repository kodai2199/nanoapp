"""End to end: host core, a driver worker and an experiment worker. No Qt."""

import queue
import time
import unittest

from tests._paths import SPIKE

from nanoapp_host.session import Session

SHORT = {"vg_start": -2, "vg_stop": 2, "step": 0.5, "settle": 0}
LONG = {"vg_start": -20, "vg_stop": 20, "step": 0.01, "settle": 0.01}


class SessionTest(unittest.TestCase):
    def setUp(self):
        self.session = Session(
            SPIKE / "bench.toml", SPIKE / "plugins" / "transfer-curve", isolated=False
        )
        self.addCleanup(self.session.close)
        self.manifest = self.session.open()
        self.seen = []

    def wait(self, name, match=lambda data: True, timeout=20.0):
        deadline = time.monotonic() + timeout
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                self.fail(
                    f"no {name} event; last events: {[e[0] for e in self.seen][-15:]}"
                )
            try:
                event = self.session.events.get(timeout=remaining)
            except queue.Empty:
                continue
            self.seen.append(event)
            if event[0] == name and match(event[1]):
                return event[1]

    def wait_state(self, state, timeout=20.0):
        return self.wait("run.state", lambda data: data["state"] == state, timeout)

    def wait_safe(self):
        self.wait(
            "monitor",
            lambda data: all(ch["voltage"] == 0.0 for ch in data["channels"].values()),
            timeout=5.0,
        )

    def points(self):
        return [
            p
            for name, data in self.seen
            if name == "run.points"
            for p in data["points"]
        ]

    def test_manifest(self):
        self.assertEqual(self.manifest["name"], "Transfer curve")
        self.assertEqual(
            [p["name"] for p in self.manifest["params"]],
            ["vds", "vg_start", "vg_stop", "step", "settle"],
        )
        vds = self.manifest["params"][0]
        self.assertEqual(
            {k: vds[k] for k in ("type", "unit", "default", "min", "max")},
            {"type": "float", "unit": "V", "default": 0.1, "min": -1, "max": 1},
        )
        self.assertEqual(
            self.manifest["roles"],
            [
                {"name": "gate", "role": "SourceMeter"},
                {"name": "drain", "role": "SourceMeter"},
            ],
        )
        self.assertEqual(self.manifest["plots"], [["vg", "ids"]])

    def test_run_completes(self):
        self.session.start(SHORT)
        self.wait_state("running")
        self.wait_state("done")
        self.assertEqual(len(self.points()), 9)
        self.assertEqual(set(self.points()[0]), {"vg", "vds", "ids"})
        self.wait_safe()
        self.assertEqual(self.session.state, "idle")
        self.assertTrue(any(name == "run.progress" for name, _ in self.seen))

    def test_monitor_is_live_during_a_run(self):
        self.session.start(LONG)
        self.wait("run.points")
        self.wait(
            "monitor", lambda data: data["channels"]["a"]["voltage"] != 0.0, timeout=5.0
        )
        self.session.abort()
        self.wait_state("aborted")

    def test_abort_keeps_everything_alive(self):
        self.session.start(LONG)
        self.wait("run.points")
        self.session.abort()
        self.wait_state("aborted", timeout=5.0)
        self.wait_safe()
        self.assertEqual(self.session.state, "idle")
        self.seen.clear()
        self.session.start(SHORT)
        self.wait_state("done")
        self.assertEqual(len(self.points()), 9)

    def test_experiment_crash_makes_instruments_safe(self):
        self.session.start(LONG)
        self.wait("run.points")
        self.session.kill_experiment_worker()
        self.wait_state("failed", timeout=5.0)
        self.wait_safe()
        self.seen.clear()
        self.session.start(SHORT)
        self.wait_state("done")
        self.assertEqual(len(self.points()), 9)

    def test_limit_violation_names_the_authors_line(self):
        self.session.start({"vg_start": 0, "vg_stop": 50, "step": 10, "settle": 0})
        failed = self.wait_state("failed")
        self.assertEqual(failed["error"]["type"], "LimitError")
        self.assertIn("transfer_curve.py", failed["error"]["traceback"])
        self.wait_safe()

    def test_start_validates_params(self):
        with self.assertRaises(ValueError):
            self.session.start({"vds": 5})
        with self.assertRaises(ValueError):
            self.session.start({"no_such_param": 1})
        self.assertEqual(self.session.state, "idle")

    def test_second_start_while_running_is_refused(self):
        self.session.start(LONG)
        self.wait("run.points")
        with self.assertRaises(RuntimeError):
            self.session.start(SHORT)
        self.session.abort()
        self.wait_state("aborted")

    def test_plugin_print_becomes_a_log_event(self):
        events = [self.session.events.get(timeout=5) for _ in range(1)]
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and not any(
            name == "log" and "SimSMU connected" in data["line"]
            for name, data in events
        ):
            try:
                events.append(self.session.events.get(timeout=0.5))
            except queue.Empty:
                pass
        self.assertTrue(
            any(
                name == "log" and "SimSMU connected" in data["line"]
                for name, data in events
            )
        )


if __name__ == "__main__":
    unittest.main()
