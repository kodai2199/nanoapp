# ruff: noqa: E731, E741  (mockup scripts, not product code)
"""Builds options.html from numbers.json, app.css (parity text is embedded) (helper, not part of the app).

Run: cd /var/tmp/nanoapp-m64/wt-m8 && uv run python specs/m8_analyses_frame/build_page.py
The mock screens are iframes (srcdoc) so the app's CSS cannot clash with Tailwind and DaisyUI.
"""

import html
import json
from pathlib import Path

D = Path(__file__).resolve().parent
NUM = json.loads((D / "numbers.json").read_text())
APP_CSS = (D / "app.css").read_text()
RUNS = NUM["runs"]
GEO = NUM["geometry"]
EPS0, EPS_R = 8.854e-14, 3.9
COX_CALC = EPS0 * EPS_R / (GEO["t_ox_nm"] * 1e-7) * 1e9  # nF/cm2

EXTRA_CSS = """
body{background:#fff}
.scrim{position:absolute;inset:0;background:rgba(16,24,40,.30);z-index:4}
.sheet{position:absolute;z-index:6;background:var(--surf);border:1px solid var(--line2);border-radius:14px;box-shadow:var(--sh);padding:8px}
.sh-t{display:flex;align-items:center;justify-content:space-between;padding:8px 10px 2px;font-size:15px;font-weight:600}
.sh-s{padding:0 10px 8px;font-size:12.5px;color:var(--mu);line-height:17px}
.sh-i{display:flex;flex-direction:column;gap:2px;padding:9px 10px;border-radius:10px}
.sh-i.f{background:var(--acs);box-shadow:inset 0 0 0 1px var(--acl)}
.sh-i b{font-size:13.5px;font-weight:600}
.sh-i i{font-style:normal;font-size:12px;color:var(--mu)}
.sh-f{display:flex;justify-content:flex-end;gap:8px;padding:10px 6px 4px}
.figwrap img{display:block;width:100%;height:auto}
.rv .main{padding-top:20px}
.rv .hd{margin-bottom:12px}
.rv .btn{margin-top:14px}
.links{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-top:10px;font-size:12.5px;color:var(--mu)}
.links .mono{font-family:'JetBrains Mono',monospace;font-size:11.5px;color:var(--tx2)}
.nt .rt{height:28px;font-size:12.5px;grid-template-columns:none}
.nt .rt.h{height:30px;font-size:10.5px;text-transform:none;letter-spacing:0}
.nt .off{color:var(--mu);opacity:.6}
.nt .nd{color:var(--mu);font-style:italic}
.note{margin-top:6px;font-size:12px;color:var(--mu);line-height:17px}
.sup{font-size:.75em;vertical-align:super;line-height:0}
.pl{display:flex;align-items:center;gap:10px}
.dim{opacity:.55}
.ph .tl{display:flex;align-items:center;gap:12px}
"""

IC = {
    "bench": '<rect x="3.5" y="4.5" width="17" height="11" rx="2"/><path d="M8 19.5h8M12 15.5v4M7 11l3-3 3 2.5 4-4"/>',
    "exp": '<path d="M9.5 4.5h5M10.5 4.5v5.2L5.2 18a1.6 1.6 0 0 0 1.4 2.5h10.8a1.6 1.6 0 0 0 1.4-2.5l-5.3-8.3V4.5"/><path d="M7.5 15h9"/>',
    "runs": '<path d="M4 6h16M4 12h10M4 18h6"/><circle cx="18" cy="16" r="3.5"/><path d="M18 14.5V16l1 .8"/>',
    "ana": '<path d="M4 19V5M4 19h16"/><path d="M7 15l4-5 3 3 5-7"/>',
    "back": '<path d="M14.5 6l-6 6 6 6"/>',
    "set": '<path d="M4 7h9M17 7h3M4 17h3M11 17h9"/><circle cx="15" cy="7" r="2"/><circle cx="9" cy="17" r="2"/>',
    "sun": '<circle cx="12" cy="12" r="3.8"/><path d="M12 3v2M12 19v2M3 12h2M19 12h2M5.6 5.6L7 7M17 17l1.4 1.4M5.6 18.4L7 17M17 7l1.4-1.4"/>',
    "moon": '<path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z"/>',
    "folder": '<path d="M3.5 7.5a2 2 0 0 1 2-2h4l2 2.2h7a2 2 0 0 1 2 2V17.5a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2z"/>',
    "check": '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
    "dl": '<path d="M12 4v11M8 11l4 4 4-4M5 19h14"/>',
    "search": '<circle cx="11" cy="11" r="6"/><path d="M20 20l-4.2-4.2"/>',
    "chev": '<path d="M9 6l6 6-6 6"/>',
    "x": '<path d="M6 6l12 12M18 6L6 18"/>',
}


def svg(k, s=16):
    return (
        f'<svg class="ic" width="{s}" height="{s}" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        f'stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{IC[k]}</svg>'
    )


def sidebar(active):
    items = [("Bench", "bench", 1), ("Experiments", "exp", 2), ("Runs", "runs", 3)]
    nav = "".join(
        f'<div class="navrow{" act" if n == active else ""}"><span class="ni">{svg(i, 18)}</span><span class="nl">{n}</span><kbd>{k}</kbd></div>'
        for n, i, k in items
    )
    return f"""<aside class="sb"><div class="brand"><span class="mark"><svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="#fff" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M2 3.5L7 12.5l1.2-3.5L14 5"/></svg></span><span>NanoApp</span></div>
<div class="session"><div class="s-row"><span class="badge">AR</span><span class="ut"><b>Anna Rossi</b><i>{svg("folder", 13)}Transfer curves</i></span></div></div>
<div class="eyebrow"><span>In this project</span></div><div class="nav">{nav}</div><div class="grow"></div>
<div class="navrow back"><span class="ni">{svg("back", 18)}</span><span class="nl">All projects</span><kbd>Esc</kbd></div>
<div class="sb-foot"><div class="navrow"><span class="ni">{svg("set", 18)}</span><span class="nl">Settings</span><kbd>Ctrl ,</kbd></div>
<div class="segs"><div class="seg"><span class="on">EN</span><span>IT</span></div><div class="seg"><span class="on">{svg("sun", 15)}</span><span>{svg("moon", 15)}</span></div></div></div></aside>"""


def status(keys, right):
    k = "".join(f'<span class="k"><kbd>{a}</kbd> {b}</span>' for a, b in keys)
    return f'<div class="status">{k}<span class="grow"></span><span class="k st"><span class="live-dot g"></span>smu1 connected · Simulated</span><span class="k st">{right}</span></div>'


