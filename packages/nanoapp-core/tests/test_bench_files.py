"""The two files of the bench: ``instruments.toml`` (this PC) and a project's ``bench.toml``."""

from __future__ import annotations

import errno
import os
import tomllib
from pathlib import Path

import pytest

from nanoapp_core import bench
from nanoapp_core.bench import (
    Bench,
    BenchError,
    ProjectBench,
    ProjectRole,
    Instrument,
    compose,
    keep_damaged,
    load_project,
    load_instruments,
    save_project,
    save_instruments,
    seed_project,
)

HOSTILE = 'a "quoted" \\ back\\slash é ü 日本 \t tab\nnew line [x] = #'


def meter(name="smu1", driver="sim-source-meter", address="SIM::1", **keys):
    return Instrument(name, driver, address, {}, {}, **keys)


def role(channel=None, **limits):
    return ProjectRole(channel, limits)


def text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


# round trips


def test_missing_files_are_empty(tmp_path):
    assert load_instruments(tmp_path / "instruments.toml") == {}
    assert load_project(tmp_path / "bench.toml") == ProjectBench({})


@pytest.mark.parametrize(
    "instruments",
    [
        {},
        {"smu1": meter()},
        {
            "smu1": meter(),
            "Meter-2": meter(
                "Meter-2",
                address="GPIB0::7::INSTR",
                check_every=0.0,
                call_timeout=12.5,
                connect_timeout=1.0,
            ),
            "x": meter("x", driver=HOSTILE, address=HOSTILE),
        },
        {"meter": meter("meter", aliases=("smu1", "old-name"))},
    ],
)
def test_instruments_round_trip_byte_identical(tmp_path, instruments):
    path = tmp_path / "instruments.toml"
    save_instruments(path, instruments)
    assert load_instruments(path) == instruments
    first = path.read_bytes()
    save_instruments(path, load_instruments(path))
    assert path.read_bytes() == first
    assert tomllib.loads(first.decode("utf-8"))["format"] == 1


@pytest.mark.parametrize(
    "project",
    [
        ProjectBench({}),
        ProjectBench({"gate": role("smu1:a", max_voltage=25.0, max_step=1.0)}),
        ProjectBench(
            {
                "gate": role("smu1:a", max_voltage=25.0, max_step=1.0, step_delay=0.01),
                "drain": role("smu1", max_voltage=1e-05),
                "kept": role(None, max_voltage=3.0),  # limits kept, nothing bound
                "empty": role(),
                "free": role("smu1:b"),
            }
        ),
        ProjectBench(
            {
                HOSTILE: role("smu1:" + HOSTILE, **{HOSTILE: 1.5}),
                "déjà vu": role("smu1"),
            }
        ),
    ],
)
def test_project_round_trip_byte_identical(tmp_path, project):
    path = tmp_path / "bench.toml"
    save_project(path, project)
    assert load_project(path) == project
    first = path.read_bytes()
    save_project(path, load_project(path))
    assert path.read_bytes() == first


def test_the_documented_shape_of_both_files(tmp_path):
    save_instruments(tmp_path / "i.toml", {"smu1": meter()})
    assert text(tmp_path / "i.toml") == (
        'format = 1\n\n[instruments.smu1]\nplugin = "sim-source-meter"\naddress = "SIM::1"\n'
    )
    save_project(
        tmp_path / "b.toml",
        ProjectBench({"gate": role("smu1:a", max_voltage=25.0, max_step=1.0)}),
    )
    assert text(tmp_path / "b.toml") == (
        'format = 2\n\n[roles.gate]\nchannel = "smu1:a"\n\n[roles.gate.limits]\n'
        "max_voltage = 25.0\nmax_step = 1.0\n"
    )


def test_a_file_written_by_hand_loads(tmp_path):
    path = tmp_path / "bench.toml"
    path.write_text(
        'format = 2\n[roles.gate]\nchannel = "smu1:a"\n[roles.gate.limits]\n'
        "max_voltage = 25\nmax_step = 1\n[roles.only_limits.limits]\nmax_voltage = 2\n",
        encoding="utf-8",
    )
    project = load_project(path)
    assert project.roles["gate"] == role("smu1:a", max_voltage=25.0, max_step=1.0)
    assert project.roles["only_limits"] == role(None, max_voltage=2.0)


