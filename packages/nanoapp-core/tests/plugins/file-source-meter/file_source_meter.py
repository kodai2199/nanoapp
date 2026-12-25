"""A test-only source meter whose state lives in a folder, outside the process.

The address is the folder. In it: ``voltages.jsonl`` (every voltage sent, in order),
``limits.jsonl`` (every current limit sent), ``connects.jsonl`` (one line per successful connect) and an optional ``flags.json``,
re-read at the start of every method:
``{"hang": [method, ...], "fail": [method, ...], "fail_after": [method, ...],
"fail_connect_from": n, "only_on_connect": n, "log_reads": true}``. ``fail_after`` (only
``set_voltage`` honours it) applies the voltage and then raises, as a lost reply does.
``only_on_connect`` limits ``hang`` and ``fail`` to the n-th connection to the folder (counted in ``connects.jsonl``), so a worker started
again (connection n + 1) behaves normally.
"""

import json
import os
import time
from pathlib import Path

from nanoapp_sdk import Switch, driver, kinds

CHANNELS = ("a", "b")


class DCMeter(kinds.Kind):
    """As the Keithley's: its own ``make_safe``, which leaves an output nothing changed."""

    methods = ("meter_voltage", "end_meter", "set_voltage", "measure_voltage")
    limits = ("max_voltage", "max_step", "step_delay")
    limit_units = {"max_voltage": "V", "max_step": "V", "step_delay": "s"}
    setting = ("voltage", "V", "set_voltage")
    level = "measure_voltage"
    bound = "max_voltage"
    safe = "end_meter"
    at_end = ("zero",)

    @classmethod
    def make_safe(cls, link):
        link.send(cls.safe)


@driver(
    name="File source meter",
    channels=CHANNELS,
    switches={"spare": Switch("A test switch", help="Does nothing; a test reads it.")},
)
class FileSourceMeter(kinds.SourceMeter, DCMeter):
    def __init__(self):
        self._dir = None
        self._connection = 0  # which connection to the folder this is

    def _flags(self, method):
        """Apply the flags for ``method``: block forever, raise, or return them."""
        flags = {}
        if self._dir is not None:
            try:
                text = (self._dir / "flags.json").read_text(encoding="utf-8")
                flags = json.loads(text) if text.strip() else {}
            except FileNotFoundError:
                pass
        only = flags.get("only_on_connect")
        if only is not None and only != self._connection:
            return flags
        if method in flags.get("hang", ()):
            while True:
                time.sleep(0.05)
        if method in flags.get("exit", ()):
            os._exit(1)  # the worker is lost in this very call
        if method in flags.get("fail", ()):
            raise RuntimeError(f"file-source-meter: {method} told to fail")
        return flags

    def _append(self, name, record):
        with open(self._dir / name, "a", encoding="utf-8") as file:
            file.write(json.dumps(record) + "\n")
            file.flush()  # a killed worker loses nothing; an fsync could stall a call for seconds

    def _read(self, name):
        try:
            text = (self._dir / name).read_text(encoding="utf-8")
        except FileNotFoundError:
            return []
        return [json.loads(line) for line in text.splitlines() if line.strip()]

    def _last(self):
        last = dict.fromkeys(CHANNELS, 0.0)
        for record in self._read("voltages.jsonl"):
            last[record["channel"]] = record["volts"]
        return last

    def _channel(self, channel):
        if channel not in CHANNELS:
            raise ValueError(f"file-source-meter: no channel {channel!r}")
        return channel

    def connect(self, address):
        self._dir = Path(address)
        if not self._dir.is_absolute():
            # A relative address would resolve in the plugin's own folder, inside the repository.
            raise RuntimeError(
                f"file-source-meter: the address must be a whole path, not {address!r}"
            )
        self._dir.mkdir(parents=True, exist_ok=True)
        self._connection = len(self._read("connects.jsonl")) + 1
        flags = self._flags("connect")
        first_failing = flags.get("fail_connect_from")
        if first_failing is not None and self._connection >= first_failing:
            raise RuntimeError("file-source-meter: connect told to fail")
        self._append("connects.jsonl", {"address": str(self._dir)})

    def disconnect(self):
        self._flags("disconnect")

    def identify(self):
        self._flags("identify")
        return f"File source meter {self._dir.name}"

    def set_current_limit(self, channel, amps):
        self._flags("set_current_limit")
        self._append(
            "limits.jsonl", {"channel": self._channel(channel), "amps": float(amps)}
        )

    def set_voltage(self, channel, volts):
        flags = self._flags("set_voltage")
        self._append(
            "voltages.jsonl", {"channel": self._channel(channel), "volts": float(volts)}
        )
        if "set_voltage" in flags.get("fail_after", ()):
            raise RuntimeError("file-source-meter: set_voltage failed after applying")

    def measure_voltage(self, channel):
        flags = self._flags("measure_voltage")
        if flags.get(
            "log_reads"
        ):  # tests count the instruments' reads: no experiment asks this
            self._append("reads.jsonl", {"channel": self._channel(channel)})
        level = self._last()[self._channel(channel)]
        return min(level, flags.get("clamp", level))  # a source meter in compliance

    def meter_voltage(self, channel):
        return self.measure_voltage(channel)

    def end_meter(self, channel):
        self._flags("end_meter")  # "as is": nothing was changed, nothing to put back

    def measure_current(self, channel):
        self._flags("measure_current")
        self._channel(channel)
        last = self._last()
        # Deterministic: 1 uA per volt of the two channel voltages added together.
        return 1e-6 * (last["a"] + last["b"])

    def write(self, command):
        self._flags("write")
        raise ValueError(f"file-source-meter accepts no write: {command!r}")

    def query(self, command):
        self._flags("query")
        if command == "*IDN?":
            return f"File source meter {self._dir.name}"
        raise ValueError(f"file-source-meter does not know {command!r}")
