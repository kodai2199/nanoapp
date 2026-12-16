"""The simulated source meter as a driver plugin: a seeded, three-channel fake at one address.

This example leans on the SDK's ready-made simulator, ``testing.SimSourceMeter``, which
supplies every kind method; it only adds an address, ``discover`` and a seed. A real
driver does not inherit a simulator: it owns its link and its state itself, opening the
link in ``connect`` and answering ``identify`` from the instrument. For a complete
example of that, see ``help(nanoapp_sdk.declare.driver)``.
"""

from nanoapp_sdk import driver, testing

_ADDRESS = "SIM::1"


@driver(
    name="Simulated source meter",
    channels=("a", "b", "c"),
    simulated=True,
)
class SimSourceMeter(testing.SimSourceMeter):
    """The SDK's simulated source meter, at the one address ``SIM::1``.

    Any other address finds nothing.
    """

    def discover(self):
        return [(_ADDRESS, "Simulated source meter")]

    def connect(self, address=None):
        if address != _ADDRESS:
            raise ConnectionError(f"nothing answers at {address}")
        # The worker builds the class with no arguments, then connects: a fixed
        # seed, so every session gives the same numbers.
        testing.SimSourceMeter.__init__(self, seed=1)
