"""The HP / Agilent / Keysight 34401A multimeter over GPIB, one channel, ``in``.

Nothing here resets the instrument: ``connect`` and ``identify`` only read,
``configure_voltage`` sets the function and the integration, ``disconnect`` only closes
the link.
"""

import math
import re

from nanoapp_sdk import driver

from hp34401a import link
from hp34401a.kinds import Multimeter

NPLC = (0.02, 0.2, 1, 10, 100)
BANDWIDTH = (3, 20, 200)  # Hz
OVERRANGE = (
    9e37  # the instrument answers 9.9E37 beyond its range, 9.91E37 for no number
)
MAKERS = {"HEWLETT": "HP", "AGILENT": "Agilent", "KEYSIGHT": "Keysight"}


class InstrumentError(RuntimeError):
    """The instrument's error queue held an error after a setup."""


class OverrangeError(RuntimeError):
    """The instrument answered overrange or no number."""


def _maker(idn):
    """``HP``, ``Agilent`` or ``Keysight`` for a 34401A's ``*IDN?`` answer, else None."""
    fields = [field.strip() for field in idn.split(",")]
    if len(fields) < 2 or fields[1].upper() != "34401A":
        return None
    for word, name in MAKERS.items():
        if word in fields[0].upper():
            return name
    return None


def _one_of(table, value, what):
    if value not in table:
        allowed = ", ".join(f"{number:g}" for number in table)
        raise ValueError(f"{what} {value!r} is not one the 34401A has: {allowed}")
    return f"{value:g}"


@driver(name="HP / Agilent 34401A", channels=("in",))
class HP34401A(Multimeter):
    def connect(self, address):
        try:
            self._link = link.open_link(address)
        except Exception as error:
            raise ConnectionError(f"nothing answers at {address}: {error}") from error
        try:
            idn = self._link.query("*IDN?")
        except Exception as error:
            self._link.close()
            raise ConnectionError(f"nothing answers at {address}: {error}") from error
        if _maker(idn) is None:
            self._link.close()
            raise ConnectionError(
                f"{address} is not a 34401A (HP, Agilent or Keysight): it answers {idn!r}"
            )

    def identify(self):
        return self._link.query("*IDN?")

    def disconnect(self):
        self._link.close()

    def discover(self):
        found = []
        for address in link.list_resources():
            try:
                probe = link.open_link(address)
                try:
                    idn = probe.query("*IDN?")
                finally:
                    probe.close()
            except Exception:
                continue  # it answers there, but not as something we can use
            maker = _maker(idn)
            if maker is not None:
                serial = idn.split(",")[2].strip() if idn.count(",") >= 2 else "?"
                found.append((address, f"{maker} 34401A, serial {serial}"))
        return found

    def configure_voltage(self, channel, mode, nplc, bandwidth):
        """DC or AC volts on autorange, no math, one immediate sample; then the queue."""
        if mode == "dc":
            setting = f"VOLT:DC:NPLC {_one_of(NPLC, nplc, 'NPLC')}"
        elif mode == "ac":
            setting = f"DET:BAND {_one_of(BANDWIDTH, bandwidth, 'bandwidth')}"
        else:
            raise ValueError(f'mode {mode!r} is not "dc" or "ac"')
        self._errors()  # whatever stood in the queue before is not this setup's
        for command in (
            f"CONF:VOLT:{mode.upper()} AUTO",
            "CALC:STAT OFF",
            "TRIG:SOUR IMM",
            "TRIG:COUN 1",
            "SAMP:COUN 1",
            setting,
        ):
            self._link.write(command)
        problems = self._errors()
        if problems:
            raise InstrumentError(
                "the 34401A refused the setup: " + "; ".join(problems)
            )

    def read_voltage(self, channel):
        text = self._link.query("READ?")
        try:
            volts = float(text.split(",")[0])
        except ValueError:
            raise OverrangeError(
                f"the 34401A answered {text!r}, not a voltage"
            ) from None
        if not math.isfinite(volts) or abs(volts) >= OVERRANGE:
            raise OverrangeError(
                f"the 34401A reads overrange ({text}): the input is beyond its range"
            )
        return volts

    def _errors(self):
        found = []
        for _ in range(20):
            answer = self._link.query("SYST:ERR?").strip()
            if re.match(r"[+-]?0,", answer):
                break
            found.append(answer)
        return found