def frame_doc(
    active, crumb, title, sub, acts, body, overlay="", keys=None, right="9 runs", cls=""
):
    keys = keys or [
        ("↵", "open"),
        ("A", "analyse"),
        ("1", ""),
    ]
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><style>{APP_CSS}{EXTRA_CSS}</style></head><body>
<div class="app light {cls}"><div class="body">{sidebar(active)}<main class="main"><header class="hd"><div class="hd-l"><div class="crumb">{crumb}</div><h1>{title}</h1><p class="sub">{sub}</p></div><div class="acts">{acts}</div></header>{body}</main></div>{status(keys, right)}{overlay}</div></body></html>"""


def btn(label, kind="secondary", icon=None, key=None):
    i = svg(icon) if icon else ""
    k = (
        f'<kbd class="on-acc">{key}</kbd>'
        if key and kind == "primary"
        else (f"<kbd>{key}</kbd>" if key else "")
    )
    return f'<button class="btn {kind}">{i}{label}{k}</button>'


ROWS = [  # when, name, sample, vds, points, time
    ("2026-12-02 14:02", "S12", "A-07", "vds=20V"),
    ("2026-12-02 13:41", "S11", "A-07", "vds=10V"),
    ("2026-12-02 13:20", "S10", "A-07", "vds=5V"),
    ("2026-12-02 13:02", "S09", "A-07", "vds=1V"),
    ("2026-12-01 17:05", "S08", "A-06", "vds=0.1V"),
    ("2026-12-01 16:30", "S07", "A-06", "vds=0.1V"),
    ("2026-12-01 15:12", "S06", "A-05", "vds=0.1V"),
    ("2026-11-30 10:48", "S05", "A-05", "vds=0.1V"),
]


def runs_table(selected, rows=None):
    h = (
        '<div class="rt h"><span>When</span><span>Experiment</span><span>Name</span><span>Sample</span>'
        '<span>Parameters</span><span class="n">Points</span><span class="n">Time</span><span>Ending</span></div>'
    )
    out = ""
    for n, (w, name, s, p) in enumerate(rows or ROWS):
        sel = " sel" if n in selected else ""
        out += (
            f'<div class="rt{sel}"><span class="c">{w}</span><span>Transfer curve</span><span><b style="font-weight:600">{name}</b></span>'
            f'<span class="c">{s}</span><span class="mn2">{p}</span><span class="n">804</span><span class="n c">03:12</span>'
            f'<span class="end"><span class="okt">{svg("check", 14)}Done</span><span class="tag">Simulated</span></span></div>'
        )
    return f'<section class="panel" style="overflow:hidden">{h}{out}</section>'


def runs_screen(selected, sub, acts, overlay, rows=None):
    tools = (
        f'<div class="tools"><div class="field">{svg("search")}<span>Filter runs</span><kbd>/</kbd></div>'
        f'<span class="muted">Space selects, Shift extends</span></div>'
    )
    return frame_doc(
        "Runs",
        "Transfer curves",
        "Runs",
        sub,
        acts,
        tools + runs_table(selected, rows),
        overlay,
        keys=[("↵", "open"), ("Space", "select"), ("A", "analyse"), ("/", "filter")],
    )


def pngs(src):
    return f'<div class="figwrap"><img src="{src}" alt=""></div>'


def chips(items, saved):
    t = "".join(f'<span class="tag">{i}</span>' for i in items)
    return f'<div class="links">Runs linked: {t}<span style="flex:1"></span>Saved as <span class="mono">{saved}</span></div>'


RUN_TAGS = [
    f"S{n} · V<sub>DS</sub> {v:g} V" for n, v in zip((9, 10, 11, 12), (1, 5, 10, 20))
]
EXPORT = (
    btn("Export PNG", icon="dl")
    + btn("Export CSV", icon="dl")
    + btn("Show folder", icon="folder")
)


def toggle(on):
    return f'<span class="chs"><span class="{"on" if on == "Linear" else ""}">Linear</span><span class="{"on" if on == "Log" else ""}">Log</span></span>'


def result(
    title, sub, fig, left, right="", extra="", cls="rv", crumb="Runs · Analyses"
):
    body = (
        f'<section class="panel" style="overflow:hidden"><div class="ph" style="height:40px"><span class="tl">{left}</span>'
        f'<span class="prog">{right}</span></div>{pngs(fig)}</section>{extra}'
    )
    return frame_doc(
        "Runs",
        crumb,
        title,
        sub,
        EXPORT,
        body,
        cls=cls,
        right="1 analysis record",
        keys=[("E", "export PNG"), ("L", "linear / log"), ("Esc", "back")],
    )


def sub(n):
    return f"<b>{n}</b>"


def f1(x, d=2):
    return f"{x:.{d}f}"


def sci(x):
    e = int(f"{x:.1e}".split("e")[1])
    return f'{x / 10**e:.1f}×10<span class="sup">{e}</span>'


def table(cols, rows, widths=None, note=""):
    g = f"grid-template-columns:{widths or ' '.join(['1fr'] * len(cols))}"
    h = (
        f'<div class="rt h" style="{g}">'
        + "".join(
            f"<span{' class=n' if i else ''}>{c}</span>" for i, c in enumerate(cols)
        )
        + "</div>"
    )
    b = "".join(
        f'<div class="rt" style="{g}">'
        + "".join(f"<span{' class=n' if i else ''}>{c}</span>" for i, c in enumerate(r))
        + "</div>"
        for r in rows
    )
    return (
        f'<section class="panel nt" style="overflow:hidden;margin-top:10px">{h}{b}</section>'
        + (f'<div class="note">{note}</div>' if note else "")
    )


VDS = lambda r: f"{r['vds']:g}"
SAT_NOTE = "V<sub>DS</sub> = 10 and 20 V are in saturation: V<sub>th</sub> comes from the √I<sub>D</sub> extrapolation, otherwise from the tangent at max g<sub>m</sub> minus V<sub>DS</sub>/2."


def numbers_rows(mob=False):
    out = []
    for r in RUNS:
        star = '<span class="sup">*</span>' if not r["linear_regime"] else ""
        row = [
            VDS(r),
            f"{r['vth_fwd']:.2f}{star}",
            f"{r['vth_bwd']:.2f}{star}",
            f"{r['dvth']:.2f}",
            sci(r["on_off"]),
            f"{r['ss']}",
            f"{r['gm_max_uS']:.2f}",
        ]
        if mob:
            lin = r["linear_regime"]
            row += [
                f'<span class="{"" if lin else "off"}">{r["mu_lin_max"]:.2f}{"" if lin else "†"}</span>',
                f'<span class="{"off" if lin else ""}">{r["mu_sat"]:.2f}{"†" if lin else ""}</span>',
            ]
        out.append(row)
    return out


B_COLS = [
    "V<sub>DS</sub> (V)",
    "V<sub>th</sub> fwd (V)",
    "V<sub>th</sub> bwd (V)",
    "ΔV<sub>th</sub> (V)",
    "On/off",
    "SS (mV/dec)",
    "g<sub>m</sub> max (µS)",
]
LEAK_COLS = [
    "V<sub>DS</sub> (V)",
    "max |I<sub>G</sub>| (pA)",
    "I<sub>D</sub>(on) / I<sub>G</sub>",
]
LEAK_ROWS = [[VDS(r), str(r["ig_max_pA"]), sci(r["id_over_ig"])] for r in RUNS]


def leak_frame(with_numbers, cap_title="Gate leakage · 4 runs"):
    extra = chips(RUN_TAGS, "gate-leakage-2026-12-02")
    if with_numbers:
        extra = table(LEAK_COLS, LEAK_ROWS, "1fr 1.4fr 1.4fr") + extra
    return result(
        cap_title,
        "I<sub>G</sub> against V<sub>G</sub>, one colour per V<sub>DS</sub>",
        "fig_gate_leakage.png",
        '<span class="tag">Log</span>',
        "forward solid, backward dashed",
        extra,
    )


# ---- frames -----------------------------------------------------------------------------------
sheet_a = """<div class="scrim"></div><div class="sheet" style="right:32px;top:150px;width:420px">
<div class="sh-t"><span>Analyse 4 runs</span><span style="color:var(--mu)">%s</span></div>
<div class="sh-s">Offered because every run has a swept voltage (V<sub>G</sub>) and a current (I<sub>D</sub>, I<sub>G</sub>).</div>
<div class="sh-i f"><b>Transfer curves (overlay)</b><i>4 runs · V<sub>DS</sub> 1, 5, 10, 20 V · legend by V<sub>DS</sub></i></div>
<div class="sh-i"><b>Gate leakage</b><i>I<sub>G</sub> against V<sub>G</sub>, all runs on one figure</i></div>
<div class="sh-i"><b>Hysteresis</b><i>Forward and backward, one colour per cycle</i></div>
<div class="sh-f">%s%s</div></div>""" % (
    svg("x"),
    btn("Cancel", "secondary").replace('class="btn', 'class="btn sm'),
    btn("Run analysis", "primary", key="↵").replace('class="btn', 'class="btn sm'),
)

FRAMES = {}
FRAMES["a1"] = runs_screen(
    {0, 1, 2, 3},
    "<b>4</b> of 8 runs selected · all have V<sub>G</sub> and I<sub>D</sub>",
    btn("Export the list", icon="dl") + btn("Analyse…", "primary", key="A"),
    sheet_a,
)
FRAMES["a2"] = result(
    "Transfer curves · 4 runs",
    "Overlay by V<sub>DS</sub> · 2 cycles each",
    "fig_overlay_log.png",
    toggle("Log"),
    "forward solid, backward dashed",
    chips(RUN_TAGS, "transfer-overlay-2026-12-02"),
)
FRAMES["a3"] = result(
    "Hysteresis · S11",
    "V<sub>DS</sub> = 10 V · 2 cycles",
    "fig_hysteresis.png",
    '<span class="tag">Cycle 1</span><span class="tag" style="color:var(--grn)">Cycle 2</span>',
    "arrows show the sweep direction",
    chips(["S11 · V<sub>DS</sub> 10 V"], "hysteresis-s11"),
)
FRAMES["a4"] = leak_frame(False)
FRAMES["b1"] = result(
    "Threshold · S09",
    "V<sub>DS</sub> = 1 V · cycle 1, forward",
    "fig_threshold.png",
    '<span class="tag">Fit window</span>',
    f"SS = {NUM['detail']['ss']} mV/dec · V<sub>th</sub> = {NUM['detail']['vth']:.2f} V",
    table(B_COLS, numbers_rows(), note=SAT_NOTE),
)
FRAMES["b2"] = result(
    "Trend · 4 runs",
    "V<sub>th</sub> and SS against V<sub>DS</sub>",
    "fig_trend.png",
    '<span class="tag">Mean of 2 cycles</span>',
    "forward solid, backward dashed",
    chips(RUN_TAGS, "trend-vth-ss-2026-12-02"),
)
FRAMES["b3"] = leak_frame(True)

DEV_FORM = f"""<div class="sheet" style="left:50%;top:70px;margin-left:-300px;width:600px;padding:14px">
<div class="sh-t" style="padding-top:2px"><span>Device · sample A-07</span><span style="color:var(--mu)">{svg("x")}</span></div>
<div class="sh-s" style="padding-bottom:12px">Saved with the sample and reused by every analysis on it.</div>
<div class="form" style="padding:0 10px 4px">
<div class="fld"><label>Channel length L</label><div class="inp"><b>{GEO["L_um"]:g}</b><i>µm</i></div></div>
<div class="fld"><label>Channel width W</label><div class="inp"><b>{GEO["W_um"]:g}</b><i>µm</i></div></div>
<div class="fld full"><label>Gate capacitance C<sub>ox</sub></label><span class="chs"><span class="on">From the oxide</span><span>Type the value</span></span></div>
<div class="fld"><label>Oxide thickness</label><div class="inp"><b>{GEO["t_ox_nm"]}</b><i>nm</i></div></div>
<div class="fld"><label>Material</label><div class="inp"><b>SiO₂ (ε<sub>r</sub> = {EPS_R})</b><i>▾</i></div></div>
<div class="fld"><label>C<sub>ox</sub> computed, ε<sub>0</sub>ε<sub>r</sub> / t</label><div class="inp"><b>{COX_CALC:.1f}</b><i>nF/cm²</i></div></div>
<div class="fld"><label>W / L</label><div class="inp"><b>{GEO["W_um"] / GEO["L_um"]:g}</b><i></i></div></div>
</div><div class="sh-f"><button class="btn secondary sm">Cancel</button><button class="btn primary sm">Save to A-07</button></div></div>"""
FRAMES["c1"] = runs_screen(
    {3},
    "<b>1</b> of 8 runs selected",
    btn("Device…", icon="set") + btn("Analyse…", "primary", key="A"),
    '<div class="scrim"></div>' + DEV_FORM,
)
FRAMES["c2"] = result(
    "Mobility · 2 runs",
    "μ<sub>lin</sub> against V<sub>G</sub> · A-07: L 10 µm, W 1000 µm, C<sub>ox</sub> 11.5 nF/cm²",
    "fig_mobility.png",
    '<span class="tag">μ<sub>lin</sub></span>',
    f"μ<sub>lin</sub> max {RUNS[0]['mu_lin_max']:.2f} cm²/Vs",
    table(
        B_COLS + ["μ<sub>lin</sub> max", "μ<sub>sat</sub>"],
        numbers_rows(True),
        "0.8fr 1fr 1fr 1fr 1.1fr 1fr 1fr 1fr 1fr",
        note="† outside its regime (μ<sub>lin</sub> needs V<sub>DS</sub> ≪ V<sub>G</sub> − V<sub>th</sub>, μ<sub>sat</sub> needs saturation). "
        'Analyses without geometry still run; mobility shows "needs L, W, C<sub>ox</sub>".',
    ),
)
FRAMES["c3"] = leak_frame(True)


def iframe(key):
    doc = html.escape(FRAMES[key], quote=True)
    return (
        f'<div class="frame" id="{key}"><iframe srcdoc="{doc}" title="Mock screen {key}" loading="lazy" tabindex="-1" '
        f'width="1120" height="720"></iframe></div>'
    )


def fig(key, cap):
    return f'<figure class="min-w-0">{iframe(key)}<figcaption class="mt-2 text-sm text-base-content/70"><b>{key}</b> · {cap}</figcaption></figure>'


EXTRA_CSS += """
.sr{display:flex;align-items:center;gap:10px;height:30px;padding:0 10px;border-radius:8px;font-size:13px;font-weight:500;color:var(--tx)}
.sr.f{background:var(--acs);box-shadow:inset 0 0 0 1px var(--acl)}
.sr.dim{opacity:.45}
.sr i{margin-left:auto;font-style:normal;color:var(--mu);font-size:12px;font-weight:400}
.sr mark{background:rgba(37,99,235,.2);color:inherit;border-radius:3px;padding:0 1px}
.sr.mu{color:var(--mu);font-weight:400}
.hints{display:flex;gap:16px;align-items:center;padding:10px 10px 4px;border-top:1px solid var(--line);margin-top:8px;font-size:12px;color:var(--mu)}
.hints span{display:flex;gap:6px;align-items:center}
.tabs2{display:flex;gap:4px;border-bottom:1px solid var(--line);margin-bottom:14px}
.tabs2 span{padding:8px 14px;font-weight:600;color:var(--mu);border-bottom:2px solid transparent;margin-bottom:-1px;display:flex;gap:8px;align-items:center}
.tabs2 span.on{color:var(--tx);border-color:var(--ac)}
.ar{display:flex;align-items:center;gap:12px;padding:12px 16px;border-top:1px solid var(--line)}
.ar:first-child{border-top:0}
.ar .ai{width:32px;height:32px;border-radius:8px;background:var(--acs);color:var(--acx);display:flex;align-items:center;justify-content:center;flex:none}
.ar .at{display:flex;flex-direction:column;min-width:0;flex:1}
.ar .at b{font-weight:600;font-size:13.5px}
.ar .at i{font-style:normal;font-size:12px;color:var(--mu)}
.ar .ad{font-size:12.5px;color:var(--mu)}
.rt .ai2{display:inline-flex;width:22px;height:22px;border-radius:6px;background:var(--acs);color:var(--acx);align-items:center;justify-content:center;flex:none}
.pill.a{background:var(--acs)}
.amsg{display:flex;align-items:center;gap:8px;margin:2px 10px 10px;padding:8px 10px;border-radius:8px;background:var(--ambbg);color:var(--amb);font-size:12.5px;font-weight:500;border:1px solid var(--ambln)}
.eyebrow.sp{margin:10px 0 4px}
"""

ROWS_S = [
    ("2026-12-02 14:02", "R41", "S12", "vds=20V"),
    ("2026-12-02 13:41", "R40", "S12", "vds=10V"),
    ("2026-12-02 13:20", "R39", "S12", "vds=5V"),
    ("2026-12-02 13:02", "R38", "S12", "vds=1V"),
    ("2026-12-01 17:05", "R37", "S11", "vds=0.1V"),
    ("2026-12-01 16:30", "R36", "S11", "vds=0.1V"),
    ("2026-12-01 15:12", "R35", "S10", "vds=0.1V"),
    ("2026-11-30 10:48", "R34", "S10", "vds=0.1V"),
]


def eb(label, right=""):
    return f'<div class="eyebrow sp"><span>{label}</span><span>{right}</span></div>'


def sr(name, hint="", cls="", icon=None):
    i = svg(icon, 15) if icon else ""
    return f'<div class="sr {cls}">{i}<span>{name}</span><i>{hint}</i></div>'


HINTS = (
    '<div class="hints"><span><kbd>↑</kbd><kbd>↓</kbd> move</span><span><kbd>↵</kbd> choose</span>'
    '<span><kbd>Esc</kbd> close</span><span style="margin-left:auto">Type to filter</span></div>'
)
SH_TOP = "left:50%;margin-left:-320px;width:640px;top:34px"
SMALL = lambda b: b.replace('class="btn', 'class="btn sm')
MOB = "Field-effect <mark>mob</mark>ility"

s1_sheet = f"""<div class="scrim"></div><div class="sheet" style="{SH_TOP}">
<div class="sh-t"><span>Analyse 4 runs</span><span style="color:var(--mu)">{svg("x")}</span></div>
<div class="sh-s">S12 · transfer curves · V<sub>DS</sub> 1, 5, 10, 20 V</div>
<div class="field" style="width:auto;margin:0 6px 4px">{svg("search")}<span>mob<i style="border-left:1.5px solid var(--ac);margin-left:1px"></i></span><kbd>Esc</kbd></div>
{eb("Suggested", "named by the experiment, then last used")}
{sr("Transfer threshold (V<sub>th</sub>, SS, on/off)", "named by the experiment", "dim")}
{sr(MOB, "last used here", "f")}
{eb("nanoapp FET analyses", "6")}
{sr("Transfer curves (overlay)", "", "dim")}{sr("Output curves (family by V<sub>G</sub>)", "", "dim")}{sr("Hysteresis", "", "dim")}
{sr("Gate leakage", "", "dim")}{sr("Trend against V<sub>DS</sub>", "", "dim")}{sr("Map heatmap", "", "dim")}
{eb("Lab extras", "3")}
{sr("Hall mobility", "", "dim")}{sr("Sheet resistance", "", "dim")}{sr("Drift between runs", "", "dim")}
<div style="height:6px"></div>{sr("9 more need columns these runs lack", "show which", "mu", "chev")}
{HINTS}</div>"""

s2_sheet = f"""<div class="scrim"></div><div class="sheet" style="{SH_TOP};padding:10px 8px 8px">
<div class="sh-t"><span style="display:flex;gap:8px;align-items:center"><span style="color:var(--mu);display:flex">{svg("back")}</span>Field-effect mobility</span><span style="color:var(--mu)">{svg("x")}</span></div>
<div class="sh-s">4 runs · S12 · needs the sample's L, W and C<sub>ox</sub></div>
{eb("Settings", "remembered per experiment")}
<div class="form" style="padding:0 10px 4px">
<div class="fld full"><label>Regime</label><span class="chs"><span class="on">Auto</span><span>Linear</span><span>Saturation</span></span></div>
<div class="fld"><label>V<sub>G</sub> window, from</label><div class="inp ph"><b>whole sweep</b><i>V</i></div></div>
<div class="fld"><label>V<sub>G</sub> window, to</label><div class="inp ph"><b>whole sweep</b><i>V</i></div></div></div>
{eb("Sample S12", "saved to the sample")}
<div class="amsg">{svg("x", 14)}<span>Sample S12: W and C<sub>ox</sub> are missing</span></div>
<div class="form" style="padding:0 10px 4px">
<div class="fld"><label>Channel length L · set</label><div class="inp" style="opacity:.75"><b>10</b><i>µm</i></div></div>
<div class="fld"><label>Channel width W</label><div class="inp bad ph"><b>needed</b><i>µm</i></div></div>
<div class="fld full"><label>Gate capacitance C<sub>ox</sub></label><div class="inp bad ph"><b>needed</b><i>nF/cm²</i></div>
<div style="margin-top:4px"><span class="linkb">or oxide: thickness + material {svg("chev", 12)}</span></div></div></div>
<div style="height:4px"></div>{sr("Optional · Contact resistance", "not set: μ not corrected", "mu", "chev")}
<div class="sh-f">{SMALL(btn("Cancel"))}{SMALL(btn("Analyse 4 runs", "primary", key="↵"))}</div></div>"""


def pgroup(title, tag, fields):
    return (
        f'<div class="eyebrow sp" style="margin-top:12px"><span>{title}</span><span class="tag">{tag}</span></div>'
        f'<div class="form" style="padding:0 10px 4px">{fields}</div>'
    )


def fld(label, unit, val=None, opt=False, full=False, extra=""):
    inner = f"<b>{val}</b>" if val else "<b>not set</b>"
    o = (
        ' <span class="tag" style="height:16px;font-size:10px;margin-left:4px">Optional</span>'
        if opt
        else ""
    )
    return f'<div class="fld{" full" if full else ""}"><label>{label}{o}</label><div class="inp{"" if val else " ph"}">{inner}<i>{unit}</i></div>{extra}</div>'


s3_sheet = f"""<div class="scrim"></div><div class="sheet" style="{
    SH_TOP
};padding:12px 8px 8px;top:70px">
<div class="sh-t"><span>Sample S12</span><span style="color:var(--mu)">{
    svg("x")
}</span></div>
<div class="sh-s">Physical facts about the device. Entered once, reused by every analysis.</div>
{
    pgroup(
        "FET geometry",
        "Used by nanoapp FET analyses",
        fld("Channel length L", "µm", "10")
        + fld("Channel width W", "µm")
        + fld(
            "Gate capacitance C<sub>ox</sub>",
            "nF/cm²",
            full=True,
            extra='<div style="margin-top:4px"><span class="linkb">or oxide: thickness + material '
            + svg("chev", 12)
            + "</span></div>",
        ),
    )
}
{pgroup("Hall", "Used by Lab extras", fld("Hall bar width", "µm", opt=True))}
<div class="sh-s" style="padding:12px 10px 4px">Only properties an installed analysis uses are shown.</div>
<div class="sh-f">{SMALL(btn("Cancel"))}{
    SMALL(btn("Save to S12", "primary"))
}</div></div>"""

FRAMES["s1"] = runs_screen(
    {0, 1, 2, 3},
    "<b>4</b> of 8 runs selected",
    btn("Export the list", icon="dl") + btn("Analyse…", "primary", key="A"),
    s1_sheet,
    ROWS_S,
)
FRAMES["s2"] = runs_screen(
    {0, 1, 2, 3},
    "<b>4</b> of 8 runs selected",
    btn("Export the list", icon="dl") + btn("Analyse…", "primary", key="A"),
    s2_sheet,
    ROWS_S,
)
FRAMES["s3"] = runs_screen(
    {0},
    "<b>1</b> of 8 runs selected",
    btn("Sample…", icon="folder") + btn("Analyse…", "primary", key="A"),
    s3_sheet,
    ROWS_S,
)


def ana_row(date, title):
    return (
        f'<div class="rt" style="grid-template-columns:122px 1fr 160px"><span class="c">{date}</span>'
        f'<span style="display:flex;gap:10px;align-items:center"><span class="ai2">{svg("ana", 14)}</span><b style="font-weight:600">{title}</b><span class="tag">Analysis</span></span>'
        f'<span class="end"><span class="tag">S12</span></span></div>'
    )


def run_row(w, name, s, p, n_ana, sel=False):
    badge = f'<span class="pill a">{n_ana} analyses</span>' if n_ana else ""
    return (
        f'<div class="rt{" sel" if sel else ""}"><span class="c">{w}</span><span>Transfer curve</span><span><b style="font-weight:600">{name}</b></span>'
        f'<span class="c">{s}</span><span class="mn2">{p}</span><span class="n">804</span><span class="n c">03:12</span>'
        f'<span class="end"><span class="okt">{svg("check", 14)}Done</span>{badge}</span></div>'
    )


head = (
    '<div class="rt h"><span>When</span><span>Experiment</span><span>Name</span><span>Sample</span>'
    '<span>Parameters</span><span class="n">Points</span><span class="n">Time</span><span>Ending</span></div>'
)
mixed = (
    ana_row("2026-12-02 15:10", "Field-effect mobility · 4 runs")
    + run_row(*ROWS_S[0], 2)
    + run_row(*ROWS_S[1], 2)
    + ana_row("2026-12-02 14:55", "Transfer threshold · 4 runs")
    + run_row(*ROWS_S[2], 2)
    + run_row(*ROWS_S[3], 2)
    + run_row(*ROWS_S[4], 0)
    + run_row(*ROWS_S[5], 0)
)
s4_tools = (
    f'<div class="tools"><div class="pl"><span class="chs"><span>Runs</span><span>Analyses</span><span class="on">Both</span></span>'
    f'<div class="field" style="width:240px">{svg("search")}<span>Filter</span><kbd>/</kbd></div></div>'
    f'<span class="muted">A badge counts the analyses that use a run</span></div>'
)
FRAMES["s4"] = frame_doc(
    "Runs",
    "Transfer curves",
    "Runs",
    "<b>8</b> runs · <b>2</b> analyses · newest first",
    btn("Export the list", icon="dl") + btn("Analyse…", "primary", key="A"),
    s4_tools
    + f'<section class="panel" style="overflow:hidden">{head}{mixed}</section>',
    keys=[
        ("↵", "open"),
        ("A", "analyse"),
        ("/", "filter"),
        ("Tab", "Runs · Analyses · Both"),
    ],
)

r4 = RUNS[3]
res_rows = (
    f'<div class="ar"><span class="ai">{svg("ana", 18)}</span><span class="at"><b>Transfer threshold · 4 runs</b>'
    f'<i>V<sub>th</sub> {r4["vth_fwd"]:.2f} V fwd · SS {r4["ss"]} mV/dec for this run · 2026-12-02 14:55</i></span><span class="tag">Up to date</span></div>'
    f'<div class="ar"><span class="ai">{svg("ana", 18)}</span><span class="at"><b>Field-effect mobility · 4 runs</b>'
    f'<i>μ<sub>sat</sub> {r4["mu_sat"]:.2f} cm²/Vs for this run · L, W, C<sub>ox</sub> from sample S12 · 2026-12-02 15:10</i></span><span class="tag">Up to date</span></div>'
)
s5_body = (
    f'<div class="tabs2"><span>Plot</span><span>Table</span><span>Log</span><span class="on">Analyses <span class="pill a">2</span></span></div>'
    f'<div class="links" style="margin:0 0 12px"><span>Pinned</span>{SMALL(btn("Threshold"))}{SMALL(btn("Mobility"))}'
    f'<span class="muted">up to 3, one click each</span></div>'
    f'<section class="panel" style="overflow:hidden"><div class="ph" style="height:40px"><span>Results that use R41</span></div>{res_rows}</section>'
    f'<div class="note">Running the same analysis on the same runs, with the same settings and sample properties, replaces its result instead of adding one.</div>'
)
FRAMES["s5"] = frame_doc(
    "Runs",
    "Transfer curves · Runs",
    "R41",
    "S12 · V<sub>DS</sub> 20 V · 2026-12-02 14:02 · 804 points",
    btn("Export CSV", icon="dl") + btn("Analyse…", "primary", key="A"),
    s5_body,
    keys=[("A", "analyse"), ("←", "tabs"), ("Esc", "back")],
    right="R41",
)

DESIGN_RULES = """<ul class="list-disc pl-5 space-y-2 text-sm">
<li><b>One entry point.</b> "Analyse…" (key A) on selected runs, or inside an open run. The sheet lists only analyses whose needed column meanings the runs have. Type to filter, Enter runs the highlighted one.</li>
<li><b>Sheet order.</b> "Suggested" first: the analyses the experiment names, then those last used on this experiment, at most 3. Then the rest listed under their plugin, each plugin folded past 7 items. One muted line, "9 more need columns these runs lack", expands to say which columns.</li>
<li><b>Two kinds of input, never mixed.</b> Analysis settings (a fit window, a V<sub>G</sub> range) have defaults, live in the Analyse sheet and are remembered per experiment. Sample properties (physical facts: L, W, C<sub>ox</sub>, or any property a plugin declares, such as "Hall bar width") are stored on the sample, entered once and reused by every analysis.</li>
<li><b>Needed or optional.</b> An analysis declares each property it uses. Needed and missing: the sheet shows just those fields inline ("Sample S12: L and W are missing") and saves them to the sample. Optional and missing: it runs, leaves out what depends on it and says so in one line ("Contact resistance not set: μ not corrected").</li>
<li><b>Results are records in the project, listed with the runs.</b> The Runs screen filter has Runs · Analyses · Both. A run row shows a badge with its analyses count. An open run has an Analyses tab listing its results plus up to 3 pinned one-click buttons. The same analysis on the same runs, settings and properties replaces its result instead of adding one.</li></ul>"""

SEC_DESIGN = (
    '<section id="design" class="mt-12 min-w-0"><h2 class="text-2xl font-semibold mb-1">Option C at scale: the design</h2>'
    '<p class="text-base-content/70 mb-4">How the Analyse sheet, sample properties and results stay manageable with many analysis plugins.</p>'
    f'<div class="card bg-base-100 border border-base-300 mb-6"><div class="card-body p-4 sm:p-6 min-w-0 gap-2"><h3 class="card-title text-base">Rules</h3>{DESIGN_RULES}</div></div>'
    '<div class="grid grid-cols-1 gap-8">'
    + fig(
        "s1",
        'Analyse sheet, 4 runs selected. Typing "mob" highlights the match and dims the rest; Enter runs the highlighted one.',
    )
    + fig(
        "s2",
        "After choosing Field-effect mobility: settings with defaults, then only the missing sample properties, inline. Optional ones stay collapsed.",
    )
    + fig(
        "s3",
        "Sample sheet for S12: properties listed under the analyses that use them. Only properties an installed analysis uses are shown.",
    )
    + fig(
        "s4",
        "Runs screen with the Runs · Analyses · Both filter: run rows carry an analyses badge, analysis rows sit beside them.",
    )
    + fig(
        "s5", "An open run: Analyses tab with its results and pinned one-click buttons."
    )
    + "</div></section>"
)


# ---- parity -----------------------------------------------------------------------------------
PARITY_MD = """Answer: No. Master today has a transfer-curve and an IV-curve plugin on simulated instruments. Most of the old app is planned (M7 to M9.2); a few things are dropped by decision, and a few are covered by no milestone.

