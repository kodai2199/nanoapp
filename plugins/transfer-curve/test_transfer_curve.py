from nanoapp_sdk import testing
from transfer_curve import transfer_curve


def test_the_sweep_covers_the_range():
    result = testing.run(transfer_curve, params={"step": 1.0})
    assert result.state == "done"
    assert len(result.points) == 41
    assert result.points[0]["vg"] == -20.0
    assert result.points[-1]["vg"] == 20.0


def test_stop_leaves_both_outputs_at_zero():
    smu = testing.SimSourceMeter()
    result = testing.run(
        transfer_curve,
        roles={"gate": (smu, "a"), "drain": (smu, "b")},
        stop_after=5,
    )
    assert result.state == "aborted"
    assert smu.voltages == {"a": 0.0, "b": 0.0, "c": 0.0}


def test_the_manifest_matches_the_code():
    testing.check_plugin()


def test_the_form_and_the_columns_are_labelled_in_english_and_italian():
    spec = transfer_curve.__nanoapp__
    assert spec.name == {"en": "Transfer curve", "it": "Curva di trasferimento"}
    labels = {p["name"]: p["label"] for p in spec.parameters}
    assert labels["vg_start"] == {"en": "Gate from", "it": "Gate da"}
    assert labels["settle"]["it"] == "Tempo di assestamento"
    assert set(spec.column_labels) == {"vg", "vds", "ids"}
