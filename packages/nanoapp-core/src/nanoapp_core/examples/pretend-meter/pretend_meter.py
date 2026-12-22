"""A pretend one-channel source meter: an instrument driver that needs no hardware.

To drive a real instrument (check everything against its manual):

* replace the class ``Link`` with one that talks to it (VISA, serial, ...), with ``write``,
  ``query`` (the answer, without the line ending), ``close`` and its ``ADDRESS``;
  ``Link(address)`` must raise ``ConnectionError`` when nothing answers there;
* change the commands in ``PretendMeter``, and what ``discover`` lists, to its own;
* remove ``simulated=True``.
"""

from nanoapp_sdk import driver, kinds


class Link:
    """The cable and the instrument behind it, with a 10 MOhm resistor on the output."""

    ADDRESS = "PRETEND::1"
    # NanoApp limits a source meter to 1 uA until told otherwise. This load draws that at 10 V:
    # a sweep beyond it shows the current stop at the limit.
    OHMS = 10e6

    def __init__(self, address):
        if address != self.ADDRESS:
            raise ConnectionError(f"nothing answers at {address}")
        self.volts = 0.0
        self.limit = 1e-6  # amperes
        self.on = False
        self.function = "VOLT"  # a source meter can also be left sourcing a current

    def write(self, command):
        name, value = command.split()
        if name == ":SOUR:FUNC":
            self.function = value
        elif name == ":SOUR:VOLT":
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
        if command == ":OUTP:STAT?":
            return "1" if self.on else "0"
        if command == ":SOUR:FUNC?":
            return self.function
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
        self.on, self.level = False, None

    def identify(self):
        return self.link.query("*IDN?")

    def set_current_limit(self, channel, amps):
        # The first call of a run: see how the instrument was left before touching it.
        self.on, self.level = self.link.query(":OUTP:STAT?") == "1", None
        if not self.on:
            self.link.write(":SOUR:FUNC VOLT")
        elif self.link.query(":SOUR:FUNC?") != "VOLT":
            raise RuntimeError("the output is on as a current source: switch it off")
        self.link.write(f":SENS:CURR:PROT {amps}")

    def set_voltage(self, channel, volts):
        # The level first, then the output: it never comes on at an old level. 0 V alone
        # does not switch it on: a run that only reads ends by asking for 0 V.
        self.link.write(f":SOUR:VOLT {volts}")
        self.level = volts
        if volts != 0.0:
            self._switch_on()

    def measure_voltage(self, channel):
        return self._measure(":MEAS:VOLT?")

    def measure_current(self, channel):
        return self._measure(":MEAS:CURR?")

    def _measure(self, command):
        if not self.on:
            if self.level is None:
                return 0.0  # no voltage set in this run: an off output gives 0 V, 0 A
            self._switch_on()  # 0 V was asked for, and is measured with the output on
        return float(self.link.query(command))

    def _switch_on(self):
        if not self.on:
            self.link.write(":OUTP ON")
            self.on = True

    def disconnect(self):
        self.link.close()
