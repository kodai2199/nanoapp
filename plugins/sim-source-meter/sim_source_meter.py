"""The simulated source meter as a driver plugin: a seeded, two-channel fake."""

from nanoapp_sdk import driver, testing

_ANSWERING = {f"SIM::{n}" for n in range(1, 5)}


@driver(name="Simulated source meter", channels=("a", "b"), simulated=True)
class SimSourceMeter(testing.SimSourceMeter):
    """The SDK's simulated source meter, seeded by its address ``SIM::<n>``.

    ``SIM::1`` to ``SIM::4`` answer; any other address finds nothing.
    """

    def discover(self):
        return [
            ("SIM::1", "Simulated source meter 1"),
            ("SIM::2", "Simulated source meter 2"),
        ]

    def connect(self, address=None):
        if address not in _ANSWERING:
            raise ConnectionError(f"nothing answers at {address}")
        # The worker builds the class with no arguments, then connects: the seed
        # comes from the address, so the same address gives the same numbers.
        testing.SimSourceMeter.__init__(self, seed=int(address.rpartition("::")[2]))
