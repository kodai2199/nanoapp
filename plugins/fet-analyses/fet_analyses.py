"""FET analyses: threshold voltage, transconductance and mobility, output resistance, gate leakage.

Thin wrappers: the numbers come from ``fet_methods``, which works on arrays.
"""

import numpy as np
from nanoapp_sdk import Column, Param, Plot, Inputs, analysis, device

import fet_methods as fm

NAN = float("nan")


def against(y, x):
    """A plot's title as the card words it by default, ``y`` against ``x``, in both languages."""
    return {"en": f"{y} against {x}", "it": f"{y} in funzione di {x}"}


WINDOW = Param(
    5,
    min=3,
    max=51,
    label="Fit window (points)",
    help="How many points each straight-line fit of the slope uses.",
)


def _vds(r):
    """The run's drain voltage as a float, or None."""
    value = r.value("vds")
    return float(value) if value is not None else None


def _missing_geometry(length, width, cox):
    """The geometry names not given, in words."""
    names = (
        ("channel length", length),
        ("channel width", width),
        ("oxide capacitance", cox),
    )
    return [name for name, value in names if value is None]


def _log_geometry(run, length, width, cox):
    missing = _missing_geometry(length, width, cox)
    if missing:
        run.log(f"Mobility left out: no {', '.join(missing)} given.")


# --8<-- [start:declaration]
@analysis(
    name="Threshold voltage",
    columns={
        "run": "",
        "vds": Column("V", label="V_ds"),
        "direction": "",
        "cycle": "",
        "regime": "",
        "vth": Column("V", label="Vth"),
        "vext": Column("V", label="Vext"),
        "ss": Column("mV/dec", label="SS"),
        "on_off": Column("", label="Ion/Ioff"),
        "i_on": Column("A", label="Ion"),
        "i_off": Column("A", label="Ioff"),
        "gm_max": Column("S", label="gm max"),
        "mu_lin": Column("cm2/Vs", label="μlin"),
        "mu_sat": Column("cm2/Vs", label="μsat"),
        "dvth": Column("V", label="ΔVth"),
    },
    plots=[
        Plot("vds", "vth", by="direction", title=against("Vth", "V_ds")),
        Plot("vds", "ss", title=against("SS", "V_ds")),
    ],
)
def threshold_voltage(
    run,
    runs=Inputs(vg="V", ids="A", vds=("V", None), min=1),
    window: int = WINDOW,
    regime: str = Param(
        "auto",
        choices=["auto", "linear", "saturation"],
        choice_labels={"auto": "Auto", "linear": "Linear", "saturation": "Saturation"},
        help="Auto picks linear when Vds is small against the gate overdrive.",
    ),
    channel_length: float | None = device.channel_length(),
    channel_width: float | None = device.channel_width(),
    oxide_capacitance: float | None = device.oxide_capacitance(),
):
    # --8<-- [end:declaration]
    for r in runs:
        vds = _vds(r)
        sign = fm.polarity(r["vg"], r["ids"])
        rows, forward = [], {}
        for seg in r.segments("vg"):
            vg, ids = np.asarray(seg["vg"]), np.asarray(seg["ids"])
            linear = fm.threshold_linear(vg, ids, vds, window, sign)
            saturation = fm.threshold_saturation(vg, ids, window, sign)
            picked = regime if regime != "auto" else fm.choose_regime(linear, vds)
            found = linear if picked == "linear" else saturation
            vth = found.vth if found is not None else NAN
            ratio, i_on, i_off = fm.on_off(ids)
            ss = fm.subthreshold_swing(vg, ids, vth, window, sign)
            mu_lin = mu_sat = NAN
            if picked == "linear" and linear is not None:
                mu_lin = fm.mobility_lin(
                    linear.slope, vds, channel_length, channel_width, oxide_capacitance
                )
            if picked == "saturation" and saturation is not None:
                mu_sat = fm.mobility_sat(
                    saturation.slope, channel_length, channel_width, oxide_capacitance
                )
            row = {
                "run": r.name,
                "vds": vds if vds is not None else NAN,
                "direction": seg.direction,
                "cycle": seg.cycle,
                "regime": picked,
                "vth": float(vth),
                "vext": float(linear.vext) if picked == "linear" and linear else NAN,
                "ss": float(ss),
                "on_off": float(ratio),
                "i_on": i_on,
                "i_off": i_off,
                "gm_max": float(linear.slope) if linear is not None else NAN,
                "mu_lin": float(mu_lin),
                "mu_sat": float(mu_sat),
                "dvth": NAN,
            }
            if seg.direction == "forward":
                forward.setdefault(seg.cycle, row["vth"])
            rows.append(row)
        for row in rows:
            if row["direction"] == "backward" and row["cycle"] in forward:
                row["dvth"] = row["vth"] - forward[row["cycle"]]
            run.emit(**row)
    _log_geometry(run, channel_length, channel_width, oxide_capacitance)
    if any(_vds(r) is None for r in runs):
        run.log(
            "Some runs give no drain voltage: their threshold is read in saturation "
            "and their mobility is left out."
        )


