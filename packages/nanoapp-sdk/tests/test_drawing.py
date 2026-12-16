"""M9.1 A4 (spec A13): a small drawing beside a heading's fields, or beside the fields with no
heading: declared, kept in the manifest as a flag, checked, and sent in the plan's reply."""

import threading

import pytest
from nanoapp_sdk import (
    DeclarationError,
    Experiment,
    Heading,
    Param,
    Path,
    drawn,
    experiment,
)
from nanoapp_sdk.declare import drawing as drawing_module
from nanoapp_sdk.declare.drawing import run_drawings
from nanoapp_sdk.declare.form import build_form
from nanoapp_sdk.tooling import manifest
from sdk_support import refused
from worker_core import Core


def sweep_path(form):
    return [Path([0, form.top]), Path([form.top, 0], dashed=True)]


def overview(form):
    return [Path([1, 2, 3])]


SWEEP = Heading("Sweep", drawing=sweep_path)


@experiment(name="Sweeps", columns={"x": "V"}, drawing=overview)
def sweeps(
    run,
    top: float = Param(1.0, heading=SWEEP),
    back: bool = Param(False, heading="Sweep"),  # the same heading, written as text
    other: float = Param(0.0, heading="Other"),
    plain: float = Param(0.0),
):
    pass


def fields(decl):
    return {p.name: p for p in decl.spec.parameters}


def drawn_in(decl, **values):
    return run_drawings(decl, build_form(decl, values, {}), "plugin:entry")


# --- declaration -------------------------------------------------------------------------


def test_heading_drawing_in_manifest():
    decl = sweeps.__nanoapp__
    assert [p.name for p in decl.spec.parameters if p.drawing] == ["top", "back"]
    block = manifest.block_of("plugin:sweeps", sweeps)
    tables = {table["name"]: table for table in block["parameters"]}
    assert tables["top"]["drawing"] is True and tables["back"]["drawing"] is True
    assert "drawing" not in tables["other"] and "drawing" not in tables["plain"]
    top = list(tables["top"])
    assert top.index("drawing") == top.index("heading") + 1
    assert set(decl.drawings) == {"Sweep"}  # by the heading's text, as the app says it


def test_form_drawing_in_manifest():
    assert sweeps.__nanoapp__.spec.drawing is True
    assert manifest.block_of("plugin:sweeps", sweeps)["drawing"] is True

    @experiment(name="Plain", columns={"x": "V"})
    def plain(run, top: float = Param(1.0)):
        pass

    assert plain.__nanoapp__.spec.drawing is False
    assert "drawing" not in manifest.block_of("plugin:plain", plain)


@pytest.mark.parametrize("bad", [3, "overview", lambda a, b: None])
def test_a_drawing_must_be_a_function_of_the_form(bad):
    def make():
        @experiment(name="Bad", columns={"x": "V"}, drawing=bad)
        def one(run):
            pass

    message = refused(make)
    assert "drawing" in message and "form" in message


def test_two_drawings_for_one_heading_refused():
    def other(form):
        return []

    def make():
        @experiment(name="Two", columns={"x": "V"})
        def two(
            run,
            a: float = Param(1.0, heading=Heading("Sweep", drawing=sweep_path)),
            b: float = Param(1.0, heading=Heading("Sweep", drawing=other)),
        ):
            pass

    message = refused(make)
    assert "Sweep" in message and "drawing" in message


def test_drawn_method():
    @experiment(name="Cls", columns={"x": "V"}, drawing=overview)
    class Cls(Experiment):
        top: float = Param(1.0)
        start: float = Param(0.0)
        reference = Heading("Reference", [start])

        @drawn(reference)
        def reference_path(self):
            return [Path([self.start, self.top])]

        def measure(self, run):
            pass

    decl = Cls.__nanoapp__
    assert [p.name for p in decl.spec.parameters if p.drawing] == ["start"]
    assert decl.spec.drawing is True
    assert drawn_in(decl, top=2.0) == {
        "Reference": [{"levels": [0.0, 2.0], "dashed": False}],
        "": [{"levels": [1.0, 2.0, 3.0], "dashed": False}],
    }


def test_drawn_needs_a_heading_of_the_class_with_fields():
    with pytest.raises(DeclarationError, match="drawn"):
        drawn("Reference")

    def make(heading_in_class):
        stray = Heading("Stray")

        @experiment(name="Cls", columns={"x": "V"})
        class Cls(Experiment):
            top: float = Param(1.0)
            if heading_in_class:
                empty = stray  # a heading no field is under

            @drawn(stray)
            def stray_path(self):
                return []

            def measure(self, run):
                pass

    for given in (False, True):
        message = refused(lambda: make(given))
        assert "Stray" in message and "drawn" in message


def test_a_heading_with_both_drawing_and_drawn_refused():
    def make():
        @experiment(name="Cls", columns={"x": "V"})
        class Cls(Experiment):
            top: float = Param(1.0)
            sweep = Heading("Sweep", [top], drawing=sweep_path)

            @drawn(sweep)
            def again(self):
                return []

            def measure(self, run):
                pass

    message = refused(make)
    assert "Sweep" in message and "drawing" in message


def test_an_analysis_has_no_drawing():
    from nanoapp_sdk import Input, analysis

    def make():
        @analysis(name="A", columns={"y": "A"})
        def peak(
            run,
            source=Input(x="V"),
            top: float = Param(1.0, heading=Heading("Sweep", drawing=sweep_path)),
        ):
            pass

    message = refused(make)
    assert "drawing" in message and "analysis" in message


# --- running them ------------------------------------------------------------------------


