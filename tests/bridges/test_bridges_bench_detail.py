"""The bench bridge: what goes with the code of a refused limit or value (for the screen's words)."""

from nanoapp_core.errors import Refused

from tests.bridges_support import FakeFactory, Set
from tests.bridges.test_bridges_bench_actions import with_view
from nanoapp_sdk.problem import Problem

pytest_plugins = ("tests.bridges_support",)


def limit_error(bench, name: str) -> dict:
    gate = next(r for r in bench.roles if r["name"] == "gate")
    return next(item for item in gate["limits"] if item["name"] == name)["error"]


def test_a_refused_limit_keeps_its_problem_until_it_is_accepted(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    live = with_view(bench_set, fake_live)
    bench = bench_set.bench
    assert limit_error(bench, "max_step") == {}
    live.refuse["set_limit"] = Refused(Problem("invalid", {"reason": "negative"}))
    bench.setLimit("gate", "max_step", "-1")
    assert limit_error(bench, "max_step")["facts"] == {"reason": "negative"}
    assert limit_error(bench, "max_step")["words"]["en"] == "Not below zero."
    live.refuse["set_limit"] = Refused(Problem("below-output", {"value": 2.0}))
    bench.setLimit("gate", "max_voltage", "1")
    assert limit_error(bench, "max_voltage")["facts"] == {"value": 2.0}
    assert limit_error(bench, "max_step")["facts"] == {"reason": "negative"}
    del live.refuse["set_limit"]
    bench.setLimit("gate", "max_step", "0.5")
    assert limit_error(bench, "max_step") == {}


def test_a_refused_value_keeps_its_problem_under_the_role(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    live = with_view(bench_set, fake_live)
    bench = bench_set.bench
    live.refuse["set"] = Refused(Problem("beyond-limit", {"value": 25.0}))
    bench.setValue("gate", "30")
    errors = {r["name"]: r["setError"] for r in bench.roles}
    assert errors["gate"]["facts"] == {"value": 25.0}
    assert "drain" not in errors or errors["drain"] == {}
    del live.refuse["set"]
    bench.setValue("gate", "2")
    assert next(r for r in bench.roles if r["name"] == "gate")["setError"] == {}


def test_the_plugin_folders_are_the_places_plugins_are_looked_for(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    folders = bench_set.bench.pluginFolders
    assert folders == [str(bench_set.context.folders.settings / "plugins")]


def test_dropping_a_refused_value_forgets_it_without_calling_the_bench(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    live = with_view(bench_set, fake_live)
    bench = bench_set.bench
    live.refuse["set"] = Refused(Problem("beyond-limit", {"value": 25.0}))
    bench.setValue("gate", "30")
    shown = next(r for r in bench.roles if r["name"] == "gate")
    assert (shown["setText"], shown["setError"]["code"]) == ("30", "beyond-limit")
    calls = list(live.calls)
    bench.discardSet("gate")
    gate = next(r for r in bench.roles if r["name"] == "gate")
    assert (gate["setText"], gate["setError"]) == ("", {})
    assert list(live.calls) == calls
