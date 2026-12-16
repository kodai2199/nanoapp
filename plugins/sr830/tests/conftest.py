"""Fixtures: a driver connected to a scripted instrument, and the link seam replaced."""

import pytest
from scripted import ScriptedSR830

from sr830 import link
from sr830.driver import SR830


@pytest.fixture
def connect(monkeypatch):
    """``connect()`` -> (a connected driver, its scripted instrument)."""

    def connect(fake=None):
        fake = fake or ScriptedSR830()
        monkeypatch.setattr(link, "open_link", lambda address: fake)
        lockin = SR830()
        lockin.connect("GPIB0::8::INSTR")
        return lockin, fake

    return connect