@analysis(
    name="Transconductance and mobility",
    columns={
        "run": "",
        "vds": Column("V", label="V_ds"),
        "direction": "",
        "cycle": "",
        "vg": Column("V", label="V_g"),
        "gm": Column("S", label="gm"),
        "mu": Column("cm2/Vs", label="μ"),
    },
    plots=[
        Plot("vg", "gm", by="run", directions=True, title=against("gm", "V_g")),
        Plot("vg", "mu", by="run", directions=True, title=against("μ", "V_g")),
    ],
)
def transconductance(
    run,
    runs=Inputs(vg="V", ids="A", vds=("V", None), min=1),
    window: int = WINDOW,
    channel_length: float | None = device.channel_length(),
    channel_width: float | None = device.channel_width(),
    oxide_capacitance: float | None = device.oxide_capacitance(),
):
    # --8<-- [start:segments]
    for r in runs:
        vds = _vds(r)
        sign = fm.polarity(r["vg"], r["ids"])
        for seg in r.segments("vg"):
            vg, ids = np.asarray(seg["vg"]), np.asarray(seg["ids"])
            slopes = fm.gm(vg, ids, window, sign)
            for v, g in zip(vg, slopes):
                run.emit(
                    run=r.name,
                    vds=vds if vds is not None else NAN,
                    direction=seg.direction,
                    cycle=seg.cycle,
                    vg=float(v),
                    gm=float(g),
                    mu=float(
                        fm.mobility_lin(
                            g, vds, channel_length, channel_width, oxide_capacitance
                        )
                    ),
                )
    # --8<-- [end:segments]
    _log_geometry(run, channel_length, channel_width, oxide_capacitance)


@analysis(
    name="Output resistance",
    columns={"run": "", "vg": Column("V", label="V_g"), "ron": "ohm"},
    plots=[Plot("vg", "ron", log_y=True, title=against("|ron|", "V_g"))],
)
def output_resistance(
    run,
    runs=Inputs(vds="V", ids="A", vg="V", min=1),
    range: float = Param(
        0.1,
        min=0.01,
        max=0.5,
        label="Fraction of the VDS range",
        help="The first part of the drain sweep the slope is read over.",
    ),
):
    for r in runs:
        vds, ids, vg = (np.asarray(r[name]) for name in ("vds", "ids", "vg"))
        steady = np.round(vg, 9)
        for value in dict.fromkeys(steady[np.isfinite(steady)].tolist()):
            here = steady == value  # the gate voltages, in order seen; a gap is none
            run.emit(
                run=r.name,
                vg=float(value),
                ron=float(fm.r_on(vds[here], ids[here], range)),
            )


# --8<-- [start:leakage]
@analysis(
    name="Gate leakage",
    columns={"run": "", "vds": Column("V", label="V_ds"), "ig_max": "A", "ratio": ""},
    plots=[Plot("vds", "ig_max", title=against("ig_max", "V_ds"))],
)
def gate_leakage(run, runs=Inputs(vg="V", ids="A", ig="A", min=1)):
    for r in runs:
        ids, ig = np.abs(r["ids"]), np.abs(r["ig"])
        if not len(ids):
            continue
        vds = _vds(r)
        ig_max = float(np.nanmax(ig)) if np.isfinite(ig).any() else NAN
        both = np.isfinite(ids) & np.isfinite(ig)  # a point missing either is left out
        at = int(np.argmax(np.where(both, ids, -np.inf))) if both.any() else None
        run.emit(
            run=r.name,
            vds=vds if vds is not None else NAN,
            ig_max=ig_max,
            ratio=float(ids[at] / ig[at]) if at is not None and ig[at] > 0 else NAN,
        )
    # --8<-- [end:leakage]
