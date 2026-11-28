"""Talk to a driver worker with raw JSON lines, as the host would."""

import json
import os
import subprocess
import sys
import threading
import unittest

from tests._paths import SPIKE

LIMITS = {"max_voltage": 25.0, "max_step": 1.0}


class DriverWorkerProtocolTest(unittest.TestCase):
    def setUp(self):
        env = dict(os.environ, PYTHONPATH=str(SPIKE / "sdk"))
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "nanoapp_sdk.worker", "sim_smu:SimSMU"],
            cwd=SPIKE / "plugins" / "sim-smu",
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        self.watchdog = threading.Timer(15, self.proc.kill)
        self.watchdog.start()
        self.addCleanup(self.stop)
        self.next_id = 0
        self.hello = self.read()

    def stop(self):
        self.watchdog.cancel()
        if self.proc.poll() is None:
            self.proc.kill()
        self.proc.wait()
        for stream in (self.proc.stdin, self.proc.stdout, self.proc.stderr):
            stream.close()

    def read(self):
        line = self.proc.stdout.readline()
        self.assertTrue(line, "worker closed stdout")
        return json.loads(line)  # every stdout line must be JSON

    def request(self, method, /, **params):
        self.next_id += 1
        message = {"id": self.next_id, "method": method, "params": params}
        self.proc.stdin.write(json.dumps(message).encode() + b"\n")
        self.proc.stdin.flush()
        while True:
            reply = self.read()
            if reply.get("id") == self.next_id:
                return reply

    def call(self, channel, method, *args):
        return self.request("call", channel=channel, method=method, args=list(args))

    def voltages(self):
        channels = self.request("state")["result"]["channels"]
        return {name: values["voltage"] for name, values in channels.items()}

    def test_hello_comes_first(self):
        self.assertEqual(self.hello["method"], "hello")
        self.assertEqual(self.hello["params"]["protocol"], 1)
        self.assertEqual(self.hello["params"]["kind"], "driver")
        self.assertIsInstance(self.hello["params"]["pid"], int)

    def test_describe(self):
        manifest = self.request("describe")["result"]
        self.assertEqual(manifest["name"], "Simulated SMU")
        self.assertEqual(manifest["kind"], "driver")
        self.assertEqual(manifest["role"], "SourceMeter")
        self.assertEqual(manifest["channels"], ["a", "b"])

    def test_call_and_state(self):
        self.request("connect", address="SIM::T", limits=LIMITS)
        self.assertIn("result", self.call("a", "ramp_to", 3.0))
        self.assertEqual(self.voltages(), {"a": 3.0, "b": 0.0})
        current = self.call("b", "measure_current")["result"]
        self.assertIsInstance(current, float)

    def test_limit_is_enforced_by_the_sdk_not_the_author(self):
        self.request("connect", address="SIM::T", limits=LIMITS)
        reply = self.call("a", "set_voltage", 99.0)
        self.assertEqual(reply["error"]["type"], "LimitError")
        self.assertEqual(self.voltages()["a"], 0.0)

    def test_unknown_method_is_an_error_not_a_crash(self):
        self.request("connect", address="SIM::T", limits=LIMITS)
        self.assertIn("error", self.call("a", "no_such_method"))
        self.assertIn("result", self.request("state"))

    def test_make_safe(self):
        self.request("connect", address="SIM::T", limits=LIMITS)
        self.call("a", "ramp_to", 5.0)
        self.call("b", "ramp_to", 0.5)
        self.request("make_safe")
        self.assertEqual(self.voltages(), {"a": 0.0, "b": 0.0})

    def test_print_goes_to_stderr(self):
        self.request("connect", address="SIM::T", limits=LIMITS)
        self.request("shutdown")
        self.proc.wait(timeout=5)
        self.assertIn(b"SimSMU connected at SIM::T", self.proc.stderr.read())
        self.assertEqual(self.proc.stdout.read(), b"")


if __name__ == "__main__":
    unittest.main()
