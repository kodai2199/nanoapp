"""The columns and plots the form gives the run (R8, R9): built in G2."""

from nanoapp_sdk import Layout


def layout(form):
    """Called by ``LockinMeasurement.layout``; ``form`` is its ``self``."""
    return Layout({"frequency": "Hz"})  # G2: the columns and plots of the sequence
