"""``ScriptedSR830``: an SR830 that answers the command subset the driver uses.

It holds what a real one holds (reference, harmonic, input, filter, SINE OUT, four AUX OUTs
and AUX INs, the status bytes), answers ``*IDN?`` like one, records every line in ``lines``
and sets the status byte for a command it does not know or a value out of range, so a driver
straying from the subset shows up. Nothing imports VISA.
"""

import re

IDN = "Stanford_Research_Systems,SR830,s/n41234,ver1.07"
INPUTS = ("A", "A-B", "I 1M", "I 100M")  # ISRC 0..3
ESR_EXECUTION, ESR_COMMAND = 0x10, 0x20


class ScriptedSR830:
    def __init__(self, *, idn=IDN):
        self.idn = idn
        self.fmod = 0  # 0 external, 1 internal
        self.harmonic = 1
        self.frequency = 1000.0
        self.isrc = 1
        self.oflt = 9  # 300 ms
        self.ofsl = 1  # 12 dB
        self.sine = 1.0
        self.aux = [0.0] * 4
        self.aux_in = [0.0] * 4
        self.x, self.y = 1.0e-3, 2.0e-3
        self.lias = 0  # bit 0 input, 1 filter, 2 output overload
        self.esr = 0
        self.errs = 0
        self.lines = []  # ("write" or "query", text), in order
        self.closed = False
        self.chooses = {}  # ISRC written -> ISRC the instrument keeps
        self.isrc_after_snaps = None  # (snaps, isrc): the front panel changes it then
        self.snaps = 0

    @property
    def writes(self):
        return [text for kind, text in self.lines if kind == "write"]

    @property
    def queries(self):
        return [text for kind, text in self.lines if kind == "query"]

    def all_lines(self):
        return [text for _, text in self.lines]

    # the link the drivers use
    def close(self):
        self.closed = True

    def write(self, command):
        self.lines.append(("write", command))
        if not self._write(command):
            self.esr |= ESR_COMMAND

    def query(self, command):
        self.lines.append(("query", command))
        answer = self._query(command)
        if answer is None:
            self.esr |= ESR_COMMAND
            return ""
        return answer

    def _write(self, command):
        name, _, args = command.partition(" ")
        values = [a.strip() for a in args.split(",")] if args else []
        try:
            numbers = [float(v) for v in values]
        except ValueError:
            return False
        if name == "OUTX" and numbers == [1]:
            return True
        if name == "FMOD" and numbers in ([0], [1]):
            self.fmod = int(numbers[0])
            return True
        if name == "HARM" and len(numbers) == 1:
            return self._within("harmonic", int(numbers[0]), 1, 19999, harmonic=True)
        if name == "FREQ" and len(numbers) == 1:
            if not 0.001 <= numbers[0] <= 102000 or numbers[0] * self.harmonic > 102000:
                self.esr |= ESR_EXECUTION
            else:
                self.frequency = numbers[0]
            return True
        if name == "ISRC" and numbers in ([0], [1], [2], [3]):
            self.isrc = self.chooses.get(int(numbers[0]), int(numbers[0]))
            return True
        if name == "OFLT" and len(numbers) == 1 and 0 <= numbers[0] <= 19:
            self.oflt = int(numbers[0])
            return True
        if name == "OFSL" and len(numbers) == 1 and 0 <= numbers[0] <= 3:
            self.ofsl = int(numbers[0])
            return True
        if name == "SLVL" and len(numbers) == 1:
            return self._within("sine", numbers[0], 0.004, 5.0)
        if name == "AUXV" and len(numbers) == 2 and numbers[0] in (1, 2, 3, 4):
            if not -10.5 <= numbers[1] <= 10.5:
                self.esr |= ESR_EXECUTION
            else:
                self.aux[int(numbers[0]) - 1] = numbers[1]
            return True
        return False

    def _within(self, field, value, low, high, harmonic=False):
        too_fast = harmonic and value * self.frequency > 102000
        if not low <= value <= high or too_fast:
            self.esr |= ESR_EXECUTION
        else:
            setattr(self, "harmonic" if harmonic else field, value)
        return True

    def _query(self, command):
        if command == "*IDN?":
            return self.idn
        if command == "*ESR?":
            esr, self.esr = self.esr, 0
            return str(esr)
        if command == "ERRS?":
            errs, self.errs = self.errs, 0
            return str(errs)
        if command == "LIAS?":
            return str(self.lias)
        if command == "FMOD?":
            return str(self.fmod)
        if command == "HARM?":
            return str(self.harmonic)
        if command == "FREQ?":
            return f"{self.frequency:.6E}"
        if command == "ISRC?":
            return str(self.isrc)
        if command == "OFLT?":
            return str(self.oflt)
        if command == "OFSL?":
            return str(self.ofsl)
        if command == "SLVL?":
            return f"{self.sine:.3f}"
        if command == "SNAP? 1,2":
            self.snaps += 1
            if self.isrc_after_snaps and self.snaps >= self.isrc_after_snaps[0]:
                self.isrc = self.isrc_after_snaps[1]
            return f"{self.x:.6E},{self.y:.6E}"
        found = re.fullmatch(r"(AUXV|OAUX)\? ([1-4])", command)
        if found:
            values = self.aux if found.group(1) == "AUXV" else self.aux_in
            return f"{values[int(found.group(2)) - 1]:.3f}"
        return None
