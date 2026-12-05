"""The project's bench.toml with list roles: format 2, compose, writing back."""

import importlib.util
from pathlib import Path

import pytest

from nanoapp_core import bench

LIST = """\
format = 2

[roles.lockin]
channel = "lockin1:ref"

[[roles.sources.channels]]
channel = "lockin1:aux1"
limits = { max_level = 5.0, max_step = 0.1, step_delay = 0.05 }

[[roles.sources.channels]]
channel = "smu1:a"
limits = { max_voltage = 2.0 }
"""


def project(tmp_path, text):
    path = tmp_path / "bench.toml"
    path.write_text(text)
    return bench.load_project(path)


def instruments():
    return {
        "lockin1": bench.Instrument("lockin1", "sim-lock-in", "SIM830::1", {}, {}),
        "smu1": bench.Instrument("smu1", "sim-source-meter", "SIM::1", {}, {}),
    }


def test_format_is_two():
    assert bench.FORMAT == 2


def test_list_role_is_read(tmp_path):
    read = project(tmp_path, LIST)
    role = read.roles["sources"]
    assert role.channel is None
    assert [c.channel for c in role.channels] == ["lockin1:aux1", "smu1:a"]
    assert role.channels[0].limits == {
        "max_level": 5.0,
        "max_step": 0.1,
        "step_delay": 0.05,
    }
    assert read.roles["lockin"].channels == ()


def test_format_one_is_still_read_and_has_no_lists(tmp_path):
    read = project(tmp_path, 'format = 1\n[roles.a]\nchannel = "m:a"\n')
    assert read.roles["a"].channel == "m:a"
    with pytest.raises(bench.BenchError, match="channels"):
        project(tmp_path, "format = 1\n" + LIST.split("\n", 2)[2])


def test_empty_list_and_optional_without_channel(tmp_path):
    read = project(
        tmp_path, "format = 2\n[roles.sources]\nchannels = []\n[roles.meter]\n"
    )
    assert read.roles["sources"].channels == ()
    assert read.roles["meter"].channel is None


@pytest.mark.parametrize(
    "text, match",
    [
        ('[roles.a]\nchannel = "m:a"\nchannels = []\n', "channels"),
        (
            '[[roles.a.channels]]\nchannel = "m:a"\n[[roles.a.channels]]\n'
            'channel = "m:a"\n',
            "one channel never fills two roles",
        ),
        (
            '[roles.b]\nchannel = "m:a"\n[[roles.a.channels]]\nchannel = "m:a"\n',
            "one channel never fills two roles",
        ),
        ("[[roles.a.channels]]\nlimits = {}\n", "channel"),
        ('[[roles.a.channels]]\nchannel = "m:a"\nwhat = 1\n', "what"),
    ],
)
def test_bad_list_roles_are_refused(tmp_path, text, match):
    with pytest.raises(bench.BenchError, match=match):
        project(tmp_path, "format = 2\n" + text)


def test_compose_gives_each_list_channel_its_limits(tmp_path):
    composed = bench.compose(instruments(), project(tmp_path, LIST))
    built = composed.bench
    assert built.roles == {"lockin": ("lockin1", "ref")}
    assert built.lists == {"sources": (("lockin1", "aux1"), ("smu1", "a"))}
    assert built.instruments["lockin1"].limits_for("aux1")["max_level"] == 5.0
    assert built.instruments["smu1"].limits_for("a") == {"max_voltage": 2.0}
    assert built.without_limits_at(
        [*built.lists["sources"], built.roles["lockin"]]
    ) == ["lockin1:ref"]


def test_without_limits_at_judges_the_pairs_it_is_given_in_any_order(tmp_path):
    composed = bench.compose(instruments(), project(tmp_path, LIST))
    built = composed.bench
    pairs = [("smu1", "a"), ("lockin1", "ref"), ("smu1", "a")]
    assert built.without_limits_at(pairs) == ["lockin1:ref"]
    assert built.without_limits_at([("lockin1", "aux1"), ("smu1", "a")]) == []
    assert built.without_limits_at([]) == []


def test_compose_refuses_one_channel_in_two_roles_by_alias(tmp_path):
    ins = instruments()
    ins["lockin1"] = bench.Instrument(
        "lockin1", "sim-lock-in", "SIM830::1", {}, {}, aliases=("old",)
    )
    text = LIST + '\n[roles.extra]\nchannel = "old:aux1"\n'
    with pytest.raises(bench.BenchError, match="one channel never fills two roles"):
        bench.compose(ins, project(tmp_path, text))


def test_compose_keeps_a_list_channel_whose_instrument_is_missing(tmp_path):
    ins = instruments()
    del ins["smu1"]
    composed = bench.compose(ins, project(tmp_path, LIST))
    # the item keeps its index, as the name written, and is marked absent
    assert composed.bench.lists == {"sources": (("lockin1", "aux1"), ("smu1", "a"))}
    assert composed.bench.absent == {"sources[1]": "smu1"}
    assert composed.missing == {"sources[1]": "smu1"}


