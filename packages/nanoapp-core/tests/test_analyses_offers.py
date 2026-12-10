"""M8 4a: which analyses fit some runs, decided from manifests and records alone."""

import importlib.util
import time
from pathlib import Path

import pytest

from nanoapp_core import analyses, errors, samples

_spec = importlib.util.spec_from_file_location(
    "analyses_support", Path(__file__).with_name("analyses_support.py")
)
support = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(support)
block, plugin_of, record_of = (
    support.analysis_block,
    support.plugin_of,
    support.record_of,
)

FET = {"vg": "V", "ids": "A", "elapsed": "s"}


def refs(offers):
    return [o.ref for o in offers]


def offered(tmp_path, blocks, runs, **kwargs):
    plugin = plugin_of(tmp_path, "ana", blocks)
    return analyses.offers([plugin], runs, **kwargs)


# --- units ------------------------------------------------------------------------


@pytest.mark.parametrize(
    "a, b, same",
    [
        ("A", "mA", True),
        ("uA", "µA", True),
        ("nA", "A", True),
        ("V", "A", False),
        ("mV", "V", True),
        ("ohm", "kΩ", True),
        ("", "", True),
        ("", "V", False),
        ("mV/dec", "V/dec", False),  # not a prefix and a base: compared as they stand
        ("mV/dec", "mV/dec", True),
        ("m", "mm", True),
        ("ms", "s", True),
        ("min", "s", False),
    ],
)
def test_units_are_compared_with_their_prefixes_resolved(a, b, same):
    assert analyses.same_unit(a, b) is same


def test_scale_is_the_power_of_ten_between_two_units():
    assert analyses.scale("mA", "A") == -3
    assert analyses.scale("A", "uA") == 6
    assert analyses.scale("V", "V") == 0


# --- fitting ----------------------------------------------------------------------


def test_an_analysis_fits_when_every_needed_column_has_a_unit_in_every_run(tmp_path):
    blocks = [block("ana:vth", "Threshold", {"vg": "V", "ids": "A"})]
    runs = [
        record_of({"vg": "V", "ids": "A"}),
        record_of({"vg": "mV", "ids": "mA"}),  # prefixes resolved
    ]
    (offer,) = offered(tmp_path, blocks, runs)
    assert (
        offer.ref == "ana:ana:vth"
        and offer.plugin == "ana"
        and offer.name == "Threshold"
    )
    assert [(c.name, c.candidates) for c in offer.columns] == [
        ("vg", ("vg",)),
        ("ids", ("ids",)),
    ]


def test_a_run_lacking_a_needed_unit_excludes_the_analysis(tmp_path):
    blocks = [
        block("ana:vth", "Threshold", {"vg": "V", "ids": "A"}),
        block("ana:ig", "Leak", {"vg": "V", "r": "ohm"}),
    ]
    runs = [
        record_of({"vg": "V", "ids": "A", "r": "kΩ"}),
        record_of({"vg": "V", "ids": "A"}),
    ]
    assert refs(offered(tmp_path, blocks, runs)) == ["ana:ana:vth"]
    runs[1] = record_of({"vg": "V", "ids": "A", "r": "ohm"})
    assert refs(offered(tmp_path / "again", blocks, runs)) == [
        "ana:ana:ig",
        "ana:ana:vth",
    ]


def test_the_column_must_have_the_unit_in_every_run_not_just_one(tmp_path):
    blocks = [block("ana:vth", "Threshold", {"vg": "V", "ids": "A"})]
    runs = [record_of({"vg": "V", "ids": "A"}), record_of({"vg": "V", "ids": "V"})]
    assert offered(tmp_path, blocks, runs) == []


def test_an_optional_column_may_be_missing(tmp_path):
    blocks = [block("ana:t", "T", {"vg": "V", "temp": "K"}, optional=("temp",))]
    (offer,) = offered(tmp_path, blocks, [record_of({"vg": "V"})])
    by_name = {c.name: c for c in offer.columns}
    assert by_name["temp"].optional and by_name["temp"].candidates == ()
    assert by_name["temp"].pick is None and by_name["vg"].pick == "vg"
    assert offer.mapping == {"vg": "vg"}


