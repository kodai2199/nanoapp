"""What the form tests share: picks as plain data, and the form's hooks run on them."""

from nanoapp_sdk.declare.form import (
    build_form,
    collect_form,
    run_check,
    run_confirm,
    run_plan,
)

from lock_in.form import LockinMeasurement

DECL = LockinMeasurement.__nanoapp__


def pick(channel, kind, **settings):
    return {"channel": channel, "kind": kind, "settings": settings}


def lockin(channel="sr:ref", **settings):
    return pick(channel, "LockIn", **settings)


def sine(**settings):
    return pick("sr:sine", "SineOutput", **settings)


def aux(n=1, instrument="sr", **settings):
    return pick(f"{instrument}:aux{n}", "DCSource", **settings)


def keithley(channel="k:a", **settings):
    return pick(channel, "SourceMeter", **settings)


def meter(channel="k:b", **settings):
    return pick(channel, "DCMeter", **settings)


def aux_in(n=1, **settings):
    return pick(f"sr:in{n}", "Voltmeter", **settings)


def multimeter(**settings):
    return pick("dmm:in", "Multimeter", **settings)


def form(params=None, **roles):
    return build_form(DECL, params, roles)


def problems(params=None, **roles):
    """What the page shows red: the fields Param refuses, then the check's, by field."""
    found, refused = collect_form(DECL, params, roles)
    if refused:
        return {p["field"]: p["message"] for p in refused}
    return {p["field"]: say(p["message"]) for p in run_check(DECL, found)}


def say(message):
    return message["en"] if isinstance(message, dict) else message


def plan(params=None, **roles):
    return run_plan(DECL, form(params, **roles))


def confirm(params=None, **roles):
    return [say(line) for line in run_confirm(DECL, form(params, **roles))]


def sweeping(**more):
    """An aux sweep on Inner, the common start of a 1D sweep."""
    return aux(1, use="inner", start=0.0, stop=1.0, points=5, **more)