| Group | Old app capability | New status | Note |
|---|---|---|---|
| Measurements | Transfer curve I_DS vs V_G at fixed V_DS | Done (basic); full in M9 | No cycles, no I_G yet |
| Measurements | Output curve I_DS vs V_DS at fixed V_G | Planned M9 | |
| Measurements | Hysteresis cycles (N back-and-forth sweeps) | Planned M9 | |
| Measurements | Ramps to the start values, return to 0 V at the end | Done in the SDK (ramps, at end: zero/hold) | Ramps are no longer saved as data (decision, M3) |
| Measurements | 2D map I_DS(V_G, V_DS) | Planned M8.1 | Map plot exists in the SDK |
| Measurements | Lock-in point / sweep / serpentine map, SR830, 34401A, SR570 conversions | Planned M9.1 | Simulated SR830 only today |
| Measurements | Pulses from a CSV of voltages | Planned M9.2 | |
| Measurements | Keithley 2612, 2400, 2420, 6430 drivers | Planned M9 | Simulated source meter only today |
| Measurements | GPIB/USB/serial discovery | Partly: discover hook + bench | No VISA code yet; M9 drivers add it |
| Measurements | "Zero outputs" button on the lock-in panel | Missing | Only the automatic safe state |
| Measurements | Stop keeping partial data, keep PC awake, safety limits | Done | M2, M5, M6 |
| Graphs | Live plot while running (plottr) | Done | The app's own live plots |
| Graphs | I_DS vs V PNG per run | Done | PNG export, one per declared plot |
| Graphs | I_G vs V PNG per run (_IG.png) | Missing | No plugin records I_G yet |
| Graphs | Hysteresis figure, all cycles | Planned M8 (needs M9 cycles) | Old app joined cycles in one colour |
| Graphs | Ramp figures | Dropped | Ramps are not data |
| Graphs | Map heatmap | Planned M8.1 | Map export exists |
| Graphs | Lock-in 2x2 X/Y/R/phase, pulse figures | Planned M9.1 / M9.2 | As plots the experiments declare |
| Graphs | Engineering unit prefixes on axes | To check | Old code had a prefix bug |
| Data | CSV per run, PNG next to it | Done | points.csv, Feather new |
| Data | V_DS only in the file name | Fixed | V_DS is a column |
| Data | QCoDeS .db, logbook.txt, Origin files | Dropped by decision | run.json, Parquet and log.jsonl instead |
| Data | Pulse input CSV kept with the run | Planned M6.4 file parameter / M9.2 | |
| App | Users, language, experiment folders (projects), roles, errors | Done | M4 to M6.1 |
| App | Desktop icon, no terminal | Planned M7 | |
| Analyses | Figure chosen by file name | Replaced in M8 | By the columns a run has |
| Analyses | Mobility, V_th, fits | Never existed | The old code only plotted |

