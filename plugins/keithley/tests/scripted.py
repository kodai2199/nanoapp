"""``ScriptedKeithley(model)``: a Keithley that answers the command subset the drivers use.

It holds what the real instrument holds (per channel the output state, the source function,
the level and the current limit; the terminals; the error queue), answers ``*IDN?`` like the
model, records every line in ``lines`` and puts an error in the queue for a command it does
not know, so a driver straying from the subset shows up. A TSP query carries a number that
the reply gives back first. A reply can be late: it stays to be read. A resistor sits on the
output so the currents are plausible. Nothing here imports VISA.
"""

import re

IDN = {
    "2400": "KEITHLEY INSTRUMENTS INC.,MODEL 2400,4012345,C32 Mar 31 2015 09:32:39/A02  /W/N",
    "2420": "KEITHLEY INSTRUMENTS INC.,MODEL 2420,4023456,C32 Mar 31 2015 09:32:39/A02  /W/N",
    "6430": "KEITHLEY INSTRUMENTS INC.,MODEL 6430,4034567,C32 Mar 31 2015 09:32:39/A02  /W/N",
    "2612": "Keithley Instruments Inc., Model 2612, 1234567, 2.1.0",
    "2612B": "Keithley Instruments Inc., Model 2612B, 7654321, 3.3.1",
}
RESISTOR = 1e6
SCPI_FAMILY = ("2400", "2420", "6430")


