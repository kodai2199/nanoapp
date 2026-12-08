# ruff: noqa: E731, E741  (mockup scripts, not product code)
"""Synthetic n-type FET data, the analyses the page talks about, and the PNG figures.

Run: cd /var/tmp/nanoapp-m64/wt-m8 && uv run python specs/m8_analyses_frame/make_figures.py
Writes the PNGs and numbers.json next to this file. Deterministic (fixed seed).
"""

import json
import warnings
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.ticker import FuncFormatter  # noqa: E402

warnings.filterwarnings("ignore")
OUT = Path(__file__).resolve().parent

# ---- device and model -------------------------------------------------------------------------
MU, L_UM, W_UM, COX_NF = 0.8, 10.0, 1000.0, 11.5  # cm2/Vs, um, um, nF/cm2
L_CM, W_CM, COX = L_UM * 1e-4, W_UM * 1e-4, COX_NF * 1e-9
K = MU * COX * W_CM / L_CM  # A/V2
S = 0.450 / np.log(10)  # n*kT/q for SS = 450 mV/dec
LAM, OFF = 0.003, 1e-11
VDS_RUNS = [1.0, 5.0, 10.0, 20.0]
STEP, H = 0.2, 8  # V step, half window of the slope fit
rng = np.random.default_rng(8)


def vth_of(vds, back, cycle):
    return 2.5 + 1.5 * back + 0.25 * cycle - 0.01 * (vds - 1.0)


def drain(vg, vds, vth):
    veff = 2 * S * np.logaddexp(0.0, (vg - vth) / (2 * S))
    lin = K * (veff * vds - vds**2 / 2)
    sat = K / 2 * veff**2 * (1 + LAM * (vds - veff))
    return np.where(vds < veff, lin, sat)


def make_run(vds, cycles=2):
    legs = []
    up = np.arange(-20, 20 + STEP / 2, STEP)
    for c in range(cycles):
        for back in (0, 1):
            vg = up[::-1] if back else up
            ideal = drain(vg, vds, vth_of(vds, back, c))
            i = ideal * (
                1 + 0.001 * rng.standard_normal(vg.size)
            ) + OFF * rng.lognormal(0, 0.3, vg.size)
            ig = (1.5e-11 + 3.5e-12 * np.abs(vg)) * rng.lognormal(0, 0.25, vg.size)
            legs.append(dict(vg=vg, id=i, ig=ig, cycle=c, back=back))
    return dict(vds=vds, legs=legs)


RUNS = [make_run(v) for v in VDS_RUNS]


# ---- analyses ---------------------------------------------------------------------------------
def slope(x, y):
    k = np.arange(-H, H + 1)
    return x[H:-H], np.correlate(y, k, "valid") / (np.sum(k**2) * (x[1] - x[0]))


def analyse_leg(leg, vds):
    vg, i = leg["vg"], leg["id"]
    xg, gm = slope(vg, i)
    iv = i[H:-H]
    j = int(np.argmax(gm))
    vext = xg[j] - iv[j] / gm[j]
    xs, ds = slope(vg, np.sqrt(i))
    js = int(np.argmax(ds))
    vext_s = xs[js] - np.sqrt(iv[js]) / ds[js]
    linear = vds <= 0.5 * (20 - vext_s)
    vth = vext - vds / 2 if linear else vext_s
    ioff = float(np.median(i[vg < -10]))
    m = (i - ioff >= 4e-11) & (i - ioff <= 1e-9)
    p = np.polyfit(vg[m], np.log10(i[m] - ioff), 1)
    return dict(
        vth=vth,
        vext=vext,
        linear=linear,
        gm=gm,
        xg=xg,
        jmax=j,
        gm_max=gm[j],
        ds_max=ds[js],
        ioff=ioff,
        ion=float(i.max()),
        ss=1000 / abs(p[0]),
        fit_mask=m,
        fit=p,
    )


