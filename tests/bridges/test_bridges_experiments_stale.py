"""A list role saved in connections.toml, later renamed by the plugin's author, or made a
single role: the experiments are all still listed."""

import pytest
from nanoapp_core import wiring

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
    wiring.choose(path, REF, role, ["smu1:a"])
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
