"""M9.2 D1 (R1-R4, R8, U9, U10): the pulses form: its fields, checks, plan and summary."""

import io

import pytest
from support import confirm, csv, fields, notes, pick, plan, problems, rows

from pulses.form import pulses

SEMICOLON = "V_g;ids;t\n0,5;1;1\n1,5;2;2\n"


def test_fields_by_format():
    found = fields(csv(SEMICOLON))
    assert found["column"]["value"] == "V_g" and found["column"]["choices"] == [
        "V_g",
        "ids",
        "t",
    ]
    assert found["header"]["value"] is True and found["header"]["shown"]
    assert found["delimiter"]["value"] == "semicolon" and found["delimiter"]["shown"]
    assert found["decimal"]["value"] == "," and found["decimal"]["shown"]
    # a Parquet file has a column and no CSV fields
    pa = pytest.importorskip("pyarrow")
    import pyarrow.parquet as parquet

    out = io.BytesIO()
    parquet.write_table(pa.table({"vg": [0.0, 1.0], "ids": [1.0, 2.0]}), out)
    other = fields({"name": "p.parquet", "data": out.getvalue()})
    assert other["column"] == {"choices": ["vg", "ids"], "value": "vg", "shown": True}
    assert not any(other[name]["shown"] for name in ("header", "delimiter", "decimal"))
    # the drain asks for the drain's column; an own choice is kept when not new
    both = csv("vg,vds\n1,2\n3,4\n")
    assert fields(both, pulsed="drain")["column"]["value"] == "vds"
    assert fields(both, new=False, column="vg")["column"]["value"] is None


def test_levels_beyond_limit_name_the_row():
    values = [0.0] * 11 + [70.0, 0.0]
    found = problems(rows(*values), gate=pick("k:a", max_voltage=60.0))
    assert found == {"file": "Row 12, 70 V: beyond the gate's largest voltage, 60 V"}
    assert problems(rows(*values)) == {}  # no limit sent: 200 V
    assert "200 V" in problems(rows(0, 250))["file"]
    # the drain pulsed: its own limits
    both = problems(rows(0, 70), pulsed="drain", drain=pick("k:b", max_voltage=60.0))
    assert "the drain's largest voltage, 60 V" in both["file"]
    # the other channel's level names its field
    other = problems(other_value=70.0, drain=pick("k:b", max_voltage=60.0))
    assert other["other_value"] == "70 V: beyond the drain's largest voltage, 60 V"


def test_direct_edge_beyond():
    gate = pick("k:a", max_edge=1.0)
    found = problems(rows(0, 0.5, 10.5, 10), edges="direct", gate=gate)
    assert found == {
        "edges": "Row 2 to 3 jumps 10 V; the gate allows direct edges up to 1 V"
    }
    # the run walks back to 0 V itself: the last level is not checked against the edge
    assert problems(rows(0, 0.5, 1.2), edges="direct", gate=gate) == {}
    # the first row is always walked; a jump within the limit passes; ramped never asks
    steps = rows(3, 2.5, 2, 1.5, 1, 0.5, 0)
    assert problems(steps, edges="direct", gate=gate) == {}
    assert problems(rows(0, 50), gate=gate) == {}


def test_no_direct_edges():
    found = problems(rows(0, 1), edges="direct")
    assert found == {
        "edges": "The gate has no direct edges: set one on the Instruments page"
    }
    assert problems(rows(0, 1), edges="ramped") == {}
    assert (
        "The drain has no direct edges"
        in problems(rows(0, 1), pulsed="drain", edges="direct")["edges"]
    )


def test_sweep_needs_two_ends():
    swept = {"other_use": "swept", "other_start": 0.1, "other_points": 3}
    found = problems(**swept, other_stop=0.1)
    assert found == {"other_stop": "A sweep needs two different ends"}
    assert problems(**swept, other_stop=0.2) == {}
    assert "other_value" not in problems(**swept, other_stop=0.2)


def test_waits_bounds():
    for name in ("wait", "other_wait"):
        assert name in problems(**{name: -0.1})
        assert name in problems(**{name: 86_400.5})
        assert problems(**{name: 0.0}) == {} and problems(**{name: 86_400.0}) == {}
    assert "other_points" in problems(other_use="swept", other_points=1)
    assert "other_points" in problems(other_use="swept", other_points=100_001)


