"""The live bench's kept channels, after the M6.4 review: a list subset, not-safe before
kept, renames, zero, the kept blocker by picks, kinds with a zero of their own, the lock."""

import dataclasses
import importlib.util
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from nanoapp_core import bench, errors, experiments, plugins
from nanoapp_core import live as live_module
from nanoapp_core.errors import BenchRefused
from nanoapp_core.runstate import RunResult, RunState

HERE = Path(__file__).resolve().parent


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


rig = _load("fix3_live_kept_rig", HERE / "kept_rig.py")
roles_rig = _load("fix3_live_roles_rig", HERE / "test_roles_run.py")
make_rig, token, run = rig.make_rig, rig.token, rig.run
until, exp, BOTH, filemeter = rig.until, rig.exp, rig.BOTH, rig.filemeter


def kept_gate(make_rig, tmp_path, run, level=0.5):
    """A bench gate (m:a) kept at `level` by a finished run."""
    bench_ = rig.two_rig(make_rig, tmp_path)
    out = run(bench_, BOTH, exp("keeps_gate"), {"level": level})
    assert bench_.role("gate").kept == (level, "V")
    return bench_, out


def result(kept, *, safe=True):
    return RunResult(
        run="r1",
        state=RunState.DONE,
        error=None,
        error_detail=None,
        safe=safe,
        not_safe=(),
        kept=kept,
    )


def finish(rig_, loan, outcome):
    loan.give_back(outcome)
    until(lambda: not rig_.view().lent, "the loan to end")


# a list of three channels on the sim lock-in, and its keep-only reference


def lock_rig(make_rig):
    roles = bench.ProjectBench(
        {
            "lockin": bench.ProjectRole("lockin1:ref", {"max_frequency": 1000.0}),
            "sources": bench.ProjectRole(
                channels=tuple(
                    bench.ProjectChannel(f"lockin1:aux{n}", roles_rig.LIMITS)
                    for n in (1, 2, 3)
                )
            ),
        }
    )
    bench_ = make_rig(
        instruments=[roles_rig.lockin()],
        roles=roles,
        simulated=True,
        plugins_=roles_rig.found(
            roles_rig.HERE / "plugins",
            roles_rig.REAL_PLUGINS,
            only=("lockin-sweep", "sim-lock-in"),
        ),
    ).open()
    bench_.connected("lockin1")
    # The state turns "connected" a moment before the connect operation is counted out,
    # and a lend meanwhile is refused "busy": wait for it to end (slow on Windows).
    agent = bench_.live._agents["lockin1"]

    def settled():
        with bench_.live._lock:
            return not agent.ops

    until(settled, "the connect to end")
    return bench_


def sweep_entry():
    found = plugins.find([roles_rig.HERE / "plugins", roles_rig.REAL_PLUGINS])
    (item,) = [
        e
        for p in found
        if p.name == "lockin-sweep"
        for e in p.entries
        if e.kind == "experiment"
    ]
    return item


def kept_codes(view, entry, **kwargs):
    found = experiments.blockers(entry, view, prepared=lambda _: True, **kwargs)
    return [b for b in found if b.code == "kept"]


def pick(channel):
    return SimpleNamespace(channel=channel)


# 1: the run's binding names are not the bench's


@pytest.mark.parametrize(
    "asked", [["sources[2]", "sources[0]"], ["sources[0]", "sources[2]"]]
)
def test_a_list_subset_holds_the_channel_the_run_meant(make_rig, asked):
    bench_ = lock_rig(make_rig)
    loan = bench_.live.lend(asked)
    # the run numbers its own list from zero, in the order the loan was composed
    run_name = f"sources[{asked.index('sources[2]')}]"
    finish(bench_, loan, result({run_name: {"value": 0.7, "unit": "V"}}))
    (kept,) = bench_.live.kept()
    assert (kept.instrument, kept.channel, kept.value, kept.unit) == (
        "lockin1",
        "aux3",
        0.7,
        "V",
    )
    assert kept.role == "sources[2]"
    views = {r.name: r for r in bench_.view().roles}
    assert views["sources[2]"].kept == (0.7, "V") and views["sources[2]"].output == 0.7
    assert views["sources[0]"].kept is None and views["sources[0]"].output != 0.7
    assert views["sources[1]"].kept is None
    assert not views["sources[2]"].keep_only


def test_a_single_role_still_holds_by_its_own_name(make_rig):
    bench_ = lock_rig(make_rig)
    loan = bench_.live.lend(["sources[1]"])
    finish(bench_, loan, result({"sources[0]": {"value": 0.3, "unit": "V"}}))
    (kept,) = bench_.live.kept()
    assert kept.channel == "aux2" and kept.role == "sources[1]"
    assert bench_.role("sources[1]").kept == (0.3, "V")


