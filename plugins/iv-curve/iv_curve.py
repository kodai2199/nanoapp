# --8<-- [start:imports]
from nanoapp_sdk import Column, Param, experiment, kinds
# --8<-- [end:imports]


# --8<-- [start:experiment]
@experiment(
    name={"en": "IV curve", "it": "Curva IV"},
    columns={
        "v": Column("V", label={"en": "Voltage", "it": "Tensione"}),
        "i": Column("A", label={"en": "Current", "it": "Corrente"}),
    },
    plots=[("v", "i")],
)
def iv_curve(
    run,
    smu: kinds.SourceMeter,
    start: float = Param(
        -1.0,
        unit="V",
        min=-100,
        max=100,
        label={"en": "Start voltage", "it": "Tensione iniziale"},
        help={
            "en": "Voltage of the first point.",
            "it": "Tensione del primo punto.",
        },
    ),
    stop: float = Param(
        0.9,
        unit="V",
        min=-100,
        max=100,
        label={"en": "Stop voltage", "it": "Tensione finale"},
        help={
            "en": "Voltage of the last point.",
            "it": "Tensione dell'ultimo punto.",
        },
    ),
    points: int = Param(
        39,
        min=2,
        max=10000,
        label={"en": "Points", "it": "Punti"},
        help={
            "en": "How many voltages to measure, the first and the last included.",
            "it": "Quante tensioni misurare, la prima e l'ultima comprese.",
        },
    ),
    limit: float = Param(
        1e-2,
        unit="A",
        min=1e-9,
        label={"en": "Current limit", "it": "Limite di corrente"},
        help={
            "en": "The sweep stops at the first reading above it; the source meter itself does not limit the current.",
            "it": "La misura si ferma alla prima lettura sopra questo valore; lo strumento non limita la corrente.",
        },
    ),
    settle: float = Param(
        0.02,
        unit="s",
        min=0,
        label={"en": "Settling time", "it": "Tempo di assestamento"},
        help={
            "en": "Wait after each voltage change before reading the current.",
            "it": "Attesa dopo ogni cambio di tensione, prima di leggere la corrente.",
        },
    ),
):
    for n in range(points):
        volts = start + (stop - start) * n / (points - 1)
        smu.set_voltage(volts)
        run.sleep(settle)
        amps = smu.measure_current()
        run.emit(v=volts, i=amps)
        run.progress(n + 1, points)
        if abs(amps) > limit:
            run.log(
                f"Current limit {limit:g} A exceeded at {volts:g} V: sweep stopped."
            )
            break
    # The output goes back to 0 V by itself when the experiment ends, however it ends.


# --8<-- [end:experiment]
