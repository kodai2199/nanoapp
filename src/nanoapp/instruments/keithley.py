import time
from typing import Any

from .base import BaseInstrument


class KeithleyChannel:
    """Abstraction for a single Keithley SMU (Source Measure Unit) channel.

    Provides standardized methods for setting voltage, reading voltage and current,
    configuring safe sweep parameters, and controlling channel output state.
    """

    def __init__(self, channel_id: str, smu_obj: Any):
        self._channel_id = str(channel_id).upper()
        self._smu = smu_obj

    @property
    def channel_id(self) -> str:
        """Channel identifier (e.g. 'A', 'B')."""
        return self._channel_id

    @property
    def name(self) -> str:
        """Channel name alias."""
        return self._channel_id

    @property
    def smu(self) -> Any:
        """Underlying QCoDeS SMU object."""
        return self._smu

    @property
    def voltage_parameter(self) -> Any:
        """Return the QCoDeS voltage parameter object."""
        return getattr(self._smu, "volt", None)

    @property
    def current_parameter(self) -> Any:
        """Return the QCoDeS current parameter object."""
        return getattr(self._smu, "curr", None)

    def set_safe_parameters(self, step: float, delay: float) -> None:
        """Set safe step size and inter-step delay for parameter sweeps."""
        volt_attr = getattr(self._smu, "volt", None)
        if volt_attr is not None:
            try:
                setattr(volt_attr, "step", step)
                setattr(volt_attr, "inter_delay", delay)
            except (AttributeError, TypeError):
                pass
        if hasattr(self._smu, "step"):
            try:
                setattr(self._smu, "step", step)
            except (AttributeError, TypeError):
                pass
        if hasattr(self._smu, "inter_delay"):
            try:
                setattr(self._smu, "inter_delay", delay)
            except (AttributeError, TypeError):
                pass

    def goto(self, value: float) -> None:
        """Ramp or set target voltage value in Volts."""
        if hasattr(self._smu, "volt"):
            self._smu.volt(value)
        elif callable(self._smu):
            self._smu(value)

    def read_v(self) -> float:
        """Read voltage measurement in Volts."""
        if hasattr(self._smu, "volt"):
            return float(self._smu.volt())
        return 0.0

    def read_i(self) -> float:
        """Read current measurement in Amperes."""
        if hasattr(self._smu, "curr"):
            return float(self._smu.curr())
        return 0.0

    def return_to_zero(self) -> None:
        """Return target voltage to 0 V."""
        self.goto(0.0)

    @property
    def output(self) -> bool:
        """Get channel output state."""
        if hasattr(self._smu, "output"):
            return bool(self._smu.output())
        return False

    @output.setter
    def output(self, enable: bool = False) -> None:
        """Set channel output state."""
        if hasattr(self._smu, "output"):
            self._smu.output(enable)


