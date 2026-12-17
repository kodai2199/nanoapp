"""What each Keithley model allows, from the datasheets (the 6430's figures still to be checked
against its manual), and what its ``*IDN?`` answer says it is."""

import re
from dataclasses import dataclass

from nanoapp_sdk import LimitError


@dataclass(frozen=True)
class Model:
    """``envelope``: (largest |volts|, largest current limit allowed up to those volts), by
    rising volts. ``limit_range``: (smallest, largest) current limit. ``voltage_limit``:
    (smallest, largest) voltage limit of a voltmeter."""

    name: str
    envelope: tuple
    limit_range: tuple
    voltage_limit: tuple

    def check_limit(self, amps):
        low, high = self.limit_range
        if not low * (1 - 1e-9) <= amps <= high * (1 + 1e-9):
            raise LimitError(
                f"current limit {amps:g} A is outside the {self.name}'s {low:g} to {high:g} A"
            )

    def check_voltage_limit(self, volts):
        low, high = self.voltage_limit
        if not low * (1 - 1e-9) <= volts <= high * (1 + 1e-9):
            raise LimitError(
                f"voltage limit {volts:g} V is outside the {self.name}'s {low:g} to {high:g} V"
            )

    def check_level(self, volts, limit):
        """Refuse a level the model cannot give with the current limit ``limit`` in force."""
        for top, amps in self.envelope:
            if abs(volts) <= top * (1 + 1e-9):
                if limit > amps * (1 + 1e-9):
                    raise LimitError(
                        f"{volts:g} V with a current limit of {limit:g} A is outside the "
                        f"{self.name}'s envelope (up to {top:g} V it allows {amps:g} A): "
                        "lower the current limit first"
                    )
                return
        raise LimitError(
            f"{volts:g} V is beyond the {self.name}'s ±{self.envelope[-1][0]:g} V"
        )


_2400 = Model("2400", ((21, 1.05), (210, 0.105)), (1e-9, 1.05), (0.02, 200))
_2420 = Model("2420", ((21, 3.15), (63, 1.05)), (1e-8, 3.15), (0.02, 60))
_6430 = Model("6430", ((210, 0.105),), (1e-15, 0.105), (2e-4, 200))
_2612 = ((20.2, 1.5), (202, 0.1))
SCPI_MODELS = {"2400": _2400, "2420": _2420, "6430": _6430}
TSP_MODELS = {
    name: Model(name, _2612, (1e-8, 1.5), (0.02, 200))
    for name in ("2612", "2612A", "2612B")
}


def model_of(idn, table):
    """The entry of ``table`` the ``*IDN?`` answer names, or None."""
    found = re.search(r"MODEL\s+(\w+)", idn, re.IGNORECASE)
    if "keithley" not in idn.lower() or not found:
        return None
    return table.get(found.group(1).upper())


def describe(idn):
    """``Keithley 2400, serial 1234567`` from an ``*IDN?`` answer."""
    fields = [field.strip() for field in idn.split(",")]
    model = re.sub(r"(?i)^model\s+", "", fields[1]) if len(fields) > 1 else "?"
    serial = f", serial {fields[2]}" if len(fields) > 2 else ""
    return f"Keithley {model}{serial}"
