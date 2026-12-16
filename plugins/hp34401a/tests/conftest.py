"""Fixtures: the driver connected to a scripted instrument, the link seam replaced."""

import pytest
from scripted import Scripted34401A

from hp34401a import link
from hp34401a.driver import HP34401A


@pytest.fixture
def connect(monkeypatch):
    """``connect(**options)`` -> (connected driver, scripted instrument)."""

    def connect(**options):
        fake = Scripted34401A(**options)
        monkeypatch.setattr(link, "open_link", lambda address: fake)
        meter = HP34401A()
        meter.connect("GPIB0::22::INSTR")
        return meter, fake

    return connect
