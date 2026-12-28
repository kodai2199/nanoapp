"""The open form and a plugin replaced meanwhile (Settings): the form is made anew, and a past
value goes in only under the same name, type and unit (M10 R13). Real core and real copies."""

import json
from pathlib import Path
from typing import Any

import pytest
from core_support import live as core_live
from core_support.copies import fresh  # noqa: F401
from core_support.envs import needs_uv
from nanoapp.bridges.queue import Queue
from nanoapp.bridges.run.form import keep_typed
from nanoapp_core.runcontrol import RunControl
from nanoapp_core.runner import RunSettings
from nanoapp_sdk.spec import ParamSpec
from test_run_keeps_its_copy import Author, app  # noqa: F401

from tests.bridges_support import enter_project, real_factory, until
from tests.run_support import RunSet, collect_refusals

pytest_plugins = ("tests.bridges_support", "tests.run_support", "tests.queue_support")

LIMITS = (("max_voltage", "10"), ("max_step", "0.5"), ("step_delay", "0.01"))
REF = "plug:exp:demo"
OTHER = "plug:exp:other"
START = 'start: float = Param(1.0, unit="V")'


def source(params: str = START, role: str = "kinds.SourceMeter") -> str:
    return f"""import thing
from nanoapp_sdk import Param, experiment, kinds


@experiment(name="Demo", columns={{"x": "V"}})
def demo(run, source: {role}, {params}):
    run.emit(x=1.0)


@experiment(name="Other", columns={{"x": "V"}})
def other(run, source: kinds.SourceMeter, gain: float = Param(1.0, unit="V")):
    run.emit(x=gain)
"""


def p(name: str, type_: str = "float", unit: str | None = "V") -> ParamSpec:
    return ParamSpec(name, type_, unit=unit)


@pytest.mark.parametrize(
    ("new", "kept"),
    [
        (p("a"), {"a": "2"}),
        (p("b"), {}),  # renamed, and a new one
        (p("a", "int"), {}),  # retyped
        (p("a", unit="mV"), {}),  # another unit: never converted
        (p("a", unit=None), {}),
    ],
)
def test_keep_table(new: ParamSpec, kept: dict) -> None:
    assert keep_typed([p("a"), p("gone")], [new], {"a": "2", "gone": "3"}) == kept


class Page:
    """The bridges on the real core, with one author's plugin on the simulated meter."""

    def __init__(self, rs: RunSet, author: Author) -> None:
        self.rs, self.author, self.run = rs, author, rs.run

    def open(self, ref: str = REF) -> None:
        self.rs.experiments.open(ref)
        until(lambda: self.run.experiment.get("ref") == ref, what="the form")

    def save(self, text: str) -> None:
        shown = self.author.save({"exp.py": text})

        def read() -> bool:
            offer = self.rs.experiments.offer(REF)
            return offer is not None and offer.folder == shown.copy.folder

        self.rs.experiments.reload()
        until(read, timeout=60, what="the new plugin listed")

    def startable(self) -> None:
        try:
            until(lambda: self.run.canStart, timeout=30, what="the form checked")
            self.run.confirmConnections()
            until(lambda: self.run.confirmed, timeout=30, what="the confirm")
        except AssertionError:
            raise AssertionError(
                f"not startable: {self.run.blocker} {self.run.problems}"
            ) from None


@pytest.fixture
def page(app, run_set: RunSet, tmp_path: Path) -> Page:  # noqa: F811
    author = Author(tmp_path, app)
    author.entries = ["exp:demo", "exp:other"]
    author.save({"exp.py": source()})
    context = run_set.base.context
    context.settings = __import__("dataclasses").replace(
        context.settings, simulated=True
    )
    context.live_factory = real_factory()
    context.control_factory = lambda live, folders, **more: RunControl(
        live, [tmp_path / "mine"], settings=RunSettings(env=core_live.ENV), **more
    )
    enter_project(run_set.base)
    instruments = run_set.base.instruments
    until(lambda: instruments.hub.control is not None, what="the instruments")
    until(lambda: run_set.experiments.offers, what="the offers")
    instruments.addInstrument("smu1", "sim-source-meter", "SIM::1")
    until(lambda: instruments.todo["code"] == "connect", what="the next step")
    instruments.setChannelLabel("smu1", "a", "source")
    found = Page(run_set, author)
    found.open()
    until(
        lambda: instruments.instruments[0]["state"] == "connected",
        what="the connection",
    )
    for channel in ("a", "b"):
        for limit, text in LIMITS:
            instruments.setChannelLimit("smu1", channel, limit, text)
    until(lambda: instruments.ready, what="ready")
    found.startable()
    return found


