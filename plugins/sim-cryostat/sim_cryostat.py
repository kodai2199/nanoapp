"""The simulated cryostat driver plugin: a temperature that follows its set point.

It leans on the SDK's ready-made simulator, ``testing.SimCryostat``, and adds only an
address and ``discover``. The time constant is written in the address, so a test or a
demo can make the cryostat as quick as it likes.
"""

import math

from nanoapp_sdk import driver, testing


@driver(name="Simulated cryostat", channels=("sample",), simulated=True)
class SimCryostat(testing.SimCryostat):
    """The SDK's simulated cryostat; the address ``CRYO::<seconds>`` is its time constant.

    ``CRYO::5`` lags 5 s behind its set point; ``CRYO::0`` follows at once. Any other
    address finds nothing.
    """

    def discover(self):
        return [
            ("CRYO::5", "Simulated cryostat, 5 s lag"),
            ("CRYO::1", "Simulated cryostat, 1 s lag"),
        ]

    def connect(self, address=None):
        seconds = math.nan
        head, _, tail = str(address).partition("::")
        if head == "CRYO":
            try:
                seconds = float(tail)
            except ValueError:
                pass
        if not (math.isfinite(seconds) and seconds >= 0):
            raise ConnectionError(f"nothing answers at {address}")
        # the worker builds the driver with no arguments and then connects
        testing.SimCryostat.__init__(self, time_constant=seconds)
