"""Test-only stand-in for the first-party Set temperature plugin: the same name and
declaration, but it does not wait. A target above 350 K "never settles" and fails with the
sentence the real one gives. `read` is a run of a step: it reads the temperature."""

from nanoapp_sdk import Param, experiment, kinds


@experiment(name="Set temperature", columns={"temperature": "K"}, in_name=("target",))
def set_temperature(
    run,
    controller: kinds.TemperatureController,
    target: float = Param(300, unit="K"),
    tolerance: float = Param(0.1, unit="K", min=0),
    dwell: float = Param(60, unit="s", min=0),
    timeout: float = Param(1800, unit="s", min=1),
):
    controller.set_temperature(target)
    run.emit(temperature=controller.read_temperature())
    if target > 350:
        raise RuntimeError(f"79.2 K, not within {tolerance:g} K of {target:g} K")


@experiment(name="Read temperature", columns={"temperature": "K"})
def read(run, controller: kinds.TemperatureController):
    run.emit(temperature=controller.read_temperature())