def test_the_drawings_by_heading_with_floats():
    assert drawn_in(sweeps.__nanoapp__, top=2) == {
        "Sweep": [
            {"levels": [0.0, 2.0], "dashed": False},
            {"levels": [2.0, 0.0], "dashed": True},
        ],
        "": [{"levels": [1.0, 2.0, 3.0], "dashed": False}],
    }


def make(returned, **given):
    @experiment(
        name="One", columns={"x": "V"}, drawing=lambda form: returned(), **given
    )
    def one(run):
        pass

    return one.__nanoapp__


def test_paths_checked(capsys):
    best = [Path([0.0] * 10_000, dashed=True)] * 8
    assert len(drawn_in(make(lambda: best))[""]) == 8
    bad = [
        "text",
        [1, 2],
        [Path([1]), "x"],
        [Path([1])] * 9,
        [Path([0.0] * 10_001)],
        [Path([float("nan")])],
        [Path([float("inf")])],
        [Path(["a"])],
        [Path([True])],
        [Path(3)],
        [Path([1], dashed="yes")],
    ]
    for returned in bad:
        capsys.readouterr()
        assert drawn_in(make(lambda: returned)) == {}
        lines = capsys.readouterr().err.splitlines()
        assert len(lines) == 1 and "plugin:entry" in lines[0], returned
        assert "drawing" in lines[0]


def test_raising_drawing_logged(capsys):
    def boom(form):
        raise RuntimeError("no way to draw")

    @experiment(name="Boom", columns={"x": "V"}, drawing=overview)
    def boomed(
        run,
        a: float = Param(1.0, heading=Heading("Bad", drawing=boom)),
        b: float = Param(1.0, heading=Heading("Good", drawing=overview)),
    ):
        pass

    found = drawn_in(boomed.__nanoapp__)
    assert set(found) == {"Good", ""}  # the others are still drawn
    lines = capsys.readouterr().err.splitlines()
    assert len(lines) == 1
    assert "plugin:entry" in lines[0] and "Bad" in lines[0]
    assert "RuntimeError" in lines[0] and "no way to draw" in lines[0]


def test_slow_drawing_dropped(monkeypatch, capsys):
    monkeypatch.setattr(drawing_module, "DRAWING_LIMIT", 0.05)
    release = threading.Event()

    def slow(form):
        release.wait(10)
        return [Path([1])]

    try:
        found = drawn_in(_slow(slow))
    finally:
        release.set()
    assert set(found) == {""}  # only the quick one
    lines = capsys.readouterr().err.splitlines()
    assert len(lines) == 1 and "plugin:entry" in lines[0]
    assert "Slow" in lines[0] and "longer than 0.05 s" in lines[0]


def _slow(slow):
    @experiment(name="Slow", columns={"x": "V"}, drawing=overview)
    def slowed(run, a: float = Param(1.0, heading=Heading("Slow", drawing=slow))):
        pass

    return slowed.__nanoapp__


# --- in the plan's reply -----------------------------------------------------------------

PLUGIN = """
from nanoapp_sdk import Heading, Param, Path, experiment


def sweep_path(form):
    return [Path([0, form.top]), Path([form.top, 0], dashed=True)]


def broken(form):
    raise ValueError("cannot draw this")


def overview(form):
    return [Path([1])]


def planned(form):
    return {"levels": {"top": [0, form.top]}, "points": 2}


@experiment(name="Drawn", columns={"x": "V"}, plan=planned, drawing=overview)
def drawn_plan(
    run,
    top: float = Param(1.0, min=0, max=10, heading=Heading("Sweep", drawing=sweep_path)),
    other: float = Param(1.0, heading=Heading("Broken", drawing=broken)),
):
    run.emit(x=top)


@experiment(name="Only drawn", columns={"x": "V"}, drawing=overview)
def drawn_only(run, top: float = Param(1.0)):
    run.emit(x=top)
"""


@pytest.fixture
def start(tmp_path):
    (tmp_path / "drawn_plugin.py").write_text(PLUGIN, encoding="utf-8")
    cores = []

    def make(entry):
        core = Core(tmp_path, entry)
        cores.append(core)
        core.hello()
        return core

    yield make
    for core in cores:
        core.kill()
    assert all(core.spy.bad == [] for core in cores)


def test_drawings_in_plan_reply(start):
    core = start("drawn_plugin:drawn_plan")
    reply = core.request("plan", params={"top": 2}, roles={})
    assert reply["levels"] == {"top": [0.0, 2.0]} and reply["points"] == 2
    assert reply["drawings"] == {
        "Sweep": [
            {"levels": [0.0, 2.0], "dashed": False},
            {"levels": [2.0, 0.0], "dashed": True},
        ],
        "": [{"levels": [1.0], "dashed": False}],
    }
    assert "error" not in reply
    lines = [t for t in core.stderr.splitlines() if "cannot draw this" in t]
    assert len(lines) == 1 and "drawn_plugin:drawn_plan" in lines[0]


def test_an_experiment_with_only_a_drawing_answers_the_plan(start):
    core = start("drawn_plugin:drawn_only")
    reply = core.request("plan", params={}, roles={})
    assert reply["levels"] == {} and reply["seconds"] is None
    assert reply["drawings"] == {"": [{"levels": [1.0], "dashed": False}]}


def test_a_form_that_does_not_fit_draws_nothing(start):
    core = start("drawn_plugin:drawn_plan")
    reply = core.request("plan", params={"top": 99}, roles={})
    assert reply["drawings"] == {} and [p["field"] for p in reply["problems"]] == [
        "top"
    ]