# 2: not safe beats kept


def test_a_reclaimed_loan_that_took_a_kept_channel_cannot_take_it_again(
    make_rig, tmp_path, run
):
    bench_, _ = kept_gate(make_rig, tmp_path, run)
    loan = bench_.live.lend(["gate"])  # takes the kept gate over
    assert loan.kept == {"m:a": (0.5, "V")}
    assert bench_.live.reclaim("owner died")
    assert [n.role for n in bench_.view().zero.not_safe] == ["gate"]
    with pytest.raises(BenchRefused) as caught:
        bench_.live.lend(["gate"])
    assert caught.value.code == "output-not-zero"
    assert not bench_.view().lent


def test_a_refused_start_that_left_a_kept_channel_unknown_is_not_taken_over(
    make_rig, tmp_path, run
):
    bench_, _ = kept_gate(make_rig, tmp_path, run)
    loan = bench_.live.lend(["gate"])
    loan.give_back(None, not_safe_unknown=("m",))
    until(lambda: not bench_.view().lent, "the loan to end")
    assert [n.role for n in bench_.view().zero.not_safe] == ["gate"]
    with pytest.raises(BenchRefused) as caught:
        bench_.live.lend(["gate"])
    assert caught.value.code == "output-not-zero"


# 3: a rename follows the kept channel


def test_renaming_the_instrument_keeps_the_channel_kept(make_rig, tmp_path, run):
    bench_, out = kept_gate(make_rig, tmp_path, run)
    bench_.live.rename_instrument("m", "mm")
    bench_.wait_until(
        lambda v: (bench_.role("gate").channel or "").startswith("mm"),
        what="the rename",
    )
    assert bench_.role("gate").kept == (0.5, "V")
    (kept,) = bench_.live.kept()
    assert (kept.instrument, kept.channel, kept.value) == ("mm", "a", 0.5)
    assert kept.run == out.result.run
    found = experiments.offers(
        [rig.support.PLUGINS], bench_.view(), prepared=lambda _: True
    )
    (offer,) = [o for o in found if o.ref == exp("uses_drain")]
    assert errors.Blocker("kept", ("gate", "mm:a", 0.5, "V")) in offer.blockers


# 4: stopping a channel that is kept at zero


def test_stop_clears_a_hold_at_exactly_zero(make_rig, tmp_path, run):
    bench_, _ = kept_gate(make_rig, tmp_path, run, level=0.0)
    assert bench_.role("gate").output == 0.0
    bench_.live.stop("gate")
    assert bench_.role("gate").kept is None and bench_.live.kept() == []
    loan = bench_.live.lend(["drain"])  # nothing kept any more: not refused
    loan.give_back(None)
    until(lambda: not bench_.view().lent, "the loan to end")


def test_a_hold_whose_value_is_not_known_is_kept_as_such(make_rig):
    bench_ = lock_rig(make_rig)
    loan = bench_.live.lend(["sources[0]"])
    finish(bench_, loan, result({"sources[0]": {"value": None, "unit": "V"}}))
    assert bench_.role("sources[0]").kept == (None, "V")


# 5: the kept blocker follows the request's picks


def test_a_kept_channel_the_request_leaves_out_blocks_by_role_and_channel(make_rig):
    bench_ = lock_rig(make_rig)
    loan = bench_.live.lend(["sources[2]"])
    finish(bench_, loan, result({"sources[0]": {"value": 0.7, "unit": "V"}}))
    entry, view = sweep_entry(), bench_.view()
    left_out = {"sources": (pick("lockin1:aux1"),)}
    (blocker,) = kept_codes(view, entry, roles=left_out)
    assert blocker.detail == ("sources[2]", "lockin1:aux3", 0.7, "V")
    both = {"sources": (pick("lockin1:aux1"), pick("lockin1:aux3"))}
    assert kept_codes(view, entry, roles=both) == []
    assert kept_codes(view, entry, roles=None) == []  # today's default: every channel
    assert kept_codes(view, entry) == []
    assert kept_codes(view, entry, roles={"lockin": pick("lockin1:ref")}) == []
    assert kept_codes(view, entry, roles={"sources": pick("lockin1:aux3")}) == []


def test_a_single_kept_role_the_request_leaves_out_still_blocks(
    make_rig, tmp_path, run
):
    bench_, _ = kept_gate(make_rig, tmp_path, run)
    found = experiments.offers(
        [rig.support.PLUGINS], bench_.view(), prepared=lambda _: True
    )
    (offer,) = [o for o in found if o.ref == exp("uses_drain")]
    assert [b.detail for b in offer.blockers if b.code == "kept"] == [
        ("gate", "m:a", 0.5, "V")
    ]


