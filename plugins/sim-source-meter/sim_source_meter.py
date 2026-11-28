"""The simulated source meter as a driver plugin: a seeded, two-channel fake."""

import re

from nanoapp_sdk import driver, testing


@driver(name="Simulated source meter", channels=("a", "b"))
class SimSourceMeter(testing.SimSourceMeter):
    """The SDK's simulated source meter, seeded by its address ``SIM::<n>``."""

    def connect(self, address=None):
        # The worker builds the class with no arguments, then connects: the seed
        # comes from the address, so the same address gives the same numbers.
        found = re.search(r"\d+", address or "")
        testing.SimSourceMeter.__init__(self, seed=int(found.group()) if found else 0)