def test_an_optional_column_is_not_pre_picked_by_unit_alone(tmp_path):
    blocks = [block("ana:vth", "Threshold", {"vg": "V", "vds": "V"}, optional=("vds",))]
    (offer,) = offered(tmp_path, blocks, [record_of({"vg": "V", "gate_sweep": "V"})])
    picks = {c.name: c.pick for c in offer.columns}
    assert picks == {"vg": "vg", "vds": None}
    assert offer.mapping == {"vg": "vg"}


def test_run_counts_are_bounds(tmp_path):
    blocks = [
        block("ana:one", "One", {"vg": "V"}, max=1),
        block("ana:two", "Two", {"vg": "V"}, min=2, max=3),
        block("ana:any", "Any", {"vg": "V"}),
    ]

    def got(n):
        runs = [record_of({"vg": "V"}) for _ in range(n)]
        return sorted(refs(offered(tmp_path / str(n), blocks, runs)))

    assert got(1) == ["ana:ana:any", "ana:ana:one"]
    assert got(2) == ["ana:ana:any", "ana:ana:two"]
    assert got(3) == ["ana:ana:any", "ana:ana:two"]
    assert got(4) == ["ana:ana:any"]


def test_no_runs_offer_nothing(tmp_path):
    assert offered(tmp_path, [block("ana:a", "A", {"vg": "V"})], []) == []


def test_runs_may_be_given_as_folders_or_summaries(tmp_path):
    from nanoapp_core.datafolder import DataFolder

    project = tmp_path / "data" / "giulio" / "P"
    path = support.make_run(project, "run-a", support.sweep(), FET)
    blocks = [block("ana:vth", "Threshold", {"vg": "V", "ids": "A"})]
    (summary,) = DataFolder(tmp_path / "data").runs(project)
    assert refs(offered(tmp_path, blocks, [path])) == ["ana:ana:vth"]
    assert refs(offered(tmp_path / "b", blocks, [summary])) == ["ana:ana:vth"]


def test_a_plugin_with_a_problem_offers_nothing(tmp_path):
    plugin = plugin_of(tmp_path, "ana", [block("ana:a", "A", {"vg": "V"})])
    import dataclasses

    broken = dataclasses.replace(plugin, problem="damaged")
    assert analyses.offers([broken], [record_of({"vg": "V"})]) == []


# --- pre-picks --------------------------------------------------------------------


def test_the_pre_pick_is_the_name_then_its_case_then_without_underscores(tmp_path):
    blocks = [block("ana:a", "A", {"vg": "V", "ids": "A", "ig": "A"})]
    columns = {"V_G": "V", "i_ds": "A", "IG": "A", "ig2": "A"}
    (offer,) = offered(tmp_path, blocks, [record_of(columns)])
    assert {c.name: c.pick for c in offer.columns} == {
        "vg": "V_G",
        "ids": "i_ds",
        "ig": "IG",
    }
    exact = {"VG": "V", "vg": "V", "ids": "A", "ig": "A"}
    (offer,) = offered(tmp_path / "b", blocks, [record_of(exact)])
    assert offer.columns[0].pick == "vg"  # the exact name before the other case