class ScriptedKeithley:
    def __init__(self, model, *, idn=None, mep=1):
        self.model = model
        self.idn = idn if idn is not None else IDN[model]
        self.tsp = model.startswith("2612")
        self.mep = mep  # :SYST:MEP:STAT?: 0 is the 488.1 mode
        self.channels = ("a", "b") if self.tsp else ("out",)
        self.output = {c: False for c in self.channels}
        self.func = {c: "VOLT" for c in self.channels}
        self.level = {c: 0.0 for c in self.channels}
        self.limit = {c: 1e-6 for c in self.channels}
        self.ilevel = {c: 0.0 for c in self.channels}  # level while sourcing current
        self.vlimit = {c: 21.0 for c in self.channels}  # voltage limit, current source
        self.external = {c: 0.0 for c in self.channels}  # what a voltmeter finds
        self.terminals = "FRON"
        self.errors = []
        self.lines = []  # ("write" or "query", text), in order
        self.refuse = {}  # a text a written line holds -> the error it queues
        self.closed = False
        self.unread = []  # replies not read yet, the oldest first
        self.late = False  # the next query times out, and its reply stays unread

    # What a test sets up before the driver connects.
    def preset(self, channel, *, on, func="VOLT", level=0.0, external=0.0):
        self.output[channel], self.func[channel], self.level[channel] = on, func, level
        self.external[channel] = external

    @property
    def writes(self):
        return [text for kind, text in self.lines if kind == "write"]

    def all_lines(self):
        return [text for _, text in self.lines]

    def current(self, channel):
        if not self.output[channel]:
            return 0.0
        if self.func[channel] == "CURR":
            return self.ilevel[channel]
        amps = self.level[channel] / RESISTOR
        return max(-self.limit[channel], min(self.limit[channel], amps))

    def volts(self, channel):
        """The voltage a reading gives: the level, or across the terminals of a 0 A source."""
        if self.func[channel] == "CURR":
            top = self.vlimit[channel]
            return (
                max(-top, min(top, self.external[channel]))
                if self.output[channel]
                else 0.0
            )
        return self.level[channel]

    # The link the drivers are given.
    def close(self):
        self.closed = True

    def write(self, command):
        self.lines.append(("write", command))
        for text, error in self.refuse.items():
            if text in command:
                self.errors.append(error)
                return
        if not (self._tsp_write(command) if self.tsp else self._scpi_write(command)):
            self._unknown(command)

    def query(self, command):
        number = re.fullmatch(r"print\((\d+), (.+)\)", command) if self.tsp else None
        line = f"print({number[2]})" if number else command
        self.lines.append(("query", line))
        if command == "*IDN?":
            answer = self.idn
        elif not self.tsp:
            answer = self._scpi_query(command)
        else:  # only the numbered form is known
            answer = self._tsp_query(number[2]) if number else None
            if answer is not None:
                answer = f"{float(number[1]):.5e}\t{answer}"
        if answer is None:
            self._unknown(command)
            answer = ""
        self.unread.append(answer)
        if self.late:
            self.late = False
            raise TimeoutError("no reply yet")
        return self.read()

    def read(self):
        if not self.unread:
            raise TimeoutError("no reply")
        return self.unread.pop(0)

    def _unknown(self, command):
        if self.tsp:
            self.errors.append('-285,"TSP Syntax error at line 1: unexpected symbol"')
        else:
            self.errors.append(f'-113,"Undefined header; {command}"')

    # SCPI: the 2400 family
    def _scpi_write(self, command):
        ch = "out"
        if command == "*RST":
            self.__init__(self.model, idn=self.idn, mep=self.mep)
        elif command in (":SOUR:FUNC VOLT", ":SOUR:FUNC CURR"):
            self.func[ch] = command[-4:]
        elif command == ":OUTP ON":
            self.output[ch] = True
        elif command == ":OUTP OFF":
            self.output[ch] = False
        elif found := re.fullmatch(r":SOUR:VOLT:LEV (\S+)", command):
            self.level[ch] = float(found.group(1))
        elif found := re.fullmatch(r":SENS:CURR:PROT (\S+)", command):
            self.limit[ch] = float(found.group(1))
        elif found := re.fullmatch(r":SOUR:CURR:LEV (\S+)", command):
            self.ilevel[ch] = float(found.group(1))
        elif found := re.fullmatch(r":SENS:VOLT:PROT (\S+)", command):
            self.vlimit[ch] = float(found.group(1))
        elif command in (
            ":SOUR:CURR:MODE FIXED",
            ":SOUR:CURR:RANG:AUTO ON",
            ":SENS:VOLT:RANG:AUTO ON",
        ):
            pass
        elif command in (
            ":SOUR:VOLT:MODE FIXED",
            ":SOUR:VOLT:RANG:AUTO ON",
            ":SENS:FUNC:CONC ON",
            ':SENS:FUNC "VOLT","CURR"',
            ":FORM:ELEM VOLT,CURR",
            ":SENS:CURR:RANG:AUTO ON",
        ):
            pass
        else:
            return False
        return True

    def _scpi_query(self, command):
        ch = "out"
        if command == ":OUTP:STAT?":
            return str(int(self.output[ch]))
        if command == ":SOUR:FUNC?":
            return self.func[ch]
        if command == ":SOUR:VOLT?":
            return f"{self.level[ch]:+.6E}"
        if command == ":SOUR:CURR:LEV?":
            return f"{self.ilevel[ch]:+.6E}"
        if command == ":ROUT:TERM?":
            return self.terminals
        if command == ":SYST:MEP:STAT?":
            return str(self.mep)
        if command == ":SYST:ERR?":
            return self.errors.pop(0) if self.errors else '0,"No error"'
        if command in (":READ?", ":MEAS?", ":INIT"):
            self.output[ch] = True  # the real one switches its output on by itself
            return f"{self.volts(ch):+.6E},{self.current(ch):+.6E}"
        return None

    # TSP: the 2600 series
    def _tsp_write(self, command):
        found = re.fullmatch(r"smu([ab])\.(\S+) = (.+)", command)
        if not found:
            return False
        ch, name, value = found.groups()
        smu = f"smu{ch}"
        if name == "source.func" and value in (
            f"{smu}.OUTPUT_DCVOLTS",
            f"{smu}.OUTPUT_DCAMPS",
        ):
            self.func[ch] = "VOLT" if value.endswith("VOLTS") else "CURR"
        elif name == "source.output" and value in (
            f"{smu}.OUTPUT_ON",
            f"{smu}.OUTPUT_OFF",
        ):
            self.output[ch] = value.endswith("_ON")
        elif name == "source.levelv":
            self.level[ch] = float(value)
        elif name == "source.limiti":
            self.limit[ch] = float(value)
        elif name == "source.leveli":
            self.ilevel[ch] = float(value)
        elif name == "source.limitv":
            self.vlimit[ch] = float(value)
        elif (
            name
            in (
                "source.autorangev",
                "measure.autorangei",
                "source.autorangei",
                "measure.autorangev",
            )
            and value == f"{smu}.AUTORANGE_ON"
        ):
            pass
        else:
            return False
        return True

    def _tsp_query(self, expression):
        if expression == "errorqueue.count":
            return f"{len(self.errors):.5e}"
        if expression == "errorqueue.next()":
            code, _, text = self.errors.pop(0).partition(",")
            return f"{float(code):.5e}\t{text.strip(chr(34))}\t2.00000e+00\t0.00000e+00"
        found = re.fullmatch(r"smu([ab])\.(.+)", expression)
        if not found:
            return None
        ch, what = found.groups()
        if what == "source.output":
            return f"{float(self.output[ch]):.5e}"
        if what == "source.func":
            return "1.00000e+00" if self.func[ch] == "VOLT" else "0.00000e+00"
        if what == "source.levelv":
            return f"{self.level[ch]:.5e}"
        if what == "source.leveli":
            return f"{self.ilevel[ch]:.5e}"
        if what == "measure.v()":
            return f"{self.volts(ch) if self.output[ch] else 0.0:.5e}"
        if what == "measure.i()":
            return f"{self.current(ch):.5e}"
        return None
