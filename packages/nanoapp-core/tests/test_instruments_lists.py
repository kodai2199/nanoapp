"""The project's instruments.toml with list roles: format 2, compose, writing back."""

from core_support.rolespec import Role, RoleChannel, Roles, compose
import pytest
from nanoapp_sdk.spec import FORMAT

from nanoapp_core import instrument_files, plugins

from nanoapp_core.experiments import blockers

from core_support.instruments_views import make, role, view
from nanoapp_sdk.problem import Problem

LIST = Roles(
    {
        "lockin": Role("lockin1:ref"),
        "sources": Role(
            channels=(
                RoleChannel(
                    "lockin1:aux1",
                    {"max_level": 5.0, "max_step": 0.1, "step_delay": 0.05},
                ),
                RoleChannel("smu1:a", {"max_voltage": 2.0}),
            )
        ),
    }
)


def instruments():
    return {
        "lockin1": instrument_files.Instrument(
            "lockin1", "sim-lock-in", "SIM830::1", {}, {}
        ),
        "smu1": instrument_files.Instrument(
            "smu1", "sim-source-meter", "SIM::1", {}, {}
        ),
    }


def test_compose_gives_each_list_channel_its_limits():
    composed = compose(instruments(), LIST)
    built = composed.instruments
    assert built.roles == {"lockin": ("lockin1", "ref")}
    assert built.lists == {"sources": (("lockin1", "aux1"), ("smu1", "a"))}
    assert built.instruments["lockin1"].limits_for("aux1")["max_level"] == 5.0
    assert built.instruments["smu1"].limits_for("a") == {"max_voltage": 2.0}
    assert built.without_limits_at(
        [*built.lists["sources"], built.roles["lockin"]]
    ) == ["lockin1:ref"]


def test_without_limits_at_judges_the_pairs_it_is_given_in_any_order():
    composed = compose(instruments(), LIST)
    built = composed.instruments
    pairs = [("smu1", "a"), ("lockin1", "ref"), ("smu1", "a")]
    assert built.without_limits_at(pairs) == ["lockin1:ref"]
    assert built.without_limits_at([("lockin1", "aux1"), ("smu1", "a")]) == []
    assert built.without_limits_at([]) == []


def test_compose_refuses_one_channel_in_two_roles_by_alias():
    ins = instruments()
    ins["lockin1"] = instrument_files.Instrument(
        "lockin1", "sim-lock-in", "SIM830::1", {}, {}, aliases=("old",)
    )
    roles = Roles({**LIST.roles, "extra": Role("old:aux1")})
    with pytest.raises(
        instrument_files.InstrumentsError, match="one channel never fills two roles"
    ):
        compose(ins, roles)


def test_compose_keeps_a_list_channel_whose_instrument_is_missing():
    ins = instruments()
    del ins["smu1"]
    composed = compose(ins, LIST)
    # the item keeps its index, as the name written, and is marked absent
    assert composed.instruments.lists == {
        "sources": (("lockin1", "aux1"), ("smu1", "a"))
    }
    assert composed.instruments.absent == {"sources[1]": "smu1"}
    assert composed.missing == {"sources[1]": "smu1"}


def _write(tmp_path, text):
    path = tmp_path / "src.toml"
    path.write_text(text)
    return path


# blockers per role shape (R4)


def entry_with(tmp_path, roles):
    block = {
        "entry": "demo_mod:demo",
        "kind": "experiment",
        "format": FORMAT,
        "name": "Demo",
        "roles": roles,
        "columns": [{"name": "vg", "unit": "V"}],
        "plots": [["vg", "vg"]],
        "in_name": [],
        "parameters": [],
    }
    make(tmp_path, "demo", [block], sync=False)
    text = (tmp_path / "demo" / "pyproject.toml").read_text()
    from nanoapp_sdk.tooling import manifest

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


def test_a_list_too_short_or_too_long(tmp_path):
    short = entry_with(tmp_path, [{**LIST_ROLE, "min": 2}])
    (found,) = blockers(short, view(roles=[item("src", 0)]), prepared=lambda _: True)
    assert found == Problem("list-too-short", {"role": "src", "have": 1, "min": 2})
    assert codes(short, view(roles=[])) == ["list-too-short"]


def test_a_list_of_none_is_fine_when_min_is_zero(tmp_path):
    entry = entry_with(tmp_path, [LIST_ROLE])
    assert codes(entry, view(roles=[])) == []
    assert codes(entry, view(roles=[role(name="src", channel=None)])) == []


def test_the_wrong_shape_is_a_blocker(tmp_path):
    listed = entry_with(tmp_path, [LIST_ROLE])
    (found,) = blockers(listed, view(roles=[role(name="src")]), prepared=lambda _: True)
    assert found == Problem("wrong-shape", {"role": "src", "shape": "list"})
    tmp = tmp_path / "other"
    tmp.mkdir()
    single = entry_with(tmp, [{**ONE, "name": "gate"}])
    (found,) = blockers(single, view(roles=[item("gate", 0)]), prepared=lambda _: True)
    assert found == Problem("wrong-shape", {"role": "gate", "shape": "one"})


# 1 and 4: instruments lists


def _instruments():
    one = instrument_files.Instrument("smu", "drv", "ADDR", {}, {})
    return {"smu": one}


def test_a_missing_list_item_keeps_its_place():
    project = Roles(
        {
            "src": Role(
                channels=(
                    RoleChannel("ghost:a"),
                    RoleChannel("smu:a", {"v": 1.0}),
                    RoleChannel("smu:b"),
                )
            )
        }
    )
    composed = compose(_instruments(), project)
    built = composed.instruments
    assert len(built.lists["src"]) == 3
    assert built.lists["src"][1:] == (("smu", "a"), ("smu", "b"))
    assert composed.missing == {"src[0]": "ghost"}
    assert built.absent == {"src[0]": "ghost"}
    # the limits of src[1] are smu:a's, not those of the shifted neighbour
    assert built.without_limits_at([built.lists["src"][1]]) == []
    assert built.without_limits_at([built.lists["src"][2]]) == ["smu:b"]
    assert built.without_limits_at([built.lists["src"][0]]) == []  # the absent one


def test_a_list_with_nothing_missing_has_no_absent():
    project = Roles({"src": Role(channels=(RoleChannel("smu:a"),))})
    assert compose(_instruments(), project).instruments.absent == {}


def test_an_empty_list_role_is_a_list_and_a_role_without_a_channel_is_not():
    project = Roles(
        {"empty": Role(is_list=True), "gate": Role("smu:a"), "none": Role()}
    )
    composed = compose(_instruments(), project)
    assert composed.instruments.lists == {"empty": ()}
    assert composed.instruments.roles == {"gate": ("smu", "a")}
