import unittest

from src.nanoapp.instruments.base import BaseInstrument
from src.nanoapp.instruments.keithley import (
    Keithley,
    KeithleyChannel,
    Keithley2400,
    Keithley2612,
)


class DummyParameter:
    def __init__(self, initial_val=0.0):
        self.val = initial_val
        self.step = None
        self.inter_delay = None

    def __call__(self, val=None):
        if val is not None:
            self.val = val
        return self.val


class DummySMU:
    def __init__(self):
        self.volt = DummyParameter(0.0)
        self.curr = DummyParameter(0.001)
        self.output_val = False
        self.step = 0.01
        self.inter_delay = 0.1

    def output(self, val=None):
        if val is not None:
            self.output_val = val
        return self.output_val


class ConcreteTestInstrument(BaseInstrument):
    def __init__(self):
        super().__init__()
        self.state = {"hw_in": 42.0, "hw_out": 0.0}
        self.add_property("input_prop", "hw_in", "Input Property", readable=True, writeable=False)
        self.add_property("output_prop", "hw_out", "Output Property", readable=False, writeable=True)
        self.add_property("rw_prop", "hw_rw", "RW Property", readable=True, writeable=True)

    def _read_property_impl(self, hardware_name: str):
        if hardware_name in self.state:
            return self.state[hardware_name]
        return 100.0

    def _write_property_impl(self, hardware_name: str, value):
        self.state[hardware_name] = value

    @classmethod
    def check_python_dependencies(cls) -> tuple[bool, list[str]]:
        return True, []

    @classmethod
    def check_system_dependencies(cls) -> tuple[bool, str]:
        return True, ""

    def reset(self) -> bool:
        self.state = {"hw_in": 42.0, "hw_out": 0.0}
        return True


