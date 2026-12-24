"""The Keithley 2612: TSP over GPIB, channels ``a`` and ``b`` (``smua`` and ``smub``)."""

from nanoapp_sdk import driver

from keithley.base import OUTPUT_CHECK, Keithley
from keithley.models import TSP_MODELS


@driver(name="Keithley 2612", channels=("a", "b"), switches=OUTPUT_CHECK)
class Keithley2612(Keithley):
    """A 2612, 2612A or 2612B; each channel is configured and limited on its own."""

    MODELS = TSP_MODELS

    def _probe_note(self, probe, idn):
        return ""

    def _get(self, channel, what):
        return float(self._link.query(f"print(smu{channel}.{what})").split("\t")[0])

    def _state(self, channel):
        on = self._get(channel, "source.output") == 1
        current = self._get(channel, "source.func") == 0  # smua.OUTPUT_DCAMPS
        return on, current

    def _programmed(self, channel):
        return self._get(channel, "source.levelv")

    def _programmed_current(self, channel):
        return self._get(channel, "source.leveli")

    def _configure(self, channel, amps, switch_function=True):
        smu = f"smu{channel}"
        for command in (
            f"{smu}.source.func = {smu}.OUTPUT_DCVOLTS",
            f"{smu}.source.autorangev = {smu}.AUTORANGE_ON",
            f"{smu}.measure.autorangei = {smu}.AUTORANGE_ON",
            f"{smu}.source.limiti = {amps:.9g}",
        ):
            if (
                switch_function
                or command != f"{smu}.source.func = {smu}.OUTPUT_DCVOLTS"
            ):
                self._link.write(command)

    def _errors(self, channel):
        found = []
        for _ in range(int(float(self._link.query("print(errorqueue.count)")))):
            code, _, rest = self._link.query("print(errorqueue.next())").partition("\t")
            found.append(f"{float(code):g}, {rest.split(chr(9))[0]}")
        return found

    def _set_level(self, channel, volts):
        self._link.write(f"smu{channel}.source.levelv = {volts:.9g}")

    def _output_is_on(self, channel):
        return self._get(channel, "source.output") == 1

    def _output_on(self, channel):
        self._link.write(f"smu{channel}.source.output = smu{channel}.OUTPUT_ON")

    def _read(self, channel):
        return self._get(channel, "measure.v()"), self._get(channel, "measure.i()")

    def _configure_voltmeter(self, channel, volts):
        """A 0 A source under a voltage limit; the output is off."""
        smu = f"smu{channel}"
        for command in (
            f"{smu}.source.func = {smu}.OUTPUT_DCAMPS",
            f"{smu}.source.autorangei = {smu}.AUTORANGE_ON",
            f"{smu}.measure.autorangev = {smu}.AUTORANGE_ON",
            f"{smu}.source.leveli = 0",
            f"{smu}.source.limitv = {volts:.9g}",
        ):
            self._link.write(command)

    def _output_off(self, channel):
        self._link.write(f"smu{channel}.source.output = smu{channel}.OUTPUT_OFF")

    def _voltage_function(self, channel):
        smu = f"smu{channel}"
        self._link.write(f"{smu}.source.func = {smu}.OUTPUT_DCVOLTS")