def analyse_run(run):
    res = [analyse_leg(l, run["vds"]) for l in run["legs"]]
    for l, r in zip(run["legs"], res):
        r["leg"] = l
    run["res"] = res
    return res


for r in RUNS:
    analyse_run(r)


def mean(rs, key, back=None):
    return float(
        np.mean([x[key] for x in rs if back is None or x["leg"]["back"] == back])
    )


rows = []
for run in RUNS:
    rs, vds = run["res"], run["vds"]
    vf, vb = mean(rs, "vth", 0), mean(rs, "vth", 1)
    ig = np.concatenate([l["ig"] for l in run["legs"]])
    rows.append(
        dict(
            vds=vds,
            vth_fwd=round(vf, 2),
            vth_bwd=round(vb, 2),
            dvth=round(vb - vf, 2),
            on_off=float(np.mean([x["ion"] / x["ioff"] for x in rs])),
            ss=round(mean(rs, "ss")),
            gm_max_uS=round(mean(rs, "gm_max") * 1e6, 2),
            mu_lin_max=round(mean(rs, "gm_max") * L_CM / (W_CM * COX * vds), 2),
            mu_sat=round(2 * L_CM / (W_CM * COX) * mean(rs, "ds_max") ** 2, 2),
            linear_regime=bool(rs[0]["linear"]),
            ig_max_pA=round(float(ig.max()) * 1e12),
            id_over_ig=float(np.mean([x["ion"] for x in rs]) / ig.max()),
        )
    )

hy = RUNS[2]
hyst = dict(
    vds=hy["vds"],
    vth_fwd=[round(r["vth"], 2) for r in hy["res"] if not r["leg"]["back"]],
    vth_bwd=[round(r["vth"], 2) for r in hy["res"] if r["leg"]["back"]],
)
d0 = RUNS[0]["res"][0]
detail = dict(
    vds=1.0,
    leg="cycle 1, forward",
    vext=round(float(d0["vext"]), 2),
    vth=round(float(d0["vth"]), 2),
    ss=round(float(d0["ss"])),
    gm_max_uS=round(float(d0["gm_max"]) * 1e6, 2),
)
numbers = dict(
    geometry=dict(
        mu_model=MU,
        L_um=L_UM,
        W_um=W_UM,
        Cox_nF_cm2=COX_NF,
        t_ox_nm=300,
        note="C_ox = 11.5 nF/cm2 is eps0*3.9/300 nm, so the sheet shows 300 nm SiO2",
    ),
    runs=rows,
    hysteresis=hyst,
    detail=detail,
)
(OUT / "numbers.json").write_text(json.dumps(numbers, indent=2))

# ---- plotting ---------------------------------------------------------------------------------
PAL = ["#2563eb", "#12805c", "#d92d20", "#7c3aed", "#b54708"]
GRID, AXC, MU_C, TX = "#e4e7ec", "#d0d5dd", "#5b6577", "#475467"
plt.rcParams.update(
    {
        "font.family": ["Inter", "DejaVu Sans"],
        "font.size": 10,
        "mathtext.default": "regular",
        "axes.edgecolor": AXC,
        "axes.linewidth": 0.8,
        "axes.labelcolor": TX,
        "axes.labelsize": 10.5,
        "xtick.color": MU_C,
        "ytick.color": MU_C,
        "xtick.labelsize": 9.5,
        "ytick.labelsize": 9.5,
        "xtick.major.size": 3,
        "ytick.major.size": 3,
        "xtick.major.width": 0.8,
        "ytick.major.width": 0.8,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.grid": True,
        "grid.color": GRID,
        "grid.linewidth": 0.7,
        "axes.axisbelow": True,
        "legend.frameon": False,
        "legend.fontsize": 9.5,
        "lines.linewidth": 1.6,
        "figure.dpi": 100,
        "savefig.dpi": 100,
    }
)
PREFIX = [(1e-12, "p"), (1e-9, "n"), (1e-6, "µ"), (1e-3, "m"), (1.0, "")]


