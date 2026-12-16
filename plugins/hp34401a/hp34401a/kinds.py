"""The kind the 34401A plays. An experiment that reads a multimeter keeps its own copy,
with the same name, methods, limits and ``at_end``."""

from nanoapp_sdk import kinds


class Multimeter(kinds.Kind):
    """Reads a DC or AC voltage, set up once per run.

    ``configure_voltage(mode, nplc, bandwidth)``: ``mode`` is ``"dc"`` or ``"ac"``;
    ``nplc`` (0.02, 0.2, 1, 10 or 100) matters in DC, ``bandwidth`` (3, 20 or 200 Hz)
    in AC; the other one is not looked at. ``read_voltage()`` takes one reading.
    """

    label = {"en": "Multimeter", "it": "Multimetro"}
    field_labels = {"voltage": {"en": "Voltage", "it": "Tensione"}}
    methods = ("configure_voltage", "read_voltage")
    readings = (("voltage", "V", "read_voltage"),)
    at_end = ("keep",)