def test_the_pre_pick_falls_back_to_the_last_choice_then_the_first_of_the_unit(
    tmp_path,
):
    blocks = [block("ana:a", "A", {"gate": "V", "current": "A"})]
    columns = {"x": "V", "y": "V", "i1": "A", "i2": "A"}
    (offer,) = offered(tmp_path, blocks, [record_of(columns)])
    assert {c.name: c.pick for c in offer.columns} == {"gate": "x", "current": "i1"}
    assert [c.candidates for c in offer.columns] == [("x", "y"), ("i1", "i2")]

    user = tmp_path / "user"
    user.mkdir()
    samples.remember_mapping(
        user, "exp:exp:run", "ana:ana:a", {"gate": "y", "current": "i2"}
    )
    (offer,) = offered(tmp_path / "b", blocks, [record_of(columns)], user_folder=user)
    assert {c.name: c.pick for c in offer.columns} == {"gate": "y", "current": "i2"}
    assert offer.last_used
    # a name match still beats the last choice
    named = {"gate": "V", "y": "V", "current": "A", "i2": "A"}
    (offer,) = offered(tmp_path / "c", blocks, [record_of(named)], user_folder=user)
    assert {c.name: c.pick for c in offer.columns} == {
        "gate": "gate",
        "current": "current",
    }


def test_a_last_choice_that_is_no_candidate_any_more_is_ignored(tmp_path):
    blocks = [block("ana:a", "A", {"gate": "V"})]
    user = tmp_path / "user"
    user.mkdir()
    samples.remember_mapping(user, "exp:exp:run", "ana:ana:a", {"gate": "gone"})
    (offer,) = offered(tmp_path, blocks, [record_of({"x": "V"})], user_folder=user)
    assert offer.columns[0].pick == "x"


# --- order ------------------------------------------------------------------------


def named_blocks(*names):
    return [block(f"ana:{n.lower()}", n, {"vg": "V"}) for n in names]


def test_the_experiments_suggestions_come_first_in_their_order_then_the_rest_by_name(
    tmp_path,
):
    ana = plugin_of(tmp_path, "ana", named_blocks("Delta", "Alpha", "Beta", "Gamma"))
    exp = plugin_of(
        tmp_path,
        "exp",
        [
            support.experiment_block(
                "exp:run", "Run", ("ana:ana:gamma", "ana:ana:alpha")
            )
        ],
    )
    found = analyses.offers([exp, ana], [record_of({"vg": "V"})])
    assert [o.name for o in found] == ["Gamma", "Alpha", "Beta", "Delta"]
    assert [o.suggested for o in found] == [True, True, False, False]


def test_a_suggestion_names_the_analysis_whatever_language_its_name_is_in(tmp_path):
    ana = plugin_of(
        tmp_path,
        "ana",
        [
            block("ana:a", "Alpha", {"vg": "V"}),
            block("ana:t", {"en": "Threshold", "it": "Soglia"}, {"vg": "V"}),
        ],
    )
    exp = plugin_of(
        tmp_path, "exp", [support.experiment_block("exp:run", "Run", ("ana:ana:t",))]
    )
    found = analyses.offers([exp, ana], [record_of({"vg": "V"})])
    assert [o.ref for o in found] == ["ana:ana:t", "ana:ana:a"]


def test_the_last_used_follow_the_suggestions_up_to_three_in_all(tmp_path):
    ana = plugin_of(
        tmp_path, "ana", named_blocks("Alpha", "Bravo", "Charlie", "Delta", "Echo")
    )
    exp = plugin_of(
        tmp_path, "exp", [support.experiment_block("exp:run", "Run", ("ana:ana:echo",))]
    )
    user = tmp_path / "user"
    user.mkdir()
    for ref in (
        "ana:ana:delta",
        "ana:ana:alpha",
        "ana:ana:charlie",
    ):  # charlie the latest
        samples.remember_mapping(user, "exp:exp:run", ref, {"vg": "vg"})
    found = analyses.offers([exp, ana], [record_of({"vg": "V"})], user_folder=user)
    assert [o.name for o in found] == ["Echo", "Charlie", "Alpha", "Bravo", "Delta"]
    assert [o.last_used for o in found] == [False, True, True, False, False]


def test_last_used_of_another_experiment_does_not_count(tmp_path):
    ana = plugin_of(tmp_path, "ana", named_blocks("Alpha", "Bravo"))
    user = tmp_path / "user"
    user.mkdir()
    samples.remember_mapping(user, "other:other:run", "ana:ana:bravo", {"vg": "vg"})
    found = analyses.offers([ana], [record_of({"vg": "V"})], user_folder=user)
    assert [o.name for o in found] == ["Alpha", "Bravo"]