def prefix(ref):
    """Largest engineering prefix whose scale is not above ref (linear: the max, log: the geometric mean)."""
    best = PREFIX[0]
    for sc, p in PREFIX:
        if sc <= ref * 2:
            best = (sc, p)
    return best


def new(ncols=1, w=11.2, h=4.2):
    fig, axs = plt.subplots(1, ncols, figsize=(w, h))
    fig.subplots_adjust(
        left=0.07 if ncols == 1 else 0.06,
        right=0.985 if ncols == 1 else 0.94,
        bottom=0.15,
        top=0.95,
        wspace=0.28,
    )
    return fig, axs


def save(fig, name):
    fig.savefig(OUT / name, facecolor="white")
    plt.close(fig)


def logfmt(ax):
    ax.yaxis.set_major_formatter(
        FuncFormatter(
            lambda v, _: (
                f"{v:g}" if 1e-3 <= v < 1e4 else f"$10^{{{int(round(np.log10(v)))}}}$"
            )
        )
    )


VGL = r"$V_{G}$ (V)"
bw = lambda c: dict(color=c)


def overlay(name, log):
    fig, ax = new()
    ymax = max(abs(l["id"]).max() for r in RUNS for l in r["legs"][:2])
    lo = 3e-12
    sc, p = prefix(np.sqrt(lo * ymax) if log else ymax)
    for r, c in zip(RUNS, PAL):
        for l in r["legs"][:2]:
            ax.plot(
                l["vg"],
                np.abs(l["id"]) / sc,
                c=c,
                ls="--" if l["back"] else "-",
                lw=1.4 if l["back"] else 1.7,
            )
    ax.set_xlim(-20, 20)
    if log:
        ax.set_yscale("log")
        ax.set_ylim(lo * 0.8 / sc, ymax * 3 / sc)
        logfmt(ax)
    else:
        ax.set_ylim(0, ymax * 1.05 / sc)
    ax.set_xlabel(VGL)
    ax.set_ylabel(rf"$|I_{{D}}|$ ({p}A)" if log else rf"$I_{{D}}$ ({p}A)")
    hs = [
        Line2D([], [], c=c, label=rf"$V_{{DS}}$ = {r['vds']:g} V")
        for r, c in zip(RUNS, PAL)
    ]
    hs += [
        Line2D([], [], c=MU_C, label="forward"),
        Line2D([], [], c=MU_C, ls="--", label="backward"),
    ]
    ax.legend(handles=hs, loc="upper left" if not log else "lower right", ncol=1)
    save(fig, name)


def hysteresis(name):
    fig, ax = new()
    r = hy
    ymax = max(l["id"].max() for l in r["legs"])
    lo = 3e-12
    sc, p = prefix(np.sqrt(lo * ymax))
    for l in r["legs"]:
        c = PAL[l["cycle"]]
        ax.plot(l["vg"], l["id"] / sc, c=c, ls="--" if l["back"] else "-", lw=1.5)
    for l in r["legs"][:2]:  # arrows on cycle 1
        back = l["back"]
        k = int(np.argmin(np.abs(l["id"] - 3e-8)))
        k = k + 6 if not back else k - 6
        k2 = k + (4 if not back else -4)
        ax.annotate(
            "",
            xy=(l["vg"][k2], l["id"][k2] / sc),
            xytext=(l["vg"][k], l["id"][k] / sc),
            arrowprops=dict(
                arrowstyle="-|>",
                color=PAL[0],
                lw=1.4,
                shrinkA=0,
                shrinkB=0,
                mutation_scale=14,
            ),
        )
    ax.set_yscale("log")
    ax.set_xlim(-20, 20)
    ax.set_ylim(lo * 0.8 / sc, ymax * 3 / sc)
    logfmt(ax)
    ax.set_xlabel(VGL)
    ax.set_ylabel(rf"$|I_{{D}}|$ ({p}A)")
    hs = [
        Line2D([], [], c=PAL[0], label="cycle 1"),
        Line2D([], [], c=PAL[1], label="cycle 2"),
        Line2D([], [], c=MU_C, label="forward"),
        Line2D([], [], c=MU_C, ls="--", label="backward"),
    ]
    ax.legend(handles=hs, loc="lower right")
    ax.text(
        0.02,
        0.96,
        rf"$V_{{DS}}$ = {r['vds']:g} V",
        transform=ax.transAxes,
        va="top",
        color=TX,
    )
    save(fig, name)


