"""The pulses run's four plots (R7, P9): the pulse and ids on two y axes, and ig, against the
point number and against the time each level was set (Q16). Both pulse plots show the last 300
points by switch, one colour per value of the other channel (``by="repeat"``)."""

from nanoapp_sdk import Plot, Ref

LAST = 300


def _t(en, it):
    return {"en": en, "it": it}


PLOTS = [
    Plot(
        "point",
        "vg",
        y2="ids",
        by="repeat",
        last=LAST,
        title=_t("V_g and i_ds", "V_g e i_ds"),
        style="both",
        lines=[Ref(y=0)],
    ),
    Plot("point", "ig", by="repeat", last=LAST, title="i_g"),
    Plot(
        "t_set",
        "vg",
        y2="ids",
        by="repeat",
        last=LAST,
        title=_t("V_g and i_ds, time", "V_g e i_ds, tempo"),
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
