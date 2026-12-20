"""The pulses run's four plots (R7, P9): the pulse and ids on two y axes, and ig, against the
point number and against the time each level was set (Q16). Both pulse plots show the last 300
points by switch, one colour per value of the other channel (``by="repeat"``)."""

from nanoapp_sdk import Column, Layout, Plot, Ref

LAST = 300


def _t(en, it):
    return {"en": en, "it": it}


COLUMNS = {
    "point": Column("", label=_t("Point", "Punto")),
    "repeat": Column("", label=_t("Repeat", "Ripetizione")),
    "row": Column("", label=_t("Row", "Riga")),
    "vg": Column("V", label="V_g"),
    "vds": Column("V", label="V_ds"),
    "vg_read": Column("V", label=_t("V_g read", "V_g letta")),
    "vds_read": Column("V", label=_t("V_ds read", "V_ds letta")),
    "ids": Column("A", label="i_ds"),
    "ig": Column("A", label="i_g"),
    "t_set": Column("s", label=_t("Level set at", "Livello impostato a")),
}


# --8<-- [start:plots]
def plots(pulsed):
    """The four plots: the pulsed channel's voltage (``vg`` for the gate, ``vds`` for the drain) and
    ids on two y axes, and ig, each against the point number and the time the level was set."""
    gate = pulsed == "gate"
    x, name = ("vg", "V_g") if gate else ("vds", "V_ds")
    return [
        Plot(
            "point",
            x,
            y2="ids",
            by="repeat",
            last=LAST,
            title=_t(f"{name} and i_ds", f"{name} e i_ds"),
            style="both",
            lines=[Ref(y=0)],
        ),
        Plot("point", "ig", by="repeat", last=LAST, title="i_g"),
        Plot(
            "t_set",
            x,
            y2="ids",
            by="repeat",
            last=LAST,
            title=_t(f"{name} and i_ds, time", f"{name} e i_ds, tempo"),
            style="both",
        ),
        Plot(
            "t_set",
            "ig",
            by="repeat",
            last=LAST,
            title=_t("i_g, time", "i_g, tempo"),
        ),
    ]


# --8<-- [end:plots]


# --8<-- [start:layout]
def layout(form):
    """Called as the experiment's ``layout(form)``: fixed columns, plots by the pulsed channel."""
    return Layout(COLUMNS, plots(form.pulsed))


# --8<-- [end:layout]