def gate_leak(name):
    fig, ax = new()
    sc, p = 1e-12, "p"
    for r, c in zip(RUNS, PAL):
        for l in r["legs"][:2]:
            ax.plot(
                l["vg"],
                l["ig"] / sc,
                c=c,
                ls="--" if l["back"] else "-",
                lw=1.0,
                alpha=0.9,
            )
    ax.set_yscale("log")
    ax.set_xlim(-20, 20)
    ax.set_ylim(5, 200)
    logfmt(ax)
    ax.set_xlabel(VGL)
    ax.set_ylabel(rf"$|I_{{G}}|$ ({p}A)")
    hs = [
        Line2D([], [], c=c, label=rf"$V_{{DS}}$ = {r['vds']:g} V")
        for r, c in zip(RUNS, PAL)
    ]
    ax.legend(handles=hs, loc="upper center", ncol=4)
    save(fig, name)


def output_family(name):
    fig, ax = new()
    vds = np.linspace(0, 20, 201)
    curves = []
    for vg in (0, 5, 10, 15, 20):
        i = drain(vg, vds, 2.5) * (
            1 + 0.001 * rng.standard_normal(vds.size)
        ) + OFF * np.tanh(vds) * rng.lognormal(0, 0.3, vds.size)
        curves.append((vg, i))
    sc, p = prefix(max(i.max() for _, i in curves))
    for (vg, i), c in zip(curves, PAL):
        ax.plot(vds, i / sc, c=c, label=rf"$V_{{G}}$ = {vg} V")
    ax.set_xlim(0, 20)
    ax.set_ylim(0, None)
    ax.set_xlabel(r"$V_{DS}$ (V)")
    ax.set_ylabel(rf"$I_{{D}}$ ({p}A)")
    ax.legend(loc="upper left")
    save(fig, name)


