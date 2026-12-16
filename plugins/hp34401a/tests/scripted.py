"""``Scripted34401A``: a 34401A that answers the command subset the driver uses.

It holds what the real instrument holds (function, range mode, NPLC, AC bandwidth,
trigger setup, the error queue), answers ``*IDN?`` as a maker would, records every
line in ``lines`` and queues an error for a command it does not know or a value or
a setting the real one refuses, so a driver straying from the subset shows up.
Nothing imports VISA.
"""

import re

IDN = {
    "hp": "HEWLETT-PACKARD,34401A,0,10-5-2",
    "agilent": "Agilent Technologies,34401A,MY47001234,10-5-2",
    "keysight": "Keysight Technologies,34401A,MY53001234,A.02.17-02.40-02.17-00.52-04-01",
}
NPLC = (0.02, 0.2, 1, 10, 100)
BANDWIDTH = (3, 20, 200)
OVERRANGE = "+9.90000000E+37"
NOT_A_NUMBER = "+9.91000000E+37"


class Scripted34401A:
    def __init__(self, idn=IDN["agilent"]):
        self.idn = idn
        self.function = "DC"
        self.nplc = 10.0
        self.bandwidth = 20.0
        self.autorange = False
        self.math = True
        self.trigger = "BUS"
        self.trigger_count = 1
        self.sample_count = 1
        self.readings = [0.5]  # what READ? answers, first first; the last repeats
        self.errors = []
        self.lines = []  # ("write" or "query", text), in order
        self.refuse = {}  # text a written line holds -> the error it queues
        self.closed = False

    @property
    def writes(self):
        return [text for kind, text in self.lines if kind == "write"]

    def all_lines(self):
        return [text for _, text in self.lines]

    # The link the driver is given.
    def close(self):
        self.closed = True

    def write(self, command):
        self.lines.append(("write", command))
        for text, error in self.refuse.items():
            if text in command:
                self.errors.append(error)
                return
        if not self._write(command):
            self.errors.append(f'-113,"Undefined header; {command}"')

    def query(self, command):
        self.lines.append(("query", command))
        if command == "*IDN?":
            return self.idn
        if command == "SYST:ERR?":
            return self.errors.pop(0) if self.errors else '+0,"No error"'
        if command == "READ?":
            return self._read()
        self.errors.append(f'-113,"Undefined header; {command}"')
        return ""

    def _fail(self, code, text):
        self.errors.append(f'{code},"{text}"')
        return True

    def _write(self, command):
        function = re.fullmatch(r"CONF:VOLT:(DC|AC) AUTO", command)
        if function:
            self.function = function.group(1)
            self.autorange = True
            self.math = False  # CONFigure puts the rest to its defaults
            self.trigger = "IMM"
            return True
        if command == "CALC:STAT OFF":
            self.math = False
            return True
        if command == "TRIG:SOUR IMM":
            self.trigger = "IMM"
            return True
        if command == "TRIG:COUN 1":
            self.trigger_count = 1
            return True
        if command == "SAMP:COUN 1":
            self.sample_count = 1
            return True
        found = re.fullmatch(r"VOLT:DC:NPLC (\S+)", command)
        if found:
            if self.function != "DC":
                return self._fail(-221, "Settings conflict")
            if float(found.group(1)) not in NPLC:
                return self._fail(-222, "Data out of range")
            self.nplc = float(found.group(1))
            return True
        found = re.fullmatch(r"DET:BAND (\S+)", command)
        if found:
            if self.function != "AC":
                return self._fail(-221, "Settings conflict")
            if float(found.group(1)) not in BANDWIDTH:
                return self._fail(-222, "Data out of range")
            self.bandwidth = float(found.group(1))
            return True
        return False

    def _read(self):
        value = self.readings[0] if len(self.readings) < 2 else self.readings.pop(0)
        if isinstance(value, str):
            return value
        return f"{value:+.8E}"
