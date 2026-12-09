"""Helpers for the tests of kept channels: a run on a loan from a live bench of file meters.

Loaded by path (the tests do not import each other).
"""

import importlib.util
from pathlib import Path

import pytest
from nanoapp_core.runner import Runner, SaveTo, RunSettings
from nanoapp_core.errors import Refused

HERE = Path(__file__).resolve().parent


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


lend_run = _load("kept_for_lend_run", HERE / "test_lend_run.py")
support = lend_run.support
make_rig = lend_run.make_rig
token = lend_run.token
until = lend_run.until
two_rig = lend_run.two_rig
requests = lend_run.requests
filemeter = support.filemeter
WAIT = support.WAIT
BOTH = ["gate", "drain"]
FOLDERS = [support.REPO / "plugins", support.PLUGINS]


def exp(name):
    return f"keeps:keeps:{name}"


class Outcome:
    """What `run` saw: the result, the events, the refusal if the start was refused."""

    def __init__(self):
        self.result = None
        self.events = []
        self.refused = None
        self.loan = None

    def logs(self):
        return [e.data.get("text") for e in self.events if e.kind == "log"]


@pytest.fixture
def run(tmp_path):
    """`run(rig, roles, experiment, params)`: lend, start (with what the loan holds), wait,
    give back; a refused start gives back what the refusal carries. Loans still out at the
    end are given back."""
    loans = []

    def go(rig, roles, experiment, params=None, *, save=True, meanwhile=None, **more):
        out = Outcome()
        out.loan = loan = rig.live.lend(roles)
        loans.append(loan)
        runner = Runner(
            FOLDERS,
            loan.bench,
            on_event=lambda e: (e.run and loan.expect(e.run), out.events.append(e)),
            instruments=loan.instruments,
            settings=RunSettings(env=support.ENV),
        )
        try:
            try:
                runner.start(
                    experiment,
                    params,
                    save=(
                        SaveTo(
                            tmp_path / "data" / "Project",
                            user={"folder": "Giulio", "name": "Giulio"},
                            project_name="Project",
                            name="e",
                        )
                        if save
                        else None
                    ),
                    kept=loan.kept,
                    **more,
                )
                if meanwhile is not None:  # while the run is going: `meanwhile(runner)`
                    meanwhile(runner)
                out.result = runner.wait(WAIT)
                assert out.result is not None, "the run did not end"
            except Refused as error:
                out.refused = error
                out.result = error.run_result
        finally:
            runner.close()
        loan.give_back(out.result)
        until(lambda: not rig.view().lent, "the loan to end")
        return out

    yield go
    for loan in loans:
        loan.give_back(None)
