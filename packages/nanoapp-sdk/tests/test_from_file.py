"""M9.2 B1 (spec G6, Q14): a form hook that reads the file and fills the fields beside it:
declared on a heading, kept in the manifest, run in the worker and checked."""

import pytest
from nanoapp_sdk import Experiment, File, FromFile, Heading, Noted, Param, experiment
from nanoapp_sdk.declare.form import PluginError, build_form, run_file_fields
from nanoapp_sdk.tooling import manifest
from sdk_support import refused


def fill(form, new):
    return {
        "mode": FromFile(choices=["a", "b"], value="b"),
        "scale": FromFile(value=2.0, shown=False),
    }


def make(hook=fill, member="mode"):
    @experiment(name="Reads", columns={"x": "V"})
    def reads(
        run,
        data: File = Param(
            suffixes=(".csv",), heading=Heading("Data", from_file=("data", hook))
        ),
        mode: str = Param("a", heading="Data"),
        scale: float = Param(1.0, heading="Data"),
        other: float = Param(1.0),
    ):
        pass

    return reads


def asked(hook, new=True, file="data"):
    decl = make(hook).__nanoapp__
    form = build_form(decl, {"data": {"name": "v.csv", "data": b"1\n"}}, {})
    return run_file_fields(decl, form, new, file)


def test_heading_from_file_in_manifest():
    decl = make().__nanoapp__
    tables = {t["name"]: t for t in manifest.block_of("p:reads", make())["parameters"]}
    assert (
        tables["mode"]["from_file"] == "data" and tables["data"]["from_file"] == "data"
    )
    assert "from_file" not in tables["other"]
    assert set(decl.from_files) == {"Data"}


def test_class_and_function_same():
    @experiment(name="Reads", columns={"x": "V"})
    class Reads(Experiment):
        data: File = Param(suffixes=(".csv",))
        mode: str = Param("a")
        data_heading = Heading("Data", [data, mode], from_file=("data", fill))

        def measure(self, run):
            pass

    def spec_of(target):
        return [
            (p.name, p.heading, p.from_file) for p in target.__nanoapp__.spec.parameters
        ]

    assert spec_of(Reads)[:2] == [(n, h, f) for n, h, f in spec_of(make())[:2]]
    assert Reads.__nanoapp__.from_files["Data"] == ("data", fill)


@pytest.mark.parametrize(
    "given", [("mode", fill), ("other", fill), ("data", None), ("data", lambda f: {})]
)
def test_file_must_be_member_and_a_file(given):
    def build():
        @experiment(name="Bad", columns={"x": "V"})
        def bad(
            run,
            data: File = Param(
                suffixes=(".csv",), heading=Heading("Data", from_file=given)
            ),
            mode: str = Param("a", heading="Data"),
            other: float = Param(1.0),
        ):
            pass

    assert "from_file" in refused(build)


def test_reply_shape():
    assert asked(fill)["fields"] == {
        "mode": {"choices": ["a", "b"], "value": "b", "shown": True},
        "scale": {"choices": None, "value": 2.0, "shown": False},
    }


@pytest.mark.parametrize("name", ["other", "data", "nope"])
def test_unknown_field_refused(name):
    with pytest.raises(PluginError, match=name):
        asked(lambda form, new: {name: FromFile()})


def test_value_outside_choices_refused():
    with pytest.raises(PluginError, match="choices"):
        asked(lambda form, new: {"mode": FromFile(choices=["a"], value="z")})
    for bad in (["not", "a dict"], {"mode": "x"}):
        with pytest.raises(PluginError):
            asked(lambda form, new, bad=bad: bad)


def test_raising_hook_is_a_file_problem():
    def boom(form, new):
        raise ValueError("not a table")

    assert asked(boom) == {
        "fields": {},
        "problems": [{"field": "data", "message": "not a table"}],
    }


def test_new_false_keeps_value():
    assert asked(fill, new=False)["fields"]["mode"] == {
        "choices": ["a", "b"],
        "value": None,
        "shown": True,
    }


def test_only_the_named_file_runs_its_hook():
    ran = []

    @experiment(name="Two", columns={"x": "V"})
    def two(
        run,
        a: File = Param(
            suffixes=(".csv",),
            heading=Heading("A", from_file=("a", lambda f, n: ran.append("a") or {})),
        ),
        b: File = Param(
            suffixes=(".csv",),
            heading=Heading("B", from_file=("b", lambda f, n: ran.append("b") or {})),
        ),
    ):
        run.emit(x=0.0)

    decl = two.__nanoapp__
    form = build_form(
        decl,
        {
            "a": {"name": "a.csv", "data": b"1\n"},
            "b": {"name": "b.csv", "data": b"1\n"},
        },
        {},
    )
    run_file_fields(decl, form, True, "b")
    assert ran == ["b"]
    problems = run_file_fields(decl, form, True, "nope")["problems"]
    assert problems[0]["field"] == "nope" and ran == ["b"]


def test_an_analysis_has_no_from_file():
    from nanoapp_sdk import Inputs, analysis

    def build():
        @analysis(name="A", columns={"x": ""})
        def a(
            run,
            runs=Inputs(vg="V"),
            data: File = Param(
                suffixes=(".csv",),
                heading=Heading("D", from_file=("data", lambda f, n: {})),
            ),
        ):
            pass

    assert "from_file" in refused(build)


# --- notes (M9.2 G4) -----------------------------------------------------------------------
def test_notes_under_any_field_the_file_field_too():
    note = {"en": "200 values", "it": "200 valori"}
    answer = asked(lambda form, new: Noted({}, {"data": note, "other": "plain"}))
    assert answer == {"fields": {}, "notes": {"data": note, "other": "plain"}}


def test_no_notes_is_an_empty_map():
    assert asked(lambda form, new: {})["notes"] == {}


def test_a_note_on_an_unknown_field_is_the_authors_mistake():
    with pytest.raises(PluginError, match="unknown field 'nope'"):
        asked(lambda form, new: Noted({}, {"nope": "x"}))


def test_a_note_must_be_text():
    with pytest.raises(PluginError, match="note for 'data'"):
        asked(lambda form, new: Noted({}, {"data": 5}))