Gaps no milestone covers: I_G plots for output and transfer curves; the "zero outputs" button; real VISA discovery is left to M9's drivers.
What M8 should close: the output/transfer figures including I_G, the hysteresis figure with cycles, overlays of several runs, chosen by columns.
"""


def parity():
    lines = PARITY_MD.splitlines()
    answer = lines[0].removeprefix("Answer: ").strip()
    rows = [
        [c.strip() for c in l.strip("|").split("|")]
        for l in lines
        if l.startswith("| ") and not l.startswith("| Group")
    ]
    closing = [l for l in lines[2:] if l.strip() and not l.startswith("|")]

    def badge(s):
        t = s.lower()
        if (
            t.startswith("done (basic)")
            or t.startswith("partly")
            or t.startswith("to check")
        ):
            c = "badge-warning"
        elif t.startswith("done") or t.startswith("fixed"):
            c = "badge-success"
        elif t.startswith("planned") or t.startswith("replaced"):
            c = "badge-info"
        elif t.startswith("missing"):
            c = "badge-error"
        else:
            c = "badge-neutral"
        return f'<span class="badge badge-soft {c} h-auto min-h-6 py-0.5 whitespace-normal text-left">{html.escape(s)}</span>'

    body, last = "", None
    for g, old, new, note in rows:
        first = g != last
        last = g
        top = " border-t-2 border-base-300" if first else ""
        body += (
            f'<tr class="{top}"><td class="align-top font-semibold">{g if first else ""}</td><td class="align-top break-words">{html.escape(old)}</td>'
            f'<td class="align-top">{badge(new)}</td><td class="align-top break-words text-base-content/70">{html.escape(note)}</td></tr>'
        )
    a, b = [html.escape(x) for x in closing[:2]]
    a = a.replace("Gaps no milestone covers:", "<b>Gaps no milestone covers:</b>")
    b = b.replace("What M8 should close:", "<b>What M8 should close:</b>")
    return f"""<section id="parity" class="card bg-base-100 border border-base-300 min-w-0"><div class="card-body min-w-0 gap-3">
