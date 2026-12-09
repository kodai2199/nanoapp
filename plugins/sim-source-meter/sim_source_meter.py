"""The simulated source meter as a driver plugin: a seeded, three-channel fake.

This example leans on the SDK's ready-made simulator, ``testing.SimSourceMeter``, which
supplies every kind method; it only adds an address, ``discover`` and a seed. A real
driver does not inherit a simulator: it owns its link and its state itself, opening the
link in ``connect`` and answering ``identify`` from the instrument. For a complete
example of that, see ``help(nanoapp_sdk.declare.driver)``.
"""

from nanoapp_sdk import driver, testing

_ANSWERING = {f"SIM::{n}" for n in range(1, 5)}


@driver(
    name={"en": "Simulated source meter", "it": "Source meter simulato"},
    channels=("a", "b", "c"),
    simulated=True,
)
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
