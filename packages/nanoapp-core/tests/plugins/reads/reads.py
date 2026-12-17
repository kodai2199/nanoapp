"""Test-only plugin: `read` is a run of a series step over the temperature."""

from nanoapp_sdk import experiment, kinds


@experiment(name="Read temperature", columns={"temperature": "K"})
def read(run, controller: kinds.TemperatureController):
    run.emit(temperature=controller.read_temperature())
