"""A pretend one-channel source meter: an instrument driver that needs no hardware.

To drive a real instrument, replace the class ``Link`` with one that talks to it (VISA,
serial, ...). Give it ``write``, ``query``, ``close`` and its ``ADDRESS``. Check the
commands in ``PretendMeter`` against the instrument's manual, and remove ``simulated=True``.
"""

from nanoapp_sdk import driver, kinds


class Link:
    """The cable and the instrument behind it, with a 1 kOhm resistor on the output."""

    ADDRESS = "PRETEND::1"
    # NanoApp limits a source meter to 1 uA until told otherwise, and this load draws that
    # at 1 mV: give the instrument a current limit of 2 mA to see the line up to 1 V.
    OHMS = 1000.0

    def __init__(self, address):
        if address != self.ADDRESS:
            raise ConnectionError(f"nothing answers at {address}")
        self.volts = 0.0
        self.limit = 1e-6  # amperes
        self.on = False

    def write(self, command):
        name, value = command.split()
        if name == ":SOUR:VOLT":
            self.volts = float(value)
        elif name == ":SENS:CURR:PROT":
            self.limit = float(value)
        elif name == ":OUTP":
            self.on = value == "ON"
        else:
            raise ValueError(f"unknown command: {command}")

    def query(self, command):
        if command == "*IDN?":
            return "NanoApp,Pretend meter,0,1.0"
        # Ohm's law, up to the current limit (compliance). There a source meter no longer
        # holds its voltage: it holds the current, and the voltage is what the load takes.
        amps = self.volts / self.OHMS if self.on else 0.0
        amps = max(-self.limit, min(self.limit, amps))
        if command == ":MEAS:CURR?":
            return str(amps)
        if command == ":MEAS:VOLT?":
            return str(amps * self.OHMS)
        raise ValueError(f"unknown command: {command}")

    def close(self):
        pass


# simulated=True marks every run as made with no real instrument. Remove it with a real Link.
@driver(name="Pretend meter", channels=("main",), simulated=True)
class PretendMeter(kinds.SourceMeter):
    """A source meter with one channel, so the ``channel`` argument is not used."""

    def discover(self):
        return [(Link.ADDRESS, "Pretend meter")]

    def connect(self, address):
        # Open the link and nothing else: connecting never changes an output.
        self.link = Link(address)

    def identify(self):
        return self.link.query("*IDN?")

    def set_current_limit(self, channel, amps):
        # Sent before the first voltage of a run. The instrument does the limiting.
        self.link.write(f":SENS:CURR:PROT {amps}")

    def set_voltage(self, channel, volts):
        # The level first, then the output: it never comes on at an old level.
        self.link.write(f":SOUR:VOLT {volts}")
        self.link.write(":OUTP ON")

    def measure_voltage(self, channel):
        return float(self.link.query(":MEAS:VOLT?"))

    def measure_current(self, channel):
        return float(self.link.query(":MEAS:CURR?"))

    def disconnect(self):
        self.link.close()