class Keithley(BaseInstrument):
    """Abstract Base Class for Keithley instruments, inheriting from BaseInstrument.

    Provides channel management, dependency checking, parameter configuration,
    and reset mechanisms.
    """

    def __init__(self, name: str, address: str):
        super().__init__()
        self._name = name
        self._address = address
        self._channels: dict[str, KeithleyChannel] = {}
        self._station = None
        self._instrument = None

    @property
    def name(self) -> str:
        """Return the instrument name."""
        return self._name

    @property
    def address(self) -> str:
        """Return the VISA address of the instrument."""
        return self._address

    @property
    def channels(self) -> dict[str, KeithleyChannel]:
        """Return dictionary of available channels."""
        return self._channels

    def get_channel(self, channel_id: str | int = "A") -> KeithleyChannel:
        """Get a KeithleyChannel by identifier ('A', 'B', 0, 1, etc.)."""
        if isinstance(channel_id, int):
            keys = list(self._channels.keys())
            if 0 <= channel_id < len(keys):
                return self._channels[keys[channel_id]]
            raise IndexError(f"Channel index {channel_id} out of range for {self._name}")

        ch_key = str(channel_id).upper()
        if ch_key in self._channels:
            return self._channels[ch_key]
        raise KeyError(f"Channel '{channel_id}' not found in {self._name}. Available: {list(self._channels.keys())}")

    def __getitem__(self, key: str | int) -> KeithleyChannel:
        """Subscript access for channels, e.g. inst['A'] or inst[0]."""
        return self.get_channel(key)

    @classmethod
    def check_python_dependencies(cls) -> tuple[bool, list[str]]:
        """Check whether python dependencies for Keithley instruments are available."""
        missing = []
        try:
            import qcodes  # noqa: F401
        except ImportError:
            missing.append("qcodes")

        try:
            import pyvisa  # noqa: F401
        except ImportError:
            missing.append("pyvisa")

        is_available = len(missing) == 0
        return is_available, missing

    @classmethod
    def check_system_dependencies(cls) -> tuple[bool, str]:
        """Check whether system dependencies (VISA backend / PyVISA) are available."""
        missing = []
        try:
            import pyvisa

            try:
                rm = pyvisa.ResourceManager()
                rm.close()
            except Exception:
                missing.append("VISA backend library (e.g. NI-VISA or PyVISA-py)")
        except ImportError:
            missing.append("pyvisa python package")

        if not missing:
            return True, ""
        msg = f"Missing system dependencies: {', '.join(missing)}. Please install VISA drivers or run 'uv add pyvisa-py'."
        return False, msg

    def _read_property_impl(self, hardware_name: str) -> Any:
        """Read property value from underlying hardware channel."""
        if ":" in hardware_name:
            ch_id, param = hardware_name.split(":", 1)
            ch = self.get_channel(ch_id)
        else:
            ch = self.get_channel("A")
            param = hardware_name

        if param in ("volt", "v", "voltage"):
            return ch.read_v()
        elif param in ("curr", "i", "current"):
            return ch.read_i()
        elif param == "output":
            return ch.output
        raise KeyError(f"Unknown hardware parameter '{param}'")

    def _write_property_impl(self, hardware_name: str, value: Any) -> None:
        """Write property value to underlying hardware channel."""
        if ":" in hardware_name:
            ch_id, param = hardware_name.split(":", 1)
            ch = self.get_channel(ch_id)
        else:
            ch = self.get_channel("A")
            param = hardware_name

        if param in ("volt", "v", "voltage"):
            ch.goto(float(value))
        elif param == "output":
            ch.output = bool(value)
        else:
            raise KeyError(f"Hardware parameter '{param}' is not writeable")

    def reset(self) -> bool:
        """Reset the Keithley instrument to default state."""
        if self._instrument is not None:
            self._instrument.reset()
            time.sleep(0.5)
            return True
        return False

    def set_safe_parameters(self, safe_parameters: tuple[float, float] | dict[str, tuple[float, float]]) -> None:
        """Set safe parameters across all channels or per-channel.

        Args:
            safe_parameters: tuple (step, delay) or dict {channel_id: (step, delay)}
        """
        if isinstance(safe_parameters, (tuple, list)) and len(safe_parameters) == 2:
            step, delay = safe_parameters
            for ch in self._channels.values():
                ch.set_safe_parameters(step, delay)
        elif isinstance(safe_parameters, dict):
            for ch_id, params in safe_parameters.items():
                ch_key = str(ch_id).upper()
                if ch_key in self._channels and isinstance(params, (tuple, list)) and len(params) == 2:
                    self._channels[ch_key].set_safe_parameters(params[0], params[1])
        else:
            raise ValueError("safe_parameters must be a (step, delay) tuple or a dict {channel_id: (step, delay)}")


class Keithley2400(Keithley):
    """Single-channel Keithley 2400 SMU Instrument."""

    def __init__(self, address: str, identity: str = "1", base_name: str = "Keithley2400"):
        inst_name = f"{base_name}_{identity}"
        super().__init__(name=inst_name, address=address)
        self.identity = identity

        import qcodes as qc
        from qcodes.instrument_drivers.Keithley.Keithley_2400 import Keithley2400 as QC_Keithley2400

        self.station = qc.Station()
        self.keithley = QC_Keithley2400(inst_name, address)
        self._instrument = self.keithley
        self.station.add_component(self.keithley)

        self.keithley.reset()
        time.sleep(0.5)
        self.keithley.write(":ROUT:TERM REAR")
        self.keithley.output(True)

        channel_a = KeithleyChannel("A", self.keithley)
        self._channels = {"A": channel_a}

        self.add_property("voltage", "A:volt", "Voltage", readable=True, writeable=True)
        self.add_property("current", "A:curr", "Current", readable=True, writeable=False)
        self.add_property("output", "A:output", "Output State", readable=True, writeable=True)

    @property
    def channel(self) -> KeithleyChannel:
        """Return primary single channel."""
        return self._channels["A"]


class Keithley2612(Keithley):
    """Dual-channel Keithley 2612 SMU Instrument."""

    def __init__(self, address: str, base_name: str = "Keithley2612"):
        super().__init__(name=base_name, address=address)

        import qcodes as qc
        from qcodes.instrument_drivers.Keithley.Keithley_2612 import Keithley2612 as QC_Keithley2612

        self.station = qc.Station()
        self.keithley = QC_Keithley2612(base_name, address)
        self._instrument = self.keithley
        self.station.add_component(self.keithley)

        self.keithley.reset()
        time.sleep(0.5)
        self.keithley.smua.output(True)
        self.keithley.smub.output(True)

        ch_a = KeithleyChannel("A", self.keithley.smua)
        ch_b = KeithleyChannel("B", self.keithley.smub)
        self._channels = {"A": ch_a, "B": ch_b}

        self.add_property("voltage_A", "A:volt", "Voltage Channel A", readable=True, writeable=True)
        self.add_property("current_A", "A:curr", "Current Channel A", readable=True, writeable=False)
        self.add_property("output_A", "A:output", "Output State Channel A", readable=True, writeable=True)
        self.add_property("voltage_B", "B:volt", "Voltage Channel B", readable=True, writeable=True)
        self.add_property("current_B", "B:curr", "Current Channel B", readable=True, writeable=False)
        self.add_property("output_B", "B:output", "Output State Channel B", readable=True, writeable=True)