def test_non_ascii_is_written_as_utf8(tmp_path):
    save_project(tmp_path / "b.toml", ProjectBench({"é": role("smu1:é")}))
    assert "é".encode() in (tmp_path / "b.toml").read_bytes()


# refusals name the file and the key


def refused(tmp_path, loader, body, *words):
    path = tmp_path / "file.toml"
    path.write_text(body, encoding="utf-8")
    with pytest.raises(BenchError) as error:
        loader(path)
    message = str(error.value)
    assert str(path) in message
    for word in words:
        assert word in message, message


INSTRUMENT = 'format = 1\n[instruments.smu1]\nplugin = "d"\naddress = "a"\n'


@pytest.mark.parametrize(
    "body, words",
    [
        ("format = 1\nextra = 1\n", ("extra",)),
        (INSTRUMENT + "colour = 1\n", ("colour", "instruments.smu1")),
        (INSTRUMENT + "[instruments.smu1.limits]\nmax_voltage = 1\n", ("limits",)),
        ("format = 1\nroles = {}\n", ("roles",)),
        ("format = 2\n", ("format",)),
        ('format = "1"\n', ("format",)),
        ("format = true\n", ("format",)),
        ("", ("format",)),
        ("instruments = {}\n", ("format",)),
        (
            'format = 1\n[instruments."bad name"]\nplugin = "d"\naddress = "a"\n',
            ("bad name",),
        ),
        ('format = 1\n[instruments."é"]\nplugin = "d"\naddress = "a"\n', ("é",)),
        (
            f'format = 1\n[instruments.{"x" * 41}]\nplugin = "d"\naddress = "a"\n',
            ("x" * 41,),
        ),
        (
            'format = 1\n[instruments.""]\nplugin = "d"\naddress = "a"\n',
            ("instruments",),
        ),
        (
            INSTRUMENT + '[instruments.SMU1]\nplugin = "d"\naddress = "a"\n',
            ("SMU1", "instruments.smu1"),
        ),
        (
            'format = 1\n[instruments.smu1]\nplugin = "d"\n',
            ("instruments.smu1.address",),
        ),
        (INSTRUMENT + "check_every = -1\n", ("instruments.smu1.check_every",)),
        (INSTRUMENT + "call_timeout = 0\n", ("instruments.smu1.call_timeout",)),
        (INSTRUMENT + 'aliases = "old"\n', ("instruments.smu1.aliases",)),
        (INSTRUMENT + "aliases = [1]\n", ("instruments.smu1.aliases",)),
        (INSTRUMENT + 'aliases = ["bad name"]\n', ("bad name", "aliases[0]")),
        (INSTRUMENT + 'aliases = ["smu1"]\n', ("smu1", "aliases[0]")),
        (INSTRUMENT + 'aliases = ["Old", "old"]\n', ("old", "aliases[1]")),
        (
            INSTRUMENT
            + '[instruments.b]\nplugin = "d"\naddress = "a"\naliases = ["SMU1"]\n',
            ("SMU1", "instruments.b.aliases[0]"),
        ),
        ("format = 1\n[", ("TOML",)),
    ],
)
def test_instruments_file_refusals(tmp_path, body, words):
    refused(tmp_path, load_instruments, body, *words)