def test_format_two_only_when_a_list_is_written(tmp_path):
    path = tmp_path / "out" / "bench.toml"
    plain = bench.ProjectBench({"a": bench.ProjectRole("m:a", {"max_voltage": 1.0})})
    bench.save_project(path, plain)
    assert path.read_text().startswith("format = 1\n")
    listed = bench.load_project(_write(tmp_path, LIST))
    bench.save_project(path, listed)
    assert path.read_text().startswith("format = 2\n")
    assert bench.load_project(path) == listed


def _write(tmp_path, text):
    path = tmp_path / "src.toml"
    path.write_text(text)
    return path


# blockers per role shape (R4)

from nanoapp_core import plugins  # noqa: E402
from nanoapp_core.experiments import Blocker, blockers  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "experiments_helpers", Path(__file__).with_name("test_experiments.py")
)
_helpers = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_helpers)
make, role, view = _helpers.make, _helpers.role, _helpers.view


def entry_with(tmp_path, roles):
    block = {
        "entry": "demo_mod:demo",
        "kind": "experiment",
        "format": 2,
        "name": "Demo",
        "roles": roles,
        "columns": [{"name": "vg", "unit": "V"}],
        "plots": [["vg", "vg"]],
        "in_name": [],
        "parameters": [],
    }
    make(tmp_path, "demo", [block], sync=False)
    text = (tmp_path / "demo" / "pyproject.toml").read_text()
    from nanoapp_sdk import manifest

    (tmp_path / "demo" / "pyproject.toml").write_text(
        text + "\n" + manifest.render([block])
    )
    (found,) = plugins.find([tmp_path])
    return found.entries[0]


def codes(entry, v):
    return [b.code for b in blockers(entry, v, prepared=lambda _: True)]


def item(role_name, i, channel="smu1:a", **kw):
    return role(
        name=f"{role_name}[{i}]", channel=channel, role=role_name, index=i, **kw
    )


LIST_ROLE = {"name": "src", "kind": "SourceMeter", "methods": [], "shape": "list"}
OPTIONAL = {"name": "meter", "kind": "Voltmeter", "methods": [], "shape": "optional"}
ONE = {"name": "gate", "kind": "SourceMeter", "methods": []}


def test_an_optional_role_with_no_channel_or_no_entry_blocks_nothing(tmp_path):
    entry = entry_with(tmp_path, [OPTIONAL])
    assert codes(entry, view(roles=[])) == []
    assert (
        codes(entry, view(roles=[role(name="meter", kind="Voltmeter", channel=None)]))
        == []
    )


def test_an_optional_role_that_is_there_is_checked_like_a_single_one(tmp_path):
    entry = entry_with(tmp_path, [OPTIONAL])
    given = role(name="meter", kind="Voltmeter", limits_state="none")
    assert codes(entry, view(roles=[given])) == ["no-limits"]
    other = role(name="meter", kind="SourceMeter")
    assert codes(entry, view(roles=[other])) == ["wrong-kind"]


def test_every_channel_of_a_list_is_checked_and_named_by_index(tmp_path):
    entry = entry_with(tmp_path, [LIST_ROLE])
    roles = [item("src", 0), item("src", 1, limits_state="none")]
    found = blockers(entry, view(roles=roles), prepared=lambda _: True)
    assert found == (Blocker("no-limits", ("src[1]",)),)


def test_a_list_too_short_or_too_long(tmp_path):
    short = entry_with(tmp_path, [{**LIST_ROLE, "min": 2}])
    (found,) = blockers(short, view(roles=[item("src", 0)]), prepared=lambda _: True)
    assert found == Blocker("list-too-short", ("src", 1, 2))
    assert codes(short, view(roles=[])) == ["list-too-short"]


def test_a_list_too_long(tmp_path):
    entry = entry_with(tmp_path, [{**LIST_ROLE, "max": 1}])
    roles = [item("src", 0), item("src", 1)]
    (found,) = blockers(entry, view(roles=roles), prepared=lambda _: True)
    assert found == Blocker("list-too-long", ("src", 2, 1))


def test_a_list_of_none_is_fine_when_min_is_zero(tmp_path):
    entry = entry_with(tmp_path, [LIST_ROLE])
    assert codes(entry, view(roles=[])) == []
    assert codes(entry, view(roles=[role(name="src", channel=None)])) == []


def test_the_wrong_shape_is_a_blocker(tmp_path):
    listed = entry_with(tmp_path, [LIST_ROLE])
    (found,) = blockers(listed, view(roles=[role(name="src")]), prepared=lambda _: True)
    assert found == Blocker("wrong-shape", ("src", "list"))
    tmp = tmp_path / "other"
    tmp.mkdir()
    single = entry_with(tmp, [{**ONE, "name": "gate"}])
    (found,) = blockers(single, view(roles=[item("gate", 0)]), prepared=lambda _: True)
    assert found == Blocker("wrong-shape", ("gate", "one"))