@needs_uv
@pytest.mark.usefixtures("fresh")
class TestSaves:
    def test_unit_change_drops_the_number(self, page: Page) -> None:
        run = page.run
        run.setValue("start", "5")
        page.open(OTHER)
        run.setValue("gain", "7")
        # the form on show, and the one kept for another experiment
        page.save(source('start: float = Param(2.0, unit="mV")'))
        assert run.values == {"gain": "1"}
        page.open()
        assert run.values == {"start": "2"}

    def test_same_fields_in_another_folder_make_the_form_anew(self, page: Page) -> None:
        page.run.setValue("start", "5")
        page.run.setName("mine")
        page.save(source().replace("run.emit(x=1.0)", "run.emit(x=2.0)"))
        assert page.run.values == {"start": "1"}
        assert page.run.present_request().name == "mine"  # words are not numbers

    def test_past_run_follows_the_rule(self, page: Page) -> None:
        emit = page.rs.runs.parametersWanted.emit
        emit(REF, {"values": {"start": 4.0}, "sample": "S", "units": {"start": "V"}})
        assert page.run.values == {"start": "4"}
        emit(REF, {"values": {"start": 4.0}, "sample": "S", "units": {"start": "mV"}})
        assert page.run.values == {"start": "1"}
        page.run.setValue("start", "9")
        emit(REF, {"values": {"start": "4"}, "sample": "S", "units": {"start": "V"}})
        assert page.run.values == {"start": "1"}

    def test_last_run_in_an_untouched_form_follows_the_rule(
        self, page: Page, monkeypatch: Any
    ) -> None:
        last = {
            "parameters": {"gain": 4.0},
            "units": {"gain": "mV"},
            "code": "",
            "sample": "S",
        }
        monkeypatch.setattr(
            "nanoapp.bridges.run.form._read_start", lambda *a: (last, "S")
        )
        page.open(OTHER)
        until(lambda: page.run.sample == "S", what="the last run read")
        assert page.run.values == {"gain": "1"}

    def test_gone_experiment_closes_the_form(self, page: Page) -> None:
        page.open(OTHER)
        seen = collect_refusals(page.run.refusedProblem)
        page.author.entries = ["exp:demo"]
        page.save(source().split('@experiment(name="Other"')[0])
        until(lambda: not page.run.experiment, what="the form closed")
        assert [code for _, code, _ in seen] == ["unknown-experiment"]
        assert not page.run.canStart and page.run.present_request() is None

    def test_a_field_the_run_did_not_have_takes_its_default(self, page: Page) -> None:
        asked = page.run.present_request()
        page.save(source('begin: float = Param(1.0, unit="V")'))
        page.run.setValue("begin", "9")
        assert page.run.fill_form(asked) is None
        assert page.run.values == {"begin": "1"}
        page.run.setValue("begin", "9")
        made = {"units": {"start": "V"}, "code": "older"}
        page.rs.runs.parametersWanted.emit(
            REF, {"values": {"start": 4.0}, "sample": "S", "units": made["units"]}
        )
        assert page.run.values == {"begin": "1"}


@needs_uv
@pytest.mark.usefixtures("fresh")
def test_an_optional_number_left_empty_is_none_to_the_run_and_stays_empty(
    page: Page,
) -> None:
    page.save(
        source(
            f'{START}, gain: float | None = Param(None, unit="V"),'
            ' high: int | None = Param(5, unit="V")'
        )
    )
    run = page.run
    assert run.values == {"start": "1", "gain": "", "high": "5"}
    run.setValue("start", "")  # a required one still blocks
    until(lambda: run.blocker, timeout=30, what="blocked")
    run.setValue("start", "3")
    run.setValue("high", "")
    page.startable()
    base = page.rs.base
    queue = Queue(base.context, base.shell, base.instruments, page.rs.experiments, run)
    until(lambda: queue._hub.queue is not None, what="the queue")
    queue.add()
    until(lambda: queue.waiting == 1, what="queued")

    ran = []
    page.rs.base.instruments.hub.control.on_ended(ran.append)
    queue.run()
    until(lambda: ran, timeout=60, what="the queued run")
    queue.shutdown()
    record = json.loads((ran[0].folder / "run.json").read_text(encoding="utf-8"))
    found = {p["name"]: p["value"] for p in record["parameters"]}
    assert found == {"start": 3.0, "gain": None, "high": None}
    run.setValue("gain", "2")
    run.setValue("high", "2")
    page.rs.runs.useParameters(str(ran[0].folder))
    until(
        lambda: run.values == {"start": "3", "gain": "", "high": ""},
        timeout=10,
        what="filled",
    )