@pytest.mark.parametrize(
    "body, words",
    [
        ("format = 2\nextra = 1\n", ("extra",)),
        ("format = 2\n[roles.gate]\ncolour = 1\n", ("colour", "roles.gate")),
        ("format = 2\n[roles.gate.limits.deep]\nx = 1\n", ("roles.gate.limits.deep",)),
        ("format = 2\ninstruments = {}\n", ("instruments",)),
        ("format = 0\n", ("format",)),
        ("", ("format",)),
        ("format = 2\n[roles.gate]\nchannel = 1\n", ("roles.gate.channel",)),
        ("format = 2\n[roles.gate]\nchannel = [1]\n", ("roles.gate.channel",)),
        ('format = 2\n[roles.gate]\nchannel = ""\n', ("roles.gate.channel",)),
        ('format = 2\n[roles.gate]\nchannel = "smu1:"\n', ("roles.gate.channel",)),
        ('format = 2\n[roles.gate]\nchannel = ":a"\n', ("roles.gate.channel",)),
        ('format = 2\n[roles.gate]\nchannel = "bad name:a"\n', ("roles.gate.channel",)),
        (
            "format = 2\n[roles.gate.limits]\nmax_voltage = -1\n",
            ("roles.gate.limits.max_voltage",),
        ),
        (
            "format = 2\n[roles.gate.limits]\nmax_step = 0\n",
            ("roles.gate.limits.max_step",),
        ),
        (
            "format = 2\n[roles.gate.limits]\nmax_voltage = inf\n",
            ("roles.gate.limits.max_voltage",),
        ),
        (
            "format = 2\n[roles.gate.limits]\nmax_voltage = nan\n",
            ("roles.gate.limits.max_voltage",),
        ),
        (
            'format = 2\n[roles.gate.limits]\nmax_voltage = "5"\n',
            ("roles.gate.limits.max_voltage",),
        ),
        (
            "format = 2\n[roles.gate.limits]\nmax_voltage = true\n",
            ("roles.gate.limits.max_voltage",),
        ),
        ("format = 2\n[roles]\ngate = 1\n", ("roles.gate",)),
        ("format = 2\nroles = 1\n", ("roles",)),
        ('format = 1\n[roles.gate]\nchannel = "smu1:a"\n', ("format",)),
        ('[roles.gate]\nchannel = "smu1:a"\n', ("format",)),
    ],
)
def test_project_file_refusals(tmp_path, body, words):
    refused(tmp_path, load_project, body, *words)


def test_a_file_that_is_not_utf8_or_not_a_file_is_refused_naming_it(tmp_path):
    path = tmp_path / "bench.toml"
    path.write_bytes(b"format = 1\n# \xff\xfe\n")
    with pytest.raises(BenchError, match="UTF-8"):
        load_project(path)
    with pytest.raises(BenchError, match="UTF-8"):
        load_instruments(path)
    with pytest.raises(BenchError) as error:
        load_project(tmp_path)  # a folder is not a file
    assert str(tmp_path) in str(error.value)


def test_a_role_needs_a_name(tmp_path):
    with pytest.raises(BenchError, match="bench.toml"):
        save_project(tmp_path / "bench.toml", ProjectBench({"": role("smu1:c")}))
    assert not (tmp_path / "bench.toml").exists()


def test_limit_names_are_not_checked_here(tmp_path):
    path = tmp_path / "bench.toml"
    save_project(path, ProjectBench({"gate": role("smu1:a", whatever=1.0)}))
    assert load_project(path).roles["gate"].limits == {"whatever": 1.0}


def test_saving_refuses_what_could_not_be_loaded_and_writes_nothing(tmp_path):
    path = tmp_path / "instruments.toml"
    save_instruments(path, {"smu1": meter()})
    before = path.read_bytes()
    bad = [
        {"bad name": meter("bad name")},
        {"a": meter("a"), "A": meter("A")},
        {"a": meter("b")},  # the key is not the name
        {"a": Instrument("a", "d", "x", {"max_voltage": 1.0}, {})},
        {"a": Instrument("a", "d", "x", {}, {"a": {"max_voltage": 1.0}})},
        {"a": meter("a", aliases=("a",))},
        {"a": meter("a", check_every=-1.0)},
    ]
    for instruments in bad:
        with pytest.raises(BenchError, match="instruments.toml"):
            save_instruments(path, instruments)
    with pytest.raises(BenchError, match="bench.toml"):
        save_project(
            tmp_path / "bench.toml", ProjectBench({"g": role("smu1:a", max_voltage=-1)})
        )
    with pytest.raises(BenchError, match="bench.toml"):
        save_project(tmp_path / "bench.toml", ProjectBench({"g": role("smu 1:a")}))
    assert path.read_bytes() == before
    assert sorted(p.name for p in tmp_path.iterdir()) == ["instruments.toml"]


# atomic write


