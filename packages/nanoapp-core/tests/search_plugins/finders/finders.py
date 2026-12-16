"""Test-only drivers that search in different ways: for the search tests.

Each driver stands for one way a search can end. The classes carry no instrument:
``connect`` accepts any address.
"""

import os
import time

from nanoapp_sdk import driver, kinds

CHANNELS = ("a",)


class _Meter(kinds.SourceMeter):
    def connect(self, address):
        self._address = address

    def set_current_limit(self, channel, amps):
        pass

    def set_voltage(self, channel, volts):
        pass

    def measure_voltage(self, channel):
        return 0.0

    def measure_current(self, channel):
        return 0.0


@driver(name="Pair finder", channels=CHANNELS)
class Pair(_Meter):
    def discover(self):
        return [("PAIR::1", "First of two"), ("PAIR::2", "Second of two")]


@driver(name="Bare finder", channels=CHANNELS)
class Bare(_Meter):
    def discover(self):
        return ["BARE::1"]


@driver(name="Empty finder", channels=CHANNELS)
class Empty(_Meter):
    def discover(self):
        return []


@driver(name="Sleeping finder", channels=CHANNELS)
class Sleeper(_Meter):
    def discover(self):
        while True:
            time.sleep(0.05)


@driver(name="Raising finder", channels=CHANNELS)
class Raiser(_Meter):
    def discover(self):
        raise RuntimeError("the bus is on fire")


@driver(name="Crashing finder", channels=CHANNELS)
class Crasher(_Meter):
    def discover(self):
        os._exit(3)


@driver(name="Plain driver", channels=CHANNELS)
class Plain(_Meter):
    pass


@driver(name="Pretend finder", channels=CHANNELS, simulated=True)
class Pretend(_Meter):
    def discover(self):
        return [("PRETEND::1", "Pretending to be there")]
