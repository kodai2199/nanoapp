"""Fixtures: a driver connected to a scripted instrument, and the link seam replaced."""

import pytest
from scripted import ScriptedKeithley

from keithley import link
from keithley.scpi import KeithleySCPI
from keithley.tsp import Keithley2612


@pytest.fixture
def connect(monkeypatch):
    """``connect("2420")`` -> (a connected driver, its scripted instrument)."""

    def connect(model, **options):
        fake = ScriptedKeithley(model, **options)
        monkeypatch.setattr(link, "open_link", lambda address: fake)
        meter = Keithley2612() if model.startswith("2612") else KeithleySCPI()
        meter.connect("GPIB0::24::INSTR")
        return meter, fake

    return connect
