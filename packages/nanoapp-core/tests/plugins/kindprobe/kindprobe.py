"""A test-only driver with kinds the live instruments must walk by the driver's declaration.

``ref`` plays a frequency source that only keeps (its setter refuses zero), ``aux`` a DC
source that can be zeroed, ``odd`` a source whose level and reading are named unlike its
setting. The address is a folder: ``sets.jsonl`` lists every ``(channel, method, value)``
sent, in order. ``odd`` starts at 1.0 V, so a walk from it must read the level first.
``read_back.json``, when it exists, is what ``get_v`` and ``level`` answer instead (JSON,
so a test can have them read junk: ``9.91e37``, ``true``, ``"1.5"``, ``NaN``).
"""

import json
from pathlib import Path

from nanoapp_sdk import driver, experiment, kinds


class FrequencySource(kinds.Kind):
    label = {"en": "Frequency source", "it": "Sorgente di frequenza"}
    methods = ("set_frequency", "frequency")
    limits = ("max_frequency",)
    limit_units = {"max_frequency": "Hz"}
    readings = (("frequency", "Hz", "frequency"),)
    setting = ("frequency", "Hz", "set_frequency")
    level = "frequency"
    bound = "max_frequency"
    at_end = ("keep",)


class DCSource(kinds.Kind):
    label = {"en": "DC source", "it": "Sorgente DC"}
    methods = ("set_level", "level")
    limits = ("max_level", "max_step", "step_delay")
    limit_units = {"max_level": "V", "max_step": "V", "step_delay": "s"}
    readings = (("level", "V", "level"),)
    setting = ("level", "V", "set_level")
    level = "level"
    bound = "max_level"
    at_end = ("zero", "keep")


class OddSource(kinds.Kind):
    label = {"en": "Odd source", "it": "Sorgente strana"}
    methods = ("set_v", "get_v")
    limits = ("max_v", "max_step", "step_delay")
    limit_units = {"max_v": "V", "max_step": "V", "step_delay": "s"}
    readings = (("v_meas", "V", "get_v"),)
    setting = ("voltage", "V", "set_v")
    level = "get_v"
    bound = "max_v"
    at_end = ("zero", "keep")


class FloorSource(kinds.Kind):
    label = {"en": "Floor source", "it": "Sorgente con minimo"}
    methods = ("set_amp", "get_amp")
    limits = ("max_step", "step_delay")
    limit_units = {"max_step": "V", "step_delay": "s"}
    readings = (("amp", "V", "get_amp"),)
    setting = ("amp", "V", "set_amp")
    level = "get_amp"
    zero = 0.004  # cannot be 0: its smallest level
    at_end = ("keep",)


@driver(
    name="Kind probe",
    simulated=True,  # off unless the instruments show simulated instruments: no search finds it
    channels={
        "ref": (FrequencySource,),
        "aux": (DCSource,),
        "odd": (OddSource,),
        "floor": (FloorSource,),
    },
)
class KindProbe(FrequencySource, DCSource, OddSource, FloorSource):
    def __init__(self):
        self._dir = None
        self._frequency = 1000.0
        self._level = 0.0
        self._odd = 1.0
        self._amp = 0.004

    def connect(self, address):
        self._dir = Path(address)
        self._dir.mkdir(parents=True, exist_ok=True)

    def identify(self):
        return "Kind probe"

    def _sent(self, channel, method, value):
        with open(self._dir / "sets.jsonl", "a", encoding="utf-8") as file:
            file.write(json.dumps([channel, method, float(value)]) + "\n")

    def set_frequency(self, channel, hertz):
        if not 0.001 <= hertz <= 102000.0:
            raise ValueError(f"frequency must be 0.001 to 102000 Hz; got {hertz!r}")
        self._sent(channel, "set_frequency", hertz)
        self._frequency = float(hertz)

    def frequency(self, channel):
        return self._frequency

    def set_level(self, channel, volts):
        self._sent(channel, "set_level", volts)
        self._level = float(volts)

    def _junk(self, value):
        try:
            return json.loads((self._dir / "read_back.json").read_text("utf-8"))
        except FileNotFoundError:
            return value

    def level(self, channel):
        return self._junk(self._level)

    def set_v(self, channel, volts):
        self._sent(channel, "set_v", volts)
        self._odd = float(volts)

    def set_amp(self, channel, volts):
        self._sent(channel, "set_amp", volts)
        self._amp = float(volts)

    def get_amp(self, channel):
        return self._junk(self._amp)

    def get_v(self, channel):
        return self._junk(self._odd)


@experiment(name="Probe", columns={"f": "Hz"})
def probe(run, osc: FrequencySource, dc: DCSource):
    run.emit(f=1.0)


@experiment(name="Odd probe", columns={"v": "V"})
def odd_probe(run, odd: OddSource):
    run.emit(v=1.0)


@experiment(name="Floor probe", columns={"a": "V"})
def floor_probe(run, floored: FloorSource):
    run.emit(a=1.0)
