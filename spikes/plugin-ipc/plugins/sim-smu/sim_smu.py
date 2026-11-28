"""Simulated two-channel source meter with a fake transistor between its channels."""

import math
import random
import time

from nanoapp_sdk import driver, roles


@driver(name="Simulated SMU", channels=("a", "b"))
class SimSMU(roles.SourceMeter):
    def connect(self, address):
        print(f"SimSMU connected at {address}")
        self.volts = {"a": 0.0, "b": 0.0}
        self.history = {"a": [0.0], "b": [0.0]}

    def set_voltage(self, channel, volts):
        time.sleep(0.001)  # a real bus is slow
        self.volts[channel] = volts
        self.history[channel].append(volts)

    def measure_voltage(self, channel):
        return self.volts[channel]

    def measure_current(self, channel):
        time.sleep(0.001)
        gate, drain = self.volts["a"], self.volts["b"]
        if channel == "a":
            return random.gauss(0, 1e-11)  # gate leakage
        on = max(gate + 5.0, 0.0) ** 2 * 2e-7
        return on * math.tanh(drain * 4) + random.gauss(0, 2e-9)