class TestKeithleyAbstraction(unittest.TestCase):
    def test_keithley_channel_methods(self):
        smu = DummySMU()
        ch = KeithleyChannel("A", smu)

        self.assertEqual(ch.channel_id, "A")
        self.assertEqual(ch.name, "A")
        self.assertEqual(ch.smu, smu)
        self.assertIs(ch.voltage_parameter, smu.volt)
        self.assertIs(ch.current_parameter, smu.curr)

        ch.set_safe_parameters(step=0.005, delay=0.2)
        self.assertEqual(smu.volt.step, 0.005)
        self.assertEqual(smu.volt.inter_delay, 0.2)

        ch.goto(2.5)
        self.assertEqual(ch.read_v(), 2.5)
        self.assertEqual(ch.read_i(), 0.001)

        ch.return_to_zero()
        self.assertEqual(ch.read_v(), 0.0)

        # Output property testing
        ch.output = True
        self.assertTrue(ch.output)
        ch.output = False
        self.assertFalse(ch.output)

    def test_keithley_base_inheritance(self):
        self.assertTrue(issubclass(Keithley, BaseInstrument))

    def test_dependency_checks(self):
        is_py_ok, py_missing = Keithley.check_python_dependencies()
        self.assertIsInstance(is_py_ok, bool)
        self.assertIsInstance(py_missing, list)

        is_sys_ok, sys_msg = Keithley.check_system_dependencies()
        self.assertIsInstance(is_sys_ok, bool)
        self.assertIsInstance(sys_msg, str)

    def test_base_instrument_properties_and_access(self):
        inst = ConcreteTestInstrument()

        # Check properties metadata structure
        props = inst.get_properties()
        self.assertIn("input_prop", props)
        self.assertEqual(props["input_prop"]["hardware_name"], "hw_in")
        self.assertEqual(props["input_prop"]["visible_name"], "Input Property")
        self.assertTrue(props["input_prop"]["readable"])
        self.assertFalse(props["input_prop"]["writeable"])

        # Check filtering list_properties
        self.assertEqual(inst.list_properties("r"), ["input_prop", "rw_prop"])
        self.assertEqual(inst.list_properties("w"), ["output_prop", "rw_prop"])
        self.assertEqual(inst.list_properties("rw"), ["rw_prop"])
        self.assertEqual(len(inst.list_properties()), 3)

        # Check readability/writeability checks
        self.assertTrue(inst.is_readable("input_prop"))
        self.assertFalse(inst.is_writeable("input_prop"))

        # Read readable property
        self.assertEqual(inst.read_property("input_prop"), 42.0)

        # Write writeable property
        inst.write_property("output_prop", 99.0)
        self.assertEqual(inst.state["hw_out"], 99.0)

        # Attempt read on non-readable property raises PermissionError
        with self.assertRaises(PermissionError):
            inst.read_property("output_prop")

        # Attempt write on non-writeable property raises PermissionError
        with self.assertRaises(PermissionError):
            inst.write_property("input_prop", 123)

        # Non-existent property raises KeyError
        with self.assertRaises(KeyError):
            inst.read_property("non_existent")
        with self.assertRaises(KeyError):
            inst.write_property("non_existent", 1)

        # Reset functionality
        self.assertTrue(inst.reset())

    def test_keithley_properties_integration(self):
        inst = Keithley(name="TestKeithley", address="GPIB0::24::INSTR")
        smu_a = DummySMU()
        inst._channels = {"A": KeithleyChannel("A", smu_a)}
        inst.add_property("voltage", "A:volt", "Voltage", readable=True, writeable=True)
        inst.add_property("current", "A:curr", "Current", readable=True, writeable=False)

        # Write property
        inst.write_property("voltage", 3.3)
        self.assertEqual(smu_a.volt.val, 3.3)

        # Read properties
        self.assertEqual(inst.read_property("voltage"), 3.3)
        self.assertEqual(inst.read_property("current"), 0.001)

    def test_channel_indexing_and_get_channel(self):
        inst = Keithley(name="TestKeithley", address="GPIB0::24::INSTR")
        smu_a = DummySMU()
        smu_b = DummySMU()
        inst._channels = {
            "A": KeithleyChannel("A", smu_a),
            "B": KeithleyChannel("B", smu_b),
        }

        self.assertEqual(inst.name, "TestKeithley")
        self.assertEqual(inst.address, "GPIB0::24::INSTR")

        # Get channel by key or index
        self.assertEqual(inst.get_channel("A").channel_id, "A")
        self.assertEqual(inst.get_channel("b").channel_id, "B")
        self.assertEqual(inst[0].channel_id, "A")
        self.assertEqual(inst[1].channel_id, "B")

        # Out of bounds & missing key
        with self.assertRaises(IndexError):
            _ = inst[5]
        with self.assertRaises(KeyError):
            _ = inst["C"]

    def test_set_safe_parameters_instrument_level(self):
        inst = Keithley(name="TestKeithley", address="GPIB0::24::INSTR")
        smu_a = DummySMU()
        smu_b = DummySMU()
        inst._channels = {
            "A": KeithleyChannel("A", smu_a),
            "B": KeithleyChannel("B", smu_b),
        }

        # Tuple (step, delay) for all channels
        inst.set_safe_parameters((0.02, 0.5))
        self.assertEqual(smu_a.volt.step, 0.02)
        self.assertEqual(smu_a.volt.inter_delay, 0.5)
        self.assertEqual(smu_b.volt.step, 0.02)
        self.assertEqual(smu_b.volt.inter_delay, 0.5)

        # Dict per channel
        inst.set_safe_parameters({"A": (0.01, 0.1), "B": (0.05, 0.2)})
        self.assertEqual(smu_a.volt.step, 0.01)
        self.assertEqual(smu_a.volt.inter_delay, 0.1)
        self.assertEqual(smu_b.volt.step, 0.05)
        self.assertEqual(smu_b.volt.inter_delay, 0.2)


if __name__ == "__main__":
    unittest.main()