def threshold(name):
    fig, (a1, a2) = new(2)
    r = RUNS[0]
    l, res = r["legs"][0], r["res"][0]
    vg, i = l["vg"], l["id"]
    # left: log with the subthreshold fit segment
    sc, p = prefix(np.sqrt(3e-12 * i.max()))
    a1.plot(vg, i / sc, c=PAL[0])
    m = res["fit_mask"]
    a1.plot(vg[m], i[m] / sc, "o", c=PAL[4], ms=4.5, label="fit window")
    xs = np.linspace(vg[m].min() - 0.6, vg[m].max() + 0.6, 20)
    a1.plot(xs, (10 ** np.polyval(res["fit"], xs) + res["ioff"]) / sc, c=PAL[4], lw=1.8)
    a1.set_yscale("log")
    a1.set_xlim(-20, 20)
    a1.set_ylim(3e-12 * 0.8 / sc, i.max() * 3 / sc)
    logfmt(a1)
    a1.set_xlabel(VGL)
    a1.set_ylabel(rf"$|I_{{D}}|$ ({p}A)")
    a1.text(
        0.03,
        0.95,
        f"SS = {res['ss']:.0f} mV/dec",
        transform=a1.transAxes,
        va="top",
        color=PAL[4],
        fontweight="bold",
    )
    a1.text(
        0.03,
        0.86,
        rf"$V_{{DS}}$ = {r['vds']:g} V, forward",
        transform=a1.transAxes,
        va="top",
        color=TX,
    )
    # right: linear with the tangent at max g_m and g_m on a right axis
    sl, pl = prefix(i.max())
    a2.plot(vg, i / sl, c=PAL[0], label=r"$I_{D}$")
    j = res["jmax"]
    xj, yj, g = res["xg"][j], i[j + H], res["gm"][j]
    xt = np.array([res["vext"], 20.0])
    a2.plot(xt, (yj + g * (xt - xj)) / sl, c=PAL[2], ls="--", lw=1.5)
    a2.plot([res["vext"]], [0], "o", c=PAL[2], ms=6, zorder=5)
    a2.plot([xj], [yj / sl], "o", mfc="white", mec=PAL[2], ms=6, zorder=5)
    a2.set_xlim(-5, 20)
    a2.set_ylim(-0.04 * i.max() / sl, i.max() * 1.08 / sl)
    a2.set_xlabel(VGL)
    a2.set_ylabel(rf"$I_{{D}}$ ({pl}A)")
    a2.annotate(
        rf"$V_{{ext}}$ = {res['vext']:.1f} V"
        + "\n"
        + rf"$V_{{th}}$ = $V_{{ext}}$ - $V_{{DS}}$/2 = {res['vth']:.1f} V",
        xy=(res["vext"], 0),
        xytext=(6.5, i.max() * 0.22 / sl),
        color=PAL[2],
        fontsize=9.5,
        arrowprops=dict(arrowstyle="-", color=PAL[2], lw=0.8),
    )
    gx, gp = prefix(res["gm"].max())
    b = a2.twinx()
    b.spines["right"].set_visible(True)
    b.spines["right"].set_color(AXC)
    b.grid(False)
    b.plot(res["xg"], res["gm"] / gx, c=PAL[1], lw=1.4)
    b.set_ylim(0, res["gm"].max() * 1.5 / gx)
    b.set_ylabel(rf"$g_{{m}}$ ({gp}S)", color=PAL[1])
    b.tick_params(axis="y", colors=PAL[1])
    save(fig, name)


def trend(name):
    fig, (a1, a2) = new(2)
    x = [r["vds"] for r in rows]
    a1.plot(x, [r["vth_fwd"] for r in rows], "o-", c=PAL[0], label="forward")
    a1.plot(x, [r["vth_bwd"] for r in rows], "o--", c=PAL[1], label="backward")
    a1.set_ylim(0, 5)
    a1.set_ylabel(r"$V_{th}$ (V)")
    a1.legend(loc="lower left", bbox_to_anchor=(0.45, 0.3))
    a2.plot(x, [r["ss"] for r in rows], "o-", c=PAL[0])
    a2.set_ylim(0, 600)
    a2.set_ylabel("SS (mV/dec)")
    for a in (a1, a2):
        a.set_xticks(x)
        a.set_xlim(0, 21)
        a.set_xlabel(r"$V_{DS}$ (V)")
    save(fig, name)


def mobility(name):
    fig, ax = new()
    for r, c in zip(RUNS[:2], PAL):
        for l, res in zip(r["legs"][:2], r["res"][:2]):
            mu = res["gm"] * L_CM / (W_CM * COX * r["vds"])
            ax.plot(
                res["xg"],
                mu,
                c=c,
                ls="--" if l["back"] else "-",
                lw=1.5,
                label=rf"$V_{{DS}}$ = {r['vds']:g} V, "
                + ("backward" if l["back"] else "forward"),
            )
    ax.set_xlim(-20, 20)
    ax.set_ylim(0, 1.0)
    ax.set_xlabel(VGL)
    ax.set_ylabel(r"$\mu_{lin}$ (cm$^{2}$/Vs)")
    ax.legend(loc="center left", bbox_to_anchor=(0.0, 0.4))
    save(fig, name)


overlay("fig_overlay_linear.png", False)
overlay("fig_overlay_log.png", True)
hysteresis("fig_hysteresis.png")
gate_leak("fig_gate_leakage.png")
output_family("fig_output_family.png")
threshold("fig_threshold.png")
trend("fig_trend.png")
mobility("fig_mobility.png")
print(json.dumps(numbers, indent=1))