def test_same_channel_refused():
    found = problems(gate=pick("k:a"), drain=pick("k:a"))
    assert list(found) == ["drain"]
    assert "k:a" in found["drain"] and "gate" in found["drain"]
    assert problems(gate=pick("k:a"), drain=pick("k:b")) == {}


def test_plan_points_and_time():
    planned = plan(
        file=rows(0, 1, 0),
        other_use="swept",
        other_start=0.0,
        other_stop=0.2,
        other_points=3,
        wait=0.4,
        other_wait=0.5,
    )
    assert planned["points"] == 9
    assert planned["rows"] == 3
    assert planned["seconds"] == pytest.approx(9 * 0.4 + 3 * 0.5)
    assert planned["levels"]["gate"] == [0, 1, 0] * 3
    assert planned["levels"]["drain"] == [0.0] * 3 + [0.1] * 3 + [0.2] * 3
    # a long file and many repeats are thinned, never built whole
    big = rows(*range(1000))
    thin = plan(file=big, other_use="swept", other_stop=1.0, other_points=100_000)
    assert thin["points"] == 100_000_000
    assert len(thin["levels"]["gate"]) <= 20_000
    # the walk is counted when the channel's steps are known
    walked = plan(
        file=rows(0, 2),
        gate=pick("k:a", max_step=1.0, step_delay=0.1),
        drain=pick("k:b"),
        wait=0.0,
        other_wait=0.0,
    )
    assert walked["seconds"] == pytest.approx(0.2 + 0.2)  # 0 to 2 V, then 2 V to 0


def test_the_preview_is_a_note_under_the_file_field_in_both_languages():
    found = notes(csv(SEMICOLON))
    assert list(found) == ["file"]
    assert found["file"]["en"].startswith("Read as a CSV: semicolons, decimal commas")
    assert "V_g" in found["file"]["en"] and "2 values" in found["file"]["en"]
    assert found["file"]["it"] != found["file"]["en"] and "V_g" in found["file"]["it"]
    # a column the person picked is the one described
    assert (
        "ids"
        in notes(
            csv(SEMICOLON), new=False, column="ids", delimiter="semicolon", decimal=","
        )["file"]["en"]
    )
    # the confirmation keeps its own copy (R8)
    assert any("Read as a CSV" in line for line in confirm(file=csv(SEMICOLON)))


def test_the_file_field_is_called_pulse_file():
    label = {p.name: p.label for p in pulses.__nanoapp__.spec.parameters}["file"]
    assert label == {"en": "Pulse file", "it": "File degli impulsi"}


def test_confirm_lists_r8():
    lines = confirm(
        file=csv("V_g;ids\n0,5;1\n-5;2\n10;3\n"),
        edges="direct",
        gate=pick("k:a", "Keithley 2612", True, max_edge=20.0, current_limit=1e-6),
        drain=pick("k:b", "Keithley 2612", False, current_limit=1e-6),
        other_use="swept",
        other_start=0.0,
        other_stop=0.01,
        other_points=3,
    )
    text = "\n".join(lines)
    assert "pulses.csv" in text and "V_g" in text
    assert "3 values" in text and "−5 to 10 V" in text
    assert "largest jump 15 V (the gate allows 20 V)" in text
    assert "3 values, 0 to 0.01 V" in text  # the drain, swept
    assert "9 points" in text and "wait 0.4 s" in text
    assert "Wait after a change: 0.4 s" in text
    assert "Gate: k:a (Keithley 2612), current limit 1 µA" in text
    assert "Drain: k:b (Keithley 2612), current limit 1 µA" in text
    assert (
        "Stop a run if this output switches off: on for the gate, off for the drain"
        in text
    )
    assert lines[-1] == (
        "Both outputs are switched on, and walked to 0 V at the end, on Stop and on an error"
    )
    # ramped: no jump; fixed: one value
    again = "\n".join(confirm(file=rows(0, 1), other_value=0.1))
    assert "largest jump" not in again and "V_ds: 0.1 V" in again


