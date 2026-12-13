"""The bench bridge: what goes with the code of a refused limit or value (for the screen's words)."""

from nanoapp_core.errors import Refused

from tests.bridges_support import FakeFactory, Set
from tests.bridges.test_bridges_bench_actions import with_view
from nanoapp_sdk.problem import Problem

pytest_plugins = ("tests.bridges_support",)


def limit_error(bench, name: str) -> dict:
    gate = next(r for r in bench.roles if r["name"] == "gate")
    return next(item for item in gate["limits"] if item["name"] == name)["error"]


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