<h2 class="card-title text-xl">Does the new app do 100% of the old one?</h2><p><b>{html.escape(answer)}</b></p>
<table class="table table-sm table-fixed w-full"><thead><tr><th class="w-[11%]">Area</th><th class="w-[33%]">Old app capability</th><th class="w-[24%]">New status</th><th>Note</th></tr></thead><tbody>{body}</tbody></table>
<div class="alert alert-info alert-soft items-start text-base-content"><div class="min-w-0 space-y-1"><p>{a}</p><p>{b}</p></div></div></div></section>"""


# ---- page -------------------------------------------------------------------------------------
Y, N = (
    '<span class="text-success font-bold">✓</span>',
    '<span class="text-base-content/40">—</span>',
)


def cell(v, note=""):
    s = Y if v else N
    return (
        f'{s}<span class="block text-xs text-base-content/60">{note}</span>'
        if note
        else s
    )


TABLE = [
    (
        "Per-run figures as the old app (I<sub>D</sub> vs V, I<sub>G</sub> vs V, separate)",
        (1, ""),
        (1, ""),
        (1, "I<sub>G</sub> plot is new: no plugin records it yet"),
    ),
    (
        "Overlay of several runs with legend (transfer by V<sub>DS</sub>, output by V<sub>G</sub>)",
        (1, ""),
        (1, ""),
        (1, ""),
    ),
    ("Log |I<sub>D</sub>| axis", (1, "toggle"), (1, "toggle"), (1, "toggle")),
    (
        "Hysteresis split by direction and cycle",
        (1, "needs M9 cycles"),
        (1, ""),
        (1, ""),
    ),
    ("Gate leakage I<sub>G</sub> figure", (1, ""), (1, ""), (1, "")),
    ("Map heatmap", (1, "M8.1"), (1, "M8.1"), (1, "M8.1")),
    (
        "Threshold V<sub>th</sub> (extrapolation at max g<sub>m</sub>)",
        (0, ""),
        (1, "linear: tangent; saturation: √I<sub>D</sub>"),
        (1, ""),
    ),
    ("g<sub>m</sub> curve", (0, ""), (1, ""), (1, "")),
    ("On/off ratio", (0, ""), (1, ""), (1, "")),
    ("Subthreshold swing (mV/dec)", (0, ""), (1, ""), (1, "")),
    ("Hysteresis width ΔV<sub>th</sub>", (0, ""), (1, ""), (1, "")),
    (
        "Gate leakage numbers (max I<sub>G</sub>, I<sub>D</sub>/I<sub>G</sub>)",
        (0, ""),
        (1, ""),
        (1, ""),
    ),
    (
        "Trend plots (V<sub>th</sub>, SS per run or V<sub>DS</sub>)",
        (0, ""),
        (1, ""),
        (1, ""),
    ),
    (
        "Device geometry per sample (L, W, C<sub>ox</sub>)",
        (0, ""),
        (0, ""),
        (1, "saved with the sample"),
    ),
    (
        "Mobility μ<sub>lin</sub>, μ<sub>sat</sub>, μ vs V<sub>G</sub>",
        (0, ""),
        (0, ""),
        (1, ""),
    ),
]
SIZE = ("Size of work", "S", "M", "L")
M9 = (
    "What M9 (real Keithley FET) gets out of it",
    "Real curves plotted, overlaid, split by cycle; every number still read by eye",
    "V<sub>th</sub>, SS, on/off, ΔV<sub>th</sub> per real device and trends over runs, no geometry typed",
    "All of B plus real μ to compare with the literature and the old Origin numbers",
)


def summary_table():
    rows = "".join(
        f'<tr><td class="align-top">{r[0]}</td>'
        + "".join(f'<td class="align-top">{cell(*c)}</td>' for c in r[1:])
        + "</tr>"
        for r in TABLE
    )
    rows += (
        f'<tr class="font-semibold"><td>{SIZE[0]}</td>'
        + "".join(f"<td>{x}</td>" for x in SIZE[1:])
        + "</tr>"
    )
    rows += (
        f'<tr><td class="align-top">{M9[0]}</td>'
        + "".join(f'<td class="align-top text-xs">{x}</td>' for x in M9[1:])
        + "</tr>"
    )
    return f"""<table class="table table-sm table-fixed w-full"><thead><tr><th class="w-[34%] whitespace-normal">&nbsp;</th><th class="w-[18%] whitespace-normal align-top">A<br>Figures only</th>