def test_confirm_names_the_model_and_the_check_in_both_languages():
    from support import DECL, form

    from nanoapp_sdk.declare.form import run_confirm

    gate = pick("k:a", "Keithley 2612", True, current_limit=1e-6)
    lines = run_confirm(DECL, form(gate=gate, drain=pick("k:b", "Keithley 2612")))
    it = "\n".join(line["it"] for line in lines)
    assert "Gate: k:a (Keithley 2612), limite di corrente 1 µA" in it
    assert "Ferma la misura: attivo per il gate, non disponibile per il drain" in it
    # a driver without the switch, or an unknown model, says less and is not an error
    bare = "\n".join(confirm(gate=pick("k:a"), drain=pick("k:b")))
    assert "Gate: k:a" in bare and "(" not in bare.split("Gate:")[1].split("\n")[0]
    assert "switches off" not in bare
    # the user reads the channel as the Connections card names it, not its id
    named = "\n".join(
        confirm(
            gate=pick("k:a", "Keithley 2612", named="smu1 · a — back gate"),
            drain=pick("k:b"),
        )
    )
    assert "Gate: smu1 · a — back gate (Keithley 2612)" in named
    assert "k:a" not in named


def test_every_heading_and_the_italian():
    spec = pulses.__nanoapp__.spec
    assert [r.name for r in spec.roles] == ["gate", "drain"]
    headings = {
        p.heading["en"] if isinstance(p.heading, dict) else p.heading
        for p in spec.parameters
    }
    assert headings == {"Pulses", "Pulse file", "Other channel"}
    assert spec.check and spec.plan and spec.confirm


def test_every_sentence_has_its_italian():
    from pulses.table import _words

    words = _words()
    assert set(words["en"]) == set(words["it"])


def test_an_empty_parquet_column_is_a_problem_and_a_plan_of_nothing():
    pa = pytest.importorskip("pyarrow")
    import pyarrow.parquet as parquet

    out = io.BytesIO()
    parquet.write_table(pa.table({"vg": pa.array([], pa.float64())}), out)
    file = {"name": "empty.parquet", "data": out.getvalue()}
    assert "column vg has no values" in problems(file)["file"]
    assert plan(file=file)["points"] is None


def test_a_file_is_read_once_for_all_the_hooks_of_a_form_change(monkeypatch):
    from pulses import checks

    reads = []
    real = checks.read_table
    monkeypatch.setattr(
        checks, "read_table", lambda *a, **k: reads.append(a) or real(*a, **k)
    )
    checks._TABLES.clear()
    file = csv("t;vg;ids\n0;0,5;1\n1;1,5;2\n")
    found = fields(file)
    applied = {
        "column": found["column"]["value"],
        "header": found["header"]["value"],
        "delimiter": found["delimiter"]["value"],
        "decimal": found["decimal"]["value"],
    }
    problems(file, **applied)
    fields(file, new=False, **applied)
    plan(file=file, **applied)
    confirm(file=file, **applied)
    assert len(reads) == 1


def test_only_two_tables_are_kept(monkeypatch):
    from pulses import checks

    checks._TABLES.clear()
    for n in range(4):
        fields(rows(n, n + 1))
    kept = {id(t) for t in checks._TABLES.values()}
    assert len(kept) == checks.KEPT == 2


def test_a_file_just_under_10_mb_is_read_well_inside_the_hook_limit():
    import time

    from nanoapp_sdk.transport.run_dispatch import CHECK_LIMIT

    n = 1_350_000
    body = "".join(f"{(i % 2001 - 1000) / 200:.4f}\n" for i in range(n))
    file = csv("vg\n" + body)
    assert 9 * 2**20 < len(file["data"]) < 10 * 2**20
    start = time.perf_counter()
    found = fields(file)
    read = time.perf_counter()
    applied = {k: v["value"] for k, v in found.items()}
    assert problems(file, **applied) == {}
    # each hook has the SDK's limit of its own; half of it is left for a slow lab PC
    assert read - start < CHECK_LIMIT / 2
    assert time.perf_counter() - read < CHECK_LIMIT / 2


@pytest.mark.parametrize(
    "text",
    ["vg\r1\r2\r", "vg\n" + "1" * 200_000 + "\n"],
    ids=["cr-only", "field-over-128-kb"],
)
def test_a_file_the_csv_module_cannot_read_is_refused_in_both_languages(text):
    assert problems(csv(text))["file"] == "pulses.csv cannot be read as CSV"
    from nanoapp_sdk import File
    from pulses.table import TableError, read_table

    with pytest.raises(TableError) as refused:
        read_table(File("pulses.csv", text.encode()))
    assert refused.value.say("it") == "pulses.csv non si legge come CSV"