@pytest.mark.parametrize("which", ["instruments", "project"])
def test_a_failing_replace_keeps_the_old_file_and_leaves_no_temp_file(
    tmp_path, monkeypatch, which
):
    path = tmp_path / "file.toml"

    def save(value):
        if which == "instruments":
            save_instruments(path, {"smu1": meter(address=value)})
        else:
            save_project(path, ProjectBench({"gate": role(value)}))

    save("SIM::1" if which == "instruments" else "smu1:a")
    before = path.read_bytes()

    def broken(source, target):
        raise OSError("disk gone")

    monkeypatch.setattr(os, "replace", broken)
    with pytest.raises(OSError, match="disk gone"):
        save("SIM::2" if which == "instruments" else "smu1:b")
    monkeypatch.undo()
    assert path.read_bytes() == before
    assert [p.name for p in tmp_path.iterdir()] == ["file.toml"]


def test_saving_creates_the_folder(tmp_path):
    save_instruments(tmp_path / "a" / "b" / "instruments.toml", {"smu1": meter()})
    save_project(
        tmp_path / "c" / "d" / "bench.toml", ProjectBench({"gate": role("smu1")})
    )
    assert [p.name for p in (tmp_path / "a" / "b").iterdir()] == ["instruments.toml"]
    assert [p.name for p in (tmp_path / "c" / "d").iterdir()] == ["bench.toml"]


# compose


def test_limits_land_on_the_channel_the_role_is_bound_to():
    instruments = {"smu1": meter(), "dmm": meter("dmm", address="SIM::2")}
    project = ProjectBench(
        {
            "gate": role("smu1:a", max_voltage=25.0, max_step=1.0),
            "drain": role("smu1:b", max_voltage=2.0),
            "meter": role("dmm", max_voltage=5.0),
            "idle": role(None, max_voltage=9.0),
        }
    )
    composed = compose(instruments, project)
    assert composed.missing == {} and composed.renamed == {}
    result = composed.bench
    assert result.roles == {
        "gate": ("smu1", "a"),
        "drain": ("smu1", "b"),
        "meter": ("dmm", None),
    }
    assert list(result.instruments) == ["smu1", "dmm"]
    smu1 = result.instruments["smu1"]
    assert smu1.limits_for("a") == {"max_voltage": 25.0, "max_step": 1.0}
    assert smu1.limits_for("b") == {"max_voltage": 2.0}
    assert smu1.limits == {}
    assert result.instruments["dmm"].limits_for(None) == {"max_voltage": 5.0}
    assert instruments["smu1"].channel_limits == {}  # the input is not changed
    assert project.roles["gate"].limits == {"max_voltage": 25.0, "max_step": 1.0}


def test_the_composed_bench_goes_through_the_m2_code_path():
    project = ProjectBench(
        {"gate": role("smu1:a", max_voltage=25.0), "drain": role("smu1:b")}
    )
    result = compose({"smu1": meter()}, project).bench
    assert isinstance(result, Bench)
    assert result.without_limits_at([result.roles["gate"], result.roles["drain"]]) == [
        "smu1:b"
    ]
    assert result.instruments["smu1"].limits_for("a") == {"max_voltage": 25.0}


def test_a_role_with_limits_and_no_channel_binds_nothing():
    composed = compose(
        {"smu1": meter()}, ProjectBench({"gate": role(None, max_voltage=3.0)})
    )
    assert composed.bench.roles == {} and composed.missing == {}


def test_an_instrument_this_pc_lacks_is_reported_and_the_rest_composes():
    project = ProjectBench(
        {
            "gate": role("ghost:a", max_voltage=3.0),
            "drain": role("smu1:b", max_voltage=2.0),
        }
    )
    composed = compose({"smu1": meter()}, project)
    assert composed.missing == {"gate": "ghost"}
    assert composed.bench.roles == {"drain": ("smu1", "b")}
    assert project.roles["gate"] == role("ghost:a", max_voltage=3.0)


def test_two_roles_on_one_channel_are_refused_naming_both():
    project = ProjectBench({"gate": role("smu1:a"), "drain": role("smu1:a")})
    with pytest.raises(BenchError, match="gate.*drain.*smu1:a"):
        compose({"smu1": meter()}, project)
    project = ProjectBench({"gate": role("smu1"), "drain": role("smu1")})
    with pytest.raises(BenchError, match="gate.*drain.*smu1"):
        compose({"smu1": meter()}, project)
    project = ProjectBench({"gate": role("smu1:a"), "drain": role("smu1")})
    compose({"smu1": meter()}, project)  # a channel and the whole instrument differ