def test_runs_of_two_experiments_have_no_suggestions(tmp_path):
    ana = plugin_of(tmp_path, "ana", named_blocks("Alpha", "Bravo"))
    exp = plugin_of(
        tmp_path,
        "exp",
        [support.experiment_block("exp:run", "Run", ("ana:ana:bravo",))],
    )
    runs = [
        record_of({"vg": "V"}),
        record_of({"vg": "V"}, experiment=("other", "other:run")),
    ]
    assert [o.name for o in analyses.offers([exp, ana], runs)] == ["Alpha", "Bravo"]


# --- speed ------------------------------------------------------------------------


def test_300_analyses_for_10_runs_are_matched_in_under_50_ms(tmp_path):
    blocks = [
        block(
            f"ana:f{n}",
            {"en": f"Analysis {n}", "it": f"Analisi {n}"},
            {"vg": "V", "ids": "A", "vds": "V"},
            optional=("vds",),
        )
        for n in range(300)
    ]
    plugin = plugin_of(tmp_path, "ana", blocks)
    runs = [
        record_of({"vg": "V", "ids": "mA", "vds": "V", "elapsed": "s"})
        for _ in range(10)
    ]
    analyses.offers([plugin], runs)  # warm: units split once
    best = min(_timed(lambda: analyses.offers([plugin], runs)) for _ in range(5))
    assert len(analyses.offers([plugin], runs)) == 300
    assert best < 0.05, f"{best * 1000:.1f} ms"


# CPU time, not wall time: the bound is the work's cost, and a busy machine that
# deschedules the process must not count as the work being slow.
def _timed(call) -> float:
    start = time.process_time()
    call()
    return time.process_time() - start


# --- what does not fit ------------------------------------------------------------


def test_unfit_names_each_analysis_left_out_and_what_the_runs_lack(tmp_path):
    blocks = [
        block("a:fits", "Fits", {"vg": "V"}),
        block("a:needs_vds", "Needs VDS", {"vg": "V", "r": "ohm"}),
        block("a:pairs", "Pairs", {"vg": "V"}, min=2),
        block("a:single", "Single", {"vg": "V"}, max=1),
        block("a:z_power", "Power", {"p": "W"}),
    ]
    plugin = plugin_of(tmp_path, "ana", blocks)
    run = record_of({"vg": "V", "ids": "mA"})
    found = {u.ref: u for u in analyses.unfit([plugin], [run])}
    assert sorted(found) == ["ana:a:needs_vds", "ana:a:pairs", "ana:a:z_power"]
    assert found["ana:a:pairs"].code == "few-runs"
    assert found["ana:a:pairs"].detail == (2,)
    assert found["ana:a:needs_vds"].code == "column"
    assert found["ana:a:needs_vds"].detail == ("r", "ohm")
    assert found["ana:a:z_power"].detail == ("p", "W")
    both = analyses.unfit([plugin], [run, record_of({"vg": "V", "ids": "A"})])
    assert {u.ref: u.code for u in both}["ana:a:single"] == "many-runs"
    assert [u.name for u in analyses.unfit([plugin], [run])] == [
        "Needs VDS",
        "Pairs",
        "Power",
    ]
    assert analyses.unfit([plugin], []) == []


def test_a_run_still_recording_is_not_offered_for_analysis(tmp_path):
    plugin = plugin_of(tmp_path, "ana", [block("ana:a", "A", {"vg": "V"})])
    done = support.record_of({"vg": "V"}, state="done")
    going = support.record_of({"vg": "V"}, state="running", name="Live sweep")
    assert analyses.offers([plugin], [done])
    with pytest.raises(errors.Refused, match="Live sweep.*still being recorded"):
        analyses.offers([plugin], [done, going])
    with pytest.raises(errors.Refused, match="still being recorded"):
        analyses.offer_for([plugin], "ana", [going])
