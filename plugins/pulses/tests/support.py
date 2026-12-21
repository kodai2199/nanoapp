"""What the form tests share: picks and files as plain data, and the form's hooks run on them."""

from nanoapp_sdk.declare.form import (
    build_form,
    collect_form,
    run_check,
    run_confirm,
    run_file_fields,
    run_plan,
)

from pulses.form import pulses

DECL = pulses.__nanoapp__


def pick(channel="k:a", model=None, check=None, named=None, **limits):
    """A picked channel as the core sends it: ``check`` is the output-check switch (None: none)."""
    switches = {}
    if check is not None:
        label = {
            "en": "Stop a run if this output switches off",
            "it": "Ferma la misura",
        }
        switches["output_check"] = {"label": label, "on": check}
    return {
        "channel": channel,
        "kind": "SourceMeter",
        "settings": {},
        "limits": limits,
        "model": model,
        "label": named,
        "switches": switches,
    }


def csv(text, name="pulses.csv"):
    return {"name": name, "data": text.encode()}


def rows(*values):
    return csv("vg\n" + "\n".join(f"{v:g}" for v in values) + "\n")


def form(file=None, gate=None, drain=None, **params):
    values = {"file": file or rows(0, 1, 0), **params}
    roles = {"gate": gate or pick("k:a"), "drain": drain or pick("k:b")}
    return build_form(DECL, values, roles)


def say(message):
    return message["en"] if isinstance(message, dict) else message


def problems(file=None, gate=None, drain=None, **params):
    """What the page shows red, by field: Param's refusals, else the check's."""
    values = {"file": file or rows(0, 1, 0), **params}
    roles = {"gate": gate or pick("k:a"), "drain": drain or pick("k:b")}
    found, refused = collect_form(DECL, values, roles)
    if refused:
        return {p["field"]: p["message"] for p in refused}
    return {p["field"]: say(p["message"]) for p in run_check(DECL, found)}


def fields(file, new=True, **params):
    return run_file_fields(DECL, form(file, **params), new, "file")["fields"]


def notes(file, new=True, **params):
    return run_file_fields(DECL, form(file, **params), new, "file")["notes"]


def plan(**kw):
    return run_plan(DECL, form(**kw))


def confirm(**kw):
    return [say(line) for line in run_confirm(DECL, form(**kw))]
