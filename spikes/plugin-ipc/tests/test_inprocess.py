"""Dev mode: an author runs an experiment against a driver in one process, no host."""

import unittest

from tests._paths import SPIKE  # noqa: F401  (sets sys.path)

from nanoapp_sdk.testing import run_inprocess
from sim_smu import SimSMU
from transfer_curve import transfer_curve

LIMITS = {"max_voltage": 25.0, "max_step": 1.0}
SHORT = {"vg_start": -2, "vg_stop": 2, "step": 0.5, "settle": 0}


def bind(smu):
    return {"gate": (smu, "a"), "drain": (smu, "b")}


class InProcessTest(unittest.TestCase):
    def test_run_returns_points(self):
        smu = SimSMU()
        result = run_inprocess(
            transfer_curve, params=SHORT, roles=bind(smu), limits=LIMITS
        )
        self.assertEqual(result.state, "done", result.error)
        self.assertEqual(len(result.points), 9)
        self.assertEqual(
            [p["vg"] for p in result.points], [-2, -1.5, -1, -0.5, 0, 0.5, 1, 1.5, 2]
        )
        self.assertEqual(set(result.points[0]), {"vg", "vds", "ids"})

    def test_defaults_apply(self):
        smu = SimSMU()
        result = run_inprocess(
            transfer_curve,
            params={"step": 10, "settle": 0},
            roles=bind(smu),
            limits=LIMITS,
        )
        self.assertEqual([p["vg"] for p in result.points], [-20, -10, 0, 10, 20])
        self.assertEqual(result.points[0]["vds"], 0.1)

    def test_ramps_never_jump(self):
        smu = SimSMU()
        run_inprocess(
            transfer_curve,
            params={"vg_start": 20, "vg_stop": -20, "step": 20, "settle": 0},
            roles=bind(smu),
            limits=LIMITS,
        )
        for channel, history in smu.history.items():
            jumps = [abs(b - a) for a, b in zip(history, history[1:])]
            self.assertLessEqual(max(jumps), 1.0 + 1e-9, channel)

    def test_instruments_are_safe_afterwards(self):
        smu = SimSMU()
        run_inprocess(transfer_curve, params=SHORT, roles=bind(smu), limits=LIMITS)
        self.assertEqual(smu.volts, {"a": 0.0, "b": 0.0})

    def test_abort_stops_early_and_makes_safe(self):
        smu = SimSMU()
        result = run_inprocess(
            transfer_curve,
            params=SHORT,
            roles=bind(smu),
            limits=LIMITS,
            abort_after_points=3,
        )
        self.assertEqual(result.state, "aborted")
        self.assertEqual(len(result.points), 3)
        self.assertEqual(smu.volts, {"a": 0.0, "b": 0.0})

    def test_limit_violation_fails_with_authors_line(self):
        smu = SimSMU()
        result = run_inprocess(
            transfer_curve,
            params={"vg_start": 0, "vg_stop": 50, "step": 10, "settle": 0},
            roles=bind(smu),
            limits=LIMITS,
        )
        self.assertEqual(result.state, "failed")
        self.assertEqual(result.error["type"], "LimitError")
        self.assertIn("transfer_curve.py", result.error["traceback"])
        self.assertEqual(smu.volts, {"a": 0.0, "b": 0.0})


if __name__ == "__main__":
    unittest.main()
