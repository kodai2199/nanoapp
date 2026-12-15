"""The Keithley 2400, 2420 and 6430: SCPI over GPIB, one channel, ``out``."""

from nanoapp_sdk import driver

from keithley.base import Keithley
from keithley.models import SCPI_MODELS


def _number(text):
    return float(text.strip().split(",")[0])


@driver(name="Keithley 2400 / 2420 / 6430", channels=("out",))
class KeithleySCPI(Keithley):
    """A 2400-family source meter, its source function kept on voltage."""

    MODELS = SCPI_MODELS

    def _probe_note(self, probe, idn):
        if int(_number(probe.query(":SYST:MEP:STAT?"))) == 0:
            return " (488.1 mode: switch it to SCPI in MENU › COMMUNICATION)"
        return ""

    def _state(self, channel):
        on = int(_number(self._link.query(":OUTP:STAT?"))) == 1
        function = self._link.query(":SOUR:FUNC?").strip('" ').upper()
        return on, function.startswith("CURR")

    def _programmed(self, channel):
        return _number(self._link.query(":SOUR:VOLT?"))

    def _configure(self, channel, amps):
        for command in (
            ":SOUR:FUNC VOLT",
            ":SOUR:VOLT:MODE FIXED",
            ":SOUR:VOLT:RANG:AUTO ON",
            ":SENS:FUNC:CONC ON",
            ':SENS:FUNC "VOLT","CURR"',
            ":FORM:ELEM VOLT,CURR",
            ":SENS:CURR:RANG:AUTO ON",
            f":SENS:CURR:PROT {amps:.9g}",
        ):
            self._link.write(command)

    def _errors(self, channel):
        found = []
        for _ in range(20):
            answer = self._link.query(":SYST:ERR?").strip()
            if answer.startswith("0,"):
                break
            found.append(answer)
        return found

    def _set_level(self, channel, volts):
        self._link.write(f":SOUR:VOLT:LEV {volts:.9g}")

    def _output_on(self, channel):
        self._link.write(":OUTP ON")

    def _read(self, channel):
        fields = self._link.query(":READ?").split(",")
        return float(fields[0]), float(fields[1])