# 6: a kind with a zero of its own


def test_zero_walks_to_the_kinds_own_zero(make_rig, tmp_path, monkeypatch):
    real_declares = live_module.LiveBench._declares

    def declares(self, entry):
        found = real_declares(self, entry)
        if found is None:
            return None
        kinds = tuple(dataclasses.replace(k, zero=0.25) for k in found.kinds)
        return dataclasses.replace(found, kinds=kinds)

    monkeypatch.setattr(live_module.LiveBench, "_declares", declares)
    real_kind = live_module.LiveBench._kind_declared
    monkeypatch.setattr(
        live_module.LiveBench,
        "_kind_declared",
        lambda self, name: dataclasses.replace(real_kind(self, name), zero=0.25),
    )
    bench_ = rig.two_rig(make_rig, tmp_path)
    assert bench_.role("gate").zero == 0.25
    bench_.live.set("gate", "1.0")
    bench_.wait_until(lambda v: bench_.role("gate").output == 1.0, what="the set")
    bench_.live.zero()
    bench_.wait_until(
        lambda v: v.zero.state == "idle" and bench_.role("gate").output == 0.25,
        what="the zero to end",
    )
    assert bench_.view().zero.not_safe == ()
    assert bench_.role("gate").zero == 0.25


def test_an_unknown_role_or_binding_has_no_zero(make_rig):
    bench_ = lock_rig(make_rig)
    assert bench_.role("lockin").zero == 0.0
    with pytest.raises(BenchRefused):
        bench_.live._zero_of("nothing")
    with pytest.raises(KeyError):
        bench_.live._zero_of("nothing", "NoSuchKind")


# 7: the model is read under its lock


@pytest.mark.parametrize("read", ["_kept_for", "_kind_for"])
def test_reading_the_model_waits_for_its_lock(make_rig, read):
    bench_ = lock_rig(make_rig)
    live = bench_.live
    taken, release, done = threading.Event(), threading.Event(), threading.Event()

    def hold():
        with live._lock:
            taken.set()
            release.wait(10)

    def reader():
        getattr(live, read)("lockin")
        done.set()

    holder = threading.Thread(target=hold)
    holder.start()
    assert taken.wait(10)
    thread = threading.Thread(target=reader)
    thread.start()
    assert not done.wait(0.3)  # waits for the lock
    release.set()
    assert done.wait(10)
    holder.join(10)
    thread.join(10)


# 8: a kind that only holds


def test_a_keep_only_channel_is_kept_for_display_and_blocks_nothing(make_rig):
    bench_ = lock_rig(make_rig)
    loan = bench_.live.lend(["lockin", "sources[0]"])
    finish(bench_, loan, result({"lockin": {"value": 1000.0, "unit": "Hz"}}))
    lockin = bench_.role("lockin")
    assert lockin.kept == (1000.0, "Hz") and lockin.keep_only
    assert bench_.live.kept() == []  # the quit question never lists it
    entry, view = sweep_entry(), bench_.view()
    assert kept_codes(view, entry, roles={"lockin": None}) == []  # left out: no blocker
    loan = bench_.live.lend(["sources[0]"])  # a later start not using it: not refused
    loan.give_back(None)
    until(lambda: not bench_.view().lent, "the loan to end")
    assert bench_.role("lockin").kept == (1000.0, "Hz")


@pytest.mark.parametrize(
    "safed, gate_kept", [(("m",), None), (("n",), (0.5, "V")), ((), (0.5, "V"))]
)
def test_a_never_started_result_changes_only_the_roles_of_the_instruments_it_made_safe(
    make_rig, tmp_path, run, safed, gate_kept
):
    bench_, _ = kept_gate(make_rig, tmp_path, run)
    loan = bench_.live.lend(["gate", "drain"])
    outcome = dataclasses.replace(result({}), started=False, safed=safed)
    finish(bench_, loan, outcome)
    assert bench_.role("gate").kept == gate_kept


def test_a_run_not_safe_for_one_instrument_still_holds_the_channels_of_another(
    make_rig, tmp_path
):
    bench_ = rig.two_rig(make_rig, tmp_path)
    loan = bench_.live.lend(["gate", "drain"])
    outcome = dataclasses.replace(
        result({"gate": {"value": 0.5, "unit": "V"}}, safe=False),
        not_safe=("n: the output was left up",),
    )
    finish(bench_, loan, outcome)
    assert [(h.instrument, h.channel) for h in bench_.live.kept()] == [("m", "a")]
    assert bench_.role("gate").kept == (0.5, "V")
    assert [n.role for n in bench_.view().zero.not_safe] == ["drain"]