<th class="w-[22%] whitespace-normal align-top">B<br>Figures + numbers without geometry</th><th class="w-[26%] whitespace-normal align-top">C<br>Figures + FET numbers <span class="badge badge-primary badge-sm">recommended</span></th></tr></thead><tbody>{rows}</tbody></table>"""


def goodleaves(good, leaves):
    g = "".join(f"<li>{x}</li>" for x in good)
    l = "".join(f"<li>{x}</li>" for x in leaves)
    return (
        f'<div class="grid grid-cols-1 sm:grid-cols-2 gap-4 mt-4"><div class="card bg-base-100 border border-base-300 min-w-0"><div class="card-body p-4 gap-1">'
        f'<h4 class="font-semibold text-success">Good for</h4><ul class="list-disc pl-5 text-sm space-y-1">{g}</ul></div></div>'
        f'<div class="card bg-base-100 border border-base-300 min-w-0"><div class="card-body p-4 gap-1"><h4 class="font-semibold text-error">Leaves out</h4>'
        f'<ul class="list-disc pl-5 text-sm space-y-1">{l}</ul></div></div></div>'
    )


def section(id_, title, badge, intro, figs, good, leaves):
    return (
        f'<section id="{id_}" class="mt-12 min-w-0"><h2 class="text-2xl font-semibold mb-1">{title} {badge}</h2>'
        f'<p class="text-base-content/70 mb-4">{intro}</p><div class="grid grid-cols-1 gap-8">{"".join(figs)}</div>{goodleaves(good, leaves)}</section>'
    )


SEC_A = section(
    "a",
    "Option A: figures only",
    "",
    "The old app's plots, done by columns instead of file names, plus overlay, log and hysteresis. No numbers.",
    [
        fig(
            "a1",
            "Runs screen: four transfer-curve runs selected, the Analyse sheet lists only what fits their columns.",
        ),
        fig(
            "a2",
            "Result view: overlay at V<sub>DS</sub> = 1, 5, 10, 20 V, Linear / Log toggle, exports.",
        ),
        fig(
            "a3",
            "Hysteresis: forward solid, backward dashed, one colour per cycle, arrows for the direction.",
        ),
        fig(
            "a4",
            "Gate leakage: I<sub>G</sub> of the four runs on one figure (the old app wrote one _IG.png per run).",
        ),
    ],
    [
        "Smallest build: nothing new to store on samples",
        "Covers every plot of the old app, and fixes its joined cycles",
        "Nothing to get wrong: no extraction method to defend",
    ],
    [
        "No V<sub>th</sub>, SS, on/off or mobility: every number is read off the figure",
        "No trends across runs",
        "M9 gets plots only",
    ],
)
SEC_B = section(
    "b",
    "Option B: figures + numbers without geometry",
    "",
    "Adds what the data alone can give: V<sub>th</sub>, g<sub>m</sub>, on/off, SS, ΔV<sub>th</sub>, and I<sub>G</sub> numbers.",
    [
        fig(
            "b1",
            "Threshold result: tangent at max g<sub>m</sub>, subthreshold fit highlighted, g<sub>m</sub> on a right axis, numbers per run below.",
        ),
        fig(
            "b2",
            "Trend across the four runs: V<sub>th</sub> forward and backward, and SS, against V<sub>DS</sub>.",
        ),
        fig(
            "b3",
            "Gate leakage with numbers: max |I<sub>G</sub>| and on-state I<sub>D</sub>/I<sub>G</sub> per run.",
        ),
    ],
    [
        "Quantities a lab asks for first, from the data alone",
        "No geometry to type or to get wrong",
        "Trends over runs show drift and hysteresis at a glance",
    ],
    [
        "No mobility: it needs L, W and C<sub>ox</sub>",
        "V<sub>th</sub> method depends on the regime (tangent in linear, √I<sub>D</sub> in saturation) and must say which it used",
        "More to build and to test than A",
    ],
)
SEC_C = section(
    "c",
    "Option C: figures + FET numbers",
    '<span class="badge badge-primary align-middle">recommended</span>',
    "All of B, plus a Device sheet on the sample (L, W, C<sub>ox</sub>) and field-effect mobility.",
    [
        fig(
            "c1",
            "Device sheet on the sample: L, W, oxide thickness and material give C<sub>ox</sub>, or type C<sub>ox</sub>. Saved with the sample, reused.",
        ),
        fig(
            "c2",
            "Mobility: μ<sub>lin</sub> against V<sub>G</sub>, numbers table adding μ<sub>lin</sub> max and μ<sub>sat</sub>.",
        ),
        fig("c3", "Gate leakage as in B: C includes every B analysis."),
    ],
    [
        "Mobility, the number FET work is quoted by",
        "Geometry entered once per sample, then every analysis uses it",
        "Analyses without geometry still run; only mobility waits",
    ],
    [
        "Largest build: a sample model field, a sheet, units and validation",
        "A wrong L, W or C<sub>ox</sub> gives a wrong μ with no warning",
        "μ is only as good as the V<sub>th</sub> regime choice: out-of-regime values are shown grey",
    ],
)

COMMON = """<ul class="list-disc pl-5 space-y-1 text-sm">
<li>An analysis is a plugin (<code>@analysis</code>), like the experiments.</li>
<li>It declares the columns it needs, by unit and meaning (for example a voltage swept and a current). The app offers it only on runs that have them: no file names.</li>
<li>Pick one run or several on the Runs screen, or press "Analyse" in an open run.</li>
<li>The result is saved as an analysis record in the project: figures as PNG, numbers and plotted data as CSV. It links its runs and opens in the app.</li></ul>"""

PAGE = f"""<!doctype html><html lang="en" data-theme="light"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>M8 Analyses: three options</title>
<link href="https://cdn.jsdelivr.net/npm/daisyui@5" rel="stylesheet"><script src="https://cdn.jsdelivr.net/npm/@tailwindcss/browser@4"></script>
<style>
html,body{{overflow-x:hidden}} img{{max-width:100%}} .frame{{position:relative;width:100%;aspect-ratio:1120/720;overflow:hidden;border:1px solid #d0d5dd;border-radius:12px;background:#fff;box-shadow:0 8px 24px rgba(16,24,40,.10)}}
.frame iframe{{position:absolute;left:0;top:0;width:1120px;height:720px;border:0;transform-origin:0 0}}
td sub,th sub{{font-size:.75em}}
</style></head><body class="bg-base-200 text-base-content"><main class="mx-auto w-full max-w-6xl min-w-0 px-4 py-8">
<h1 class="text-3xl font-bold">M8 Analyses: three options</h1>
<p class="mt-3 max-w-3xl text-base-content/80">The old app computed no numbers. It saved one PNG per run, and chose which figure by the file name. M8 turns this into analyses that work on the columns a run has. The three options differ in how far they go.</p>
<div class="mt-8 min-w-0">{parity()}</div>
<section class="mt-8 min-w-0"><div class="card bg-base-100 border border-base-300"><div class="card-body min-w-0 gap-2"><h2 class="card-title">Common to all three</h2>{COMMON}</div></div></section>
<section class="mt-8 min-w-0"><h2 class="text-2xl font-semibold mb-3">The three options side by side</h2><div class="card bg-base-100 border border-base-300"><div class="card-body p-2 sm:p-4 min-w-0">{summary_table()}</div></div></section>
{SEC_DESIGN}{SEC_A}{SEC_B}{SEC_C}
<p class="mt-12 text-xs text-base-content/60">Numbers in the tables come from a synthetic n-type FET (μ = {GEO["mu_model"]} cm²/Vs, L = {GEO["L_um"]:g} µm, W = {GEO["W_um"]:g} µm, C<sub>ox</sub> = {GEO["Cox_nF_cm2"]} nF/cm², 2 cycles per run), see numbers.json.</p>
</main>
<script>
function fit(){{document.querySelectorAll('.frame').forEach(f=>{{f.firstElementChild.style.transform='scale('+(f.clientWidth/1120)+')'}})}}
new ResizeObserver(fit).observe(document.body);addEventListener('load',fit);fit();
</script></body></html>"""
(D / "options.html").write_text(PAGE)
print("written", len(PAGE) // 1024, "KB")