def test_a_role_resolves_through_an_alias_to_the_current_name():
    instruments = {"meter": meter("meter", aliases=("smu1", "old"))}
    project = ProjectBench(
        {
            "gate": role("smu1:a", max_voltage=4.0),
            "drain": role("OLD", max_voltage=1.0),
            "free": role("meter:c"),
        }
    )
    composed = compose(instruments, project)
    assert composed.missing == {}
    assert composed.bench.roles == {
        "gate": ("meter", "a"),
        "drain": ("meter", None),
        "free": ("meter", "c"),
    }
    assert composed.renamed == {"gate": "meter:a", "drain": "meter"}
    assert composed.bench.instruments["meter"].limits_for("a") == {"max_voltage": 4.0}
    assert project.roles["gate"].channel == "smu1:a"


def test_missing_only_when_neither_a_name_nor_an_alias_matches():
    instruments = {"meter": meter("meter", aliases=("smu1",))}
    project = ProjectBench(
        {"a": role("smu1:a"), "b": role("smu2:a"), "c": role("meter:b")}
    )
    composed = compose(instruments, project)
    assert composed.missing == {"b": "smu2"}
    assert set(composed.bench.roles) == {"a", "c"}


def test_two_roles_on_one_channel_are_refused_through_an_alias_too():
    instruments = {"meter": meter("meter", aliases=("smu1",))}
    project = ProjectBench({"a": role("smu1:a"), "b": role("meter:a")})
    with pytest.raises(BenchError, match="a and b"):
        compose(instruments, project)


# damaged files


def test_keep_damaged_moves_an_unreadable_file_and_says_where(tmp_path):
    path = tmp_path / "bench.toml"
    path.write_bytes(b"format = [\n")
    kept = keep_damaged(path)
    assert kept == tmp_path / "bench.toml.damaged"
    assert not path.exists() and kept.read_bytes() == b"format = [\n"


def test_keep_damaged_takes_a_free_name(tmp_path):
    path = tmp_path / "instruments.toml"
    names = []
    for number in range(3):
        path.write_bytes(b"\xff\xfe" + bytes([number]))
        kept = keep_damaged(path)
        names.append(kept.name)
        assert kept.read_bytes() == b"\xff\xfe" + bytes([number])
    assert len(set(names)) == 3
    assert names[0] == "instruments.toml.damaged"
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted(names)


def test_keep_damaged_leaves_a_readable_or_missing_file(tmp_path):
    path = tmp_path / "bench.toml"
    assert keep_damaged(path) is None
    path.write_text("format = 2\n", encoding="utf-8")  # readable; the bench refuses it
    assert keep_damaged(path) is None
    assert path.exists()


def test_the_loaders_move_nothing(tmp_path):
    path = tmp_path / "bench.toml"
    path.write_bytes(b"format = [\n")
    for loader in (load_project, load_instruments):
        with pytest.raises(BenchError):
            loader(path)
    assert [p.name for p in tmp_path.iterdir()] == ["bench.toml"]


# the copy rule


def test_seed_project_copies_the_first_candidate_that_loads(tmp_path):
    parent, last, target = (
        tmp_path / "p.toml",
        tmp_path / "l.toml",
        tmp_path / "g" / "bench.toml",
    )
    save_project(parent, ProjectBench({"gate": role("smu1:a", max_voltage=3.0)}))
    save_project(last, ProjectBench({"gate": role("smu1:b")}))
    assert seed_project(target, [parent, last]) == parent
    assert load_project(target) == load_project(parent)


def test_seed_project_goes_on_to_the_next_candidate(tmp_path):
    missing, damaged, refused_, last = (
        tmp_path / n for n in ("m.toml", "d.toml", "r.toml", "l.toml")
    )
    damaged.write_bytes(b"format = [\n")
    refused_.write_text("format = 7\n", encoding="utf-8")
    save_project(last, ProjectBench({"gate": role("smu1:b")}))
    target = tmp_path / "bench.toml"
    assert seed_project(target, [missing, damaged, refused_, last]) == last
    assert load_project(target) == load_project(last)
    assert damaged.read_bytes() == b"format = [\n"  # nothing is moved


