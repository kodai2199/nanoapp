"""Set temperature: set a controller, record until the temperature stays put."""

from time import monotonic

from nanoapp_sdk import Column, Param, Plot, experiment, kinds

INTERVAL = 1.0  # seconds between two readings


class NotSettled(Exception):
    """The temperature did not settle in time: the sentence, in English (the message) and
    Italian (``it``)."""

    def __init__(self, en, it):
        super().__init__(en)
        self.it = it


def settle_timeout(temperature, target, tolerance, timeout):
    """The error for a temperature that never stayed within ``tolerance`` of ``target``."""
    after = f"{timeout / 60:g} min" if timeout >= 60 else f"{timeout:g} s"
    en = (
        f"{temperature:.1f} K, not within {tolerance:g} K of {target:g} K after {after}"
    )
    it = f"{temperature:.1f} K, non entro {tolerance:g} K da {target:g} K dopo {after}"
    return NotSettled(en, it.replace(".", ","))


@experiment(
    name={"en": "Set temperature", "it": "Imposta la temperatura"},
    columns={"t": Column("s", label="Time"), "temperature": "K"},
    plots=[Plot("t", "temperature")],
    in_name=("target",),
)
def set_temperature(
    run,
    controller: kinds.TemperatureController,
    target: float = Param(300, unit="K"),
    tolerance: float = Param(0.1, unit="K", min=0),
    dwell: float = Param(60, unit="s", min=0),
    timeout: float = Param(1800, unit="s", min=1),
):
    controller.set_temperature(target)
    began = monotonic()
    within_since = None
    while True:
        now = monotonic() - began
        temperature = controller.read_temperature()
        run.emit(t=now, temperature=temperature)
        if abs(temperature - target) > tolerance:
            within_since = None
        elif within_since is None:
            within_since = now
        if within_since is not None and now - within_since >= dwell:
            return
        if now >= timeout:
            raise settle_timeout(temperature, target, tolerance, timeout)
        run.sleep(INTERVAL)
