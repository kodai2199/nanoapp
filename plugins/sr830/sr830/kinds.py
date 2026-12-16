"""The kinds the SR830 plays. An experiment that uses them declares its own copies by name."""

from nanoapp_sdk import kinds


class LockIn(kinds.Kind):
    """Reads X and Y against the internal reference, and sets its frequency (a run
    holds one role per channel, so the experiment's frequency goes through this one)."""

    label = {"en": "Lock-in", "it": "Lock-in"}
    field_labels = {
        "frequency": {"en": "Frequency", "it": "Frequenza"},
        "max_frequency": {"en": "Largest frequency", "it": "Frequenza massima"},
    }
    methods = (
        "set_reference",
        "set_input",
        "input",
        "set_filter",
        "read_xy",
        "overloads",
        "state",
        "set_frequency",
        "frequency",
    )
    limits = ("max_frequency",)
    limit_units = {"max_frequency": "Hz"}
    readings = (("frequency", "Hz", "frequency"),)
    setting = ("frequency", "Hz", "set_frequency")
    level = "frequency"
    bound = "max_frequency"
    at_end = ("keep",)


class FrequencySource(kinds.Kind):
    """The reference oscillator's frequency."""

    label = {"en": "Frequency source", "it": "Sorgente di frequenza"}
    field_labels = {
        "frequency": {"en": "Frequency", "it": "Frequenza"},
        "max_frequency": {"en": "Largest frequency", "it": "Frequenza massima"},
    }
    methods = ("set_frequency", "frequency")
    limits = ("max_frequency",)
    limit_units = {"max_frequency": "Hz"}
    readings = (("frequency", "Hz", "frequency"),)
    setting = ("frequency", "Hz", "set_frequency")
    level = "frequency"
    bound = "max_frequency"
    at_end = ("keep",)


class SineOutput(kinds.Kind):
    """The sine output's amplitude (rms). It has no zero: 4 mV is the smallest."""

    label = {"en": "Sine output", "it": "Uscita sinusoidale"}
    field_labels = {
        "amplitude": {"en": "Amplitude", "it": "Ampiezza"},
        "max_step": {"en": "Largest jump", "it": "Salto massimo"},
        "step_delay": {"en": "Wait between steps", "it": "Attesa tra i passi"},
    }
    methods = ("set_amplitude", "amplitude")
    limits = ("max_step", "step_delay")
    limit_units = {"max_step": "V", "step_delay": "s"}
    default_limits = {"max_step": 0.002, "step_delay": 0.1}
    readings = (("amplitude", "V", "amplitude"),)
    setting = ("amplitude", "V", "set_amplitude")
    level = "amplitude"
    zero = 0.004
    at_end = ("keep",)


class DCSource(kinds.Kind):
    """A DC output: sets a level and reads it back."""

    label = {"en": "DC source", "it": "Sorgente DC"}
    field_labels = {
        "level": {"en": "Level", "it": "Livello"},
        "max_level": {"en": "Largest level", "it": "Livello massimo"},
        "max_step": {"en": "Largest jump", "it": "Salto massimo"},
        "step_delay": {"en": "Wait between steps", "it": "Attesa tra i passi"},
    }
    methods = ("set_level", "level")
    limits = ("max_level", "max_step", "step_delay")
    limit_units = {"max_level": "V", "max_step": "V", "step_delay": "s"}
    default_limits = {"max_step": 0.001, "step_delay": 0.1}
    readings = (("level", "V", "level"),)
    setting = ("level", "V", "set_level")
    level = "level"
    bound = "max_level"
    at_end = ("zero", "keep")


class Voltmeter(kinds.Kind):
    """A DC input: reads a voltage."""

    label = {"en": "Voltmeter", "it": "Voltmetro"}
    field_labels = {"voltage": {"en": "Voltage", "it": "Tensione"}}
    methods = ("read_voltage",)
    readings = (("voltage", "V", "read_voltage"),)
    at_end = ("keep",)