def test_seed_project_with_no_candidate_writes_nothing(tmp_path):
    target = tmp_path / "g" / "bench.toml"
    assert seed_project(target, []) is None
    assert seed_project(target, [tmp_path / "none.toml"]) is None
    assert not target.parent.exists()


def test_seed_project_never_overwrites(tmp_path):
    parent, target = tmp_path / "p.toml", tmp_path / "bench.toml"
    save_project(parent, ProjectBench({"gate": role("smu1:a")}))
    save_project(target, ProjectBench({"gate": role("smu1:z")}))
    before = target.read_bytes()
    assert seed_project(target, [parent]) is None
    assert target.read_bytes() == before
    target.write_bytes(b"format = [\n")  # even a damaged one is not overwritten
    assert seed_project(target, [parent]) is None
    assert target.read_bytes() == b"format = [\n"


def test_the_bench_module_names_are_public():
    for name in ("Composed", "compose", "keep_damaged", "seed_project"):
        assert name in bench.__all__


# a name that cannot be UTF-8 text, hostile text and floats


def test_text_that_cannot_be_utf8_is_refused_naming_file_and_key_and_writes_nothing(
    tmp_path,
):
    bad = "x\ud800"
    folder = tmp_path / "out"
    cases = [
        (save_project, ProjectBench({bad: role("smu1:a")}), "roles.x"),
        (
            save_project,
            ProjectBench({"gate": role("smu1:" + bad)}),
            "roles.gate.channel",
        ),
        (save_project, ProjectBench({"gate": role("smu1:a", **{bad: 1.0})}), "limits"),
        (save_instruments, {bad: meter(bad)}, "instruments.x"),
        (save_instruments, {"a": meter("a", address=bad)}, "instruments.a.address"),
        (save_instruments, {"a": meter("a", driver=bad)}, "instruments.a.plugin"),
        (
            save_instruments,
            {"a": meter("a", aliases=(bad,))},
            "instruments.a.aliases[0]",
        ),
    ]
    for save, value, key in cases:
        path = folder / "file.toml"
        with pytest.raises(BenchError) as error:
            save(path, value)
        assert str(path) in str(error.value) and key in str(error.value)
        assert not path.exists()
        assert not folder.exists() or list(folder.iterdir()) == []


HOSTILE_TEXTS = [
    "\x00\x01\x1f\x7f",
    "\b\f\r\n\t",
    "\U0001f600 astral \U00010348",
    "a.b",
    '"',
    "'",
    "\\",
    " lead/trail ",
    "é日本",
    "[x] = # y",
    "",
]


@pytest.mark.parametrize("text_", HOSTILE_TEXTS)
def test_hostile_text_round_trips_in_every_place_it_may_stand(tmp_path, text_):
    path = tmp_path / "bench.toml"
    channel = "smu1:" + text_ if text_ else "smu1"
    project = ProjectBench({"r" + text_: role(channel, **{"l" + text_: 1.5})})
    if text_:
        project = ProjectBench({text_: role("smu1:" + text_, **{text_: 1.5})})
    save_project(path, project)
    assert load_project(path) == project
    first = path.read_bytes()
    save_project(path, load_project(path))
    assert path.read_bytes() == first
    assert tomllib.loads(first.decode("utf-8"))["roles"].keys() == project.roles.keys()


@pytest.mark.parametrize("text_", [t for t in HOSTILE_TEXTS if t])
def test_hostile_text_round_trips_in_instrument_values_and_aliases(tmp_path, text_):
    path = tmp_path / "instruments.toml"
    instruments = {"a": meter("a", driver=text_, address=text_)}
    save_instruments(path, instruments)
    assert load_instruments(path) == instruments
    # aliases and names must be plain names, so a hostile one is refused with the key
    with pytest.raises(BenchError, match="aliases"):
        save_instruments(path, {"a": meter("a", aliases=(text_,))})


def test_empty_text_is_allowed_where_a_value_may_be_empty(tmp_path):
    path = tmp_path / "instruments.toml"
    with pytest.raises(BenchError, match="plugin"):
        save_instruments(path, {"a": meter("a", driver="")})
    assert not path.exists()


