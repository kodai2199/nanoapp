"""M6.4 fix 3 (F4): damaged declarations are refused; list roles keep their indices."""

import pytest

from nanoapp_core import bench, declared

KIND = {"name": "volt", "label": "V", "methods": ["set"]}


def _driver(**extra):
    block = {
        "entry": "m:D",
        "format": 2,
        "kinds": [dict(KIND)],
        "channels": [{"name": "a", "kinds": ["volt"]}],
    }
    block.update(extra)
    return block


def _experiment(*roles):
    return {"entry": "m:E", "format": 2, "roles": list(roles)}


def _role(**extra):
    return {"name": "x", "kind": "volt", "methods": [], **extra}


# 2: a kind without methods


def test_a_format_two_kind_without_methods_is_damaged():
    block = _driver(kinds=[{"name": "volt", "label": "V"}])
    with pytest.raises(ValueError, match="volt.*methods"):
        declared.driver_decl(block)


# 3: damaged role and kind data


@pytest.mark.parametrize(
    "role, match",
    [
        (_role(min=5, max=1), "min"),
        (_role(min=-1), "min"),
        (_role(max=-1), "max"),
        (_role(shape="many"), "shape"),
        (_role(shape=["one"]), "shape"),
        (_role(name="x[0]"), "name"),
        (_role(name="x]"), "name"),
        (_role(name="[x"), "name"),
    ],
)
def test_damaged_roles_are_refused(role, match):
    with pytest.raises(ValueError, match=match):
        declared.role_decls(_experiment(role))


def test_duplicate_role_names_are_refused():
    with pytest.raises(ValueError, match="twice|duplicate"):
        declared.role_decls(_experiment(_role(), _role()))


def test_duplicate_channel_and_kind_names_are_refused():
    twice = [{"name": "a", "kinds": ["volt"]}] * 2
    with pytest.raises(ValueError, match="twice|duplicate"):
        declared.driver_decl(_driver(channels=twice))
    with pytest.raises(ValueError, match="twice|duplicate"):
        declared.driver_decl(_driver(kinds=[dict(KIND), dict(KIND)]))


@pytest.mark.parametrize("key", ["whole_instrument", "by_methods"])
@pytest.mark.parametrize("value", ["false", "true", 1, "", []])
def test_a_flag_must_be_a_boolean(key, value):
    block = _driver(kinds=[{**KIND, key: value}])
    with pytest.raises(ValueError, match=key):
        declared.driver_decl(block)


def test_boolean_flags_are_kept():
    block = _driver(kinds=[{**KIND, "whole_instrument": True, "by_methods": False}])
    kind = declared.driver_decl(block).kinds["volt"]
    assert kind.whole_instrument is True and kind.by_methods is False


def test_a_good_role_is_read():
    (item,) = declared.role_decls(
        _experiment(_role(name="src", shape="list", min=1, max=3))
    )
    assert (item.name, item.shape, item.min, item.max) == ("src", "list", 1, 3)


# 9: no cache that goes stale


def test_a_block_edited_in_place_is_read_again():
    block = _driver()
    assert declared.driver_decl(block).kinds["volt"].methods == ("set",)
    block["kinds"][0]["methods"] = ["set", "read"]
    assert declared.driver_decl(block).kinds["volt"].methods == ("set", "read")
    roles = _experiment(_role())
    assert declared.role_decls(roles)[0].min == 0
    roles["roles"][0]["min"] = 2
    assert declared.role_decls(roles)[0].min == 2


# 1 and 4: bench lists


def _instruments():
    one = bench.Instrument("smu", "drv", "ADDR", {}, {})
    return {"smu": one}


def test_a_missing_list_item_keeps_its_place():
    project = bench.ProjectBench(
        {
            "src": bench.ProjectRole(
                channels=(
                    bench.ProjectChannel("ghost:a"),
                    bench.ProjectChannel("smu:a", {"v": 1.0}),
                    bench.ProjectChannel("smu:b"),
                )
            )
        }
    )
    composed = bench.compose(_instruments(), project)
    built = composed.bench
    assert len(built.lists["src"]) == 3
    assert built.lists["src"][1:] == (("smu", "a"), ("smu", "b"))
    assert composed.missing == {"src[0]": "ghost"}
    assert built.absent == {"src[0]": "ghost"}
    # the limits of src[1] are smu:a's, not those of the shifted neighbour
    assert built.without_limits_at([built.lists["src"][1]]) == []
    assert built.without_limits_at([built.lists["src"][2]]) == ["smu:b"]
    assert built.without_limits_at([built.lists["src"][0]]) == []  # the absent one


def test_a_list_with_nothing_missing_has_no_absent():
    project = bench.ProjectBench(
        {"src": bench.ProjectRole(channels=(bench.ProjectChannel("smu:a"),))}
    )
    assert bench.compose(_instruments(), project).bench.absent == {}


def test_an_empty_list_role_survives_a_write_and_read(tmp_path):
    path = tmp_path / "bench.toml"
    project = bench.ProjectBench(
        {
            "empty": bench.ProjectRole(is_list=True),
            "gate": bench.ProjectRole("smu:a"),
            "none": bench.ProjectRole(),
        }
    )
    bench.save_project(path, project)
    assert "channels = []" in path.read_text()
    read = bench.load_project(path)
    assert read == project
    assert read.roles["empty"].is_list and not read.roles["none"].is_list
    composed = bench.compose(_instruments(), read)
    assert composed.bench.lists == {"empty": ()}
    assert composed.bench.roles == {"gate": ("smu", "a")}


def test_a_file_with_an_empty_list_is_a_list_role(tmp_path):
    path = tmp_path / "bench.toml"
    path.write_text("format = 2\n[roles.a]\nchannels = []\n[roles.b]\n")
    read = bench.load_project(path)
    assert read.roles["a"].is_list and not read.roles["b"].is_list
