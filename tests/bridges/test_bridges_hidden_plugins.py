"""A hidden plugin is not offered to the bench, but stays in the Plugins list (M7 step 6b; R6)."""

from __future__ import annotations

from nanoapp_core import plugins as core_plugins

from tests.bridges_support import until
from tests.plugins_support import PluginsSet, make_plugin
from tests.run_support import open_project

pytest_plugins = ("tests.bridges_support", "tests.run_support", "tests.plugins_support")


def names_of(folders: list) -> list[str]:
    return [p.name for p in core_plugins.find(folders)]


def test_the_bench_is_given_no_hidden_plugin_and_the_list_still_has_it(
    plugins_set: PluginsSet,
) -> None:
    ps = plugins_set
    make_plugin(ps.shipped / "alpha", "alpha")
    make_plugin(ps.shipped / "beta", "beta")
    ps.plugins.refresh()
    ps.plugins.hide(ps.item("alpha")["path"], True)
    assert ps.names() == ["alpha", "beta"] and ps.item("alpha")["hidden"] is True
    assert ps.item("beta")["hidden"] is False

    open_project(ps.rs)
    until(lambda: ps.rs.live.made, what="the live bench")
    assert [p.name for p in ps.rs.live.live.kwargs["plugins"]] == ["beta"]
    assert names_of(ps.rs.controls.control.folders) == ["beta"]
    assert [item["name"] for item in ps.plugins.items] == ["alpha", "beta"]


def test_showing_it_again_offers_it_again(plugins_set: PluginsSet) -> None:
    ps = plugins_set
    make_plugin(ps.shipped / "alpha", "alpha")
    make_plugin(ps.shipped / "beta", "beta")
    ps.plugins.refresh()
    ps.plugins.hide(ps.item("alpha")["path"], True)
    ps.plugins.hide(ps.item("alpha")["path"], False)
    open_project(ps.rs)
    until(lambda: ps.rs.live.made, what="the live bench")
    assert [p.name for p in ps.rs.live.live.kwargs["plugins"]] == ["alpha", "beta"]
    assert names_of(ps.rs.controls.control.folders) == ["alpha", "beta"]


def test_the_places_shown_to_the_user_keep_the_folder_of_a_hidden_plugin(
    plugins_set: PluginsSet,
) -> None:
    ps = plugins_set
    make_plugin(ps.shipped / "alpha", "alpha")
    ps.plugins.refresh()
    ps.plugins.hide(ps.item("alpha")["path"], True)
    assert str(ps.shipped) in ps.rs.experiments.pluginFolders