@pytest.mark.parametrize(
    "value", [1e-07, 1e22, 0.1, -0.0, 5.0, 0.0, 1.7976931348623157e308]
)
def test_float_limits_round_trip_and_stay_floats(tmp_path, value):
    path = tmp_path / "bench.toml"
    project = ProjectBench({"gate": role("smu1:a", max_voltage=value)})
    save_project(path, project)
    (loaded,) = load_project(path).roles["gate"].limits.values()
    assert type(loaded) is float and loaded == value
    assert str(loaded) == str(value)  # even the sign of -0.0
    first = path.read_bytes()
    save_project(path, load_project(path))
    assert path.read_bytes() == first


# keep_damaged leaves what it could not read


def test_keep_damaged_leaves_a_file_it_cannot_read(tmp_path, monkeypatch):
    path = tmp_path / "bench.toml"
    path.write_bytes(b"format = [\n")
    real = Path.read_bytes

    def refuse(self):
        if self == path:
            raise PermissionError(13, "Permission denied")
        return real(self)

    monkeypatch.setattr(Path, "read_bytes", refuse)
    assert keep_damaged(path) is None
    monkeypatch.undo()
    assert path.read_bytes() == b"format = [\n"
    assert [p.name for p in tmp_path.iterdir()] == ["bench.toml"]


def test_keep_damaged_leaves_a_folder_in_the_files_place(tmp_path):
    (tmp_path / "bench.toml").mkdir()
    assert keep_damaged(tmp_path / "bench.toml") is None
    assert (tmp_path / "bench.toml").is_dir()


# seed_project never overwrites, even in a race


def test_a_bench_that_appears_while_seeding_wins_and_stays_intact(
    tmp_path, monkeypatch
):
    parent, target = tmp_path / "p.toml", tmp_path / "g" / "bench.toml"
    save_project(parent, ProjectBench({"gate": role("smu1:a")}))
    theirs = ProjectBench({"gate": role("smu1:z", max_voltage=1.0)})
    save_project(tmp_path / "theirs.toml", theirs)
    wanted = (tmp_path / "theirs.toml").read_bytes()
    real = os.link

    def appears_first(source, destination, *args, **kwargs):
        target.write_bytes(wanted)  # another window saves its bench just now
        return real(source, destination, *args, **kwargs)

    monkeypatch.setattr(os, "link", appears_first)
    assert seed_project(target, [parent]) is None
    monkeypatch.undo()
    assert load_project(target) == theirs
    assert target.read_bytes() == wanted
    assert sorted(p.name for p in target.parent.iterdir()) == ["bench.toml"]


@pytest.mark.parametrize(
    "error", [OSError(errno.EPERM, "no hard links"), PermissionError(13, "denied")]
)
def test_seed_project_without_hard_links_still_creates_and_never_overwrites(
    tmp_path, monkeypatch, error
):
    parent, target = tmp_path / "p.toml", tmp_path / "g" / "bench.toml"
    project = ProjectBench({"gate": role("smu1:a", max_voltage=2.0)})
    save_project(parent, project)

    def no_links(source, destination, *args, **kwargs):
        raise error

    monkeypatch.setattr(os, "link", no_links)
    assert seed_project(target, [parent]) == parent
    assert load_project(target) == project
    assert target.read_bytes() == parent.read_bytes()
    assert [p.name for p in target.parent.iterdir()] == ["bench.toml"]
    mine = target.read_bytes()
    target.write_bytes(b"theirs")
    assert seed_project(target, [parent]) is None  # exists: untouched
    assert target.read_bytes() == b"theirs"
    target.unlink()
    # the file appears between the check and the create: it wins through the fallback
    real_open = open

    def appears(path, mode="r", *args, **kwargs):
        if "x" in mode and Path(path) == target:
            target.write_bytes(b"theirs")
        return real_open(path, mode, *args, **kwargs)

    monkeypatch.setattr("builtins.open", appears)
    assert seed_project(target, [parent]) is None
    monkeypatch.undo()
    assert target.read_bytes() == b"theirs"
    assert [p.name for p in target.parent.iterdir()] == ["bench.toml"]
    assert mine
