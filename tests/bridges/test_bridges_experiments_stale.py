"""A list role saved in connections.toml, later renamed by the plugin's author, or made a
single role: the experiments are all still listed."""

from dataclasses import replace
from types import SimpleNamespace

import pytest
from nanoapp_core import wiring
from nanoapp_core.plugins import RoleSpec
from nanoapp.bridges.experiments import _picks_of

from tests.bridges.test_bridges_experiments_resolved import wired
from tests.bridges.test_bridges_run_real import REF
from tests.bridges_support import until

pytest_plugins = ("tests.bridges_support", "tests.run_support")


@pytest.mark.parametrize("role", ["sources", "gate"])
def test_a_stale_saved_list_does_not_empty_the_list(run_set, role):
    wired(run_set, {"a": "gate", "b": "drain"})
    base = run_set.base
    user, project = base.shell.current_user(), base.shell.project
    path = base.context.data_folder.connections_path(user, project)
    wiring.save(path, REF, {role: ["smu1:a"]})
    experiments = run_set.experiments
    seen = len(experiments.offers)
    said = []
    experiments.refusedProblem.connect(lambda *a: said.append(a))
    experiments._set_offers([], {}, "")
    experiments.reload()
    until(lambda: said or experiments.offers, what="an answer")
    assert not said and len(experiments.offers) == seen
    (offer,) = [o for o in experiments.offers if o["ref"] == REF]
    codes = {b["code"] for b in offer["blockers"]}
    assert not codes & {"unexpected", "wrong-shape"}, codes
    page = run_set.connections
    page.open(REF)
    assert page.experiment == REF


def test_the_list_of_experiments_reads_the_saved_lists(tmp_path) -> None:
    path = tmp_path / "connections.toml"
    wiring.save(path, REF, {"sources": ["smu1:b", "smu1:a"], "meter": ""})
    data = SimpleNamespace(connections_path=lambda user, project: path)
    user = SimpleNamespace(settings=SimpleNamespace(last_channels={}))
    live = SimpleNamespace(fitting=lambda kind: [], channel_key=lambda text: text)
    picks = _picks_of(data, live, user, "g")
    roles = [
        RoleSpec("sources", "SourceMeter", shape="list"),
        RoleSpec("meter", "Meter", shape="optional"),
    ]
    # a role saved empty is left out (None), not taken for a channel
    assert picks(REF, roles) == {"sources": ["smu1:b", "smu1:a"], "meter": None}


def test_the_list_says_a_saved_list_channel_the_instruments_lack(run_set):
    wired(run_set, {"a": "gate", "b": "drain"})
    base = run_set.base
    user, project = base.shell.current_user(), base.shell.project
    path = base.context.data_folder.connections_path(user, project)
    wiring.save(path, REF, {"gate": ["smu1:a", "smu9:a"]})
    control = run_set.instruments.hub.control
    spec = control.spec(REF)
    listed = replace(spec.roles[0], shape="list")
    control.spec = lambda ref: replace(spec, roles=(listed, *spec.roles[1:]))
    run_set.experiments.reload()
    until(
        lambda: any(
            o["blocker"].get("code") == "not-on-instruments"
            for o in run_set.experiments.offers
        ),
        what="the list to say it",
    )
