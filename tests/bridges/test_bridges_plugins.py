"""The Plugins bridge: the list, and what is done on the spot (M7 step 6a; spec R4 to R6)."""

from __future__ import annotations

from pathlib import Path

import pytest
from nanoapp_core import environments, sources
from nanoapp_core.sources import Source

from nanoapp.bridges import register
from nanoapp.bridges.plugins import Plugins, newest_tag
from tests.bridges_support import until
from tests.plugins_support import PluginsSet, make_plugin, use
from tests.queue_support import make_queue_view
from tests.run_support import open_project

pytest_plugins = ("tests.bridges_support", "tests.run_support", "tests.plugins_support")


def record(settings: Path, *found: Source) -> None:
    """Write `plugins.toml` as the core would, for what a test needs on record."""
    sources._write(settings, list(found))


def test_nothing_is_listed_when_nothing_is_there(plugins_set: PluginsSet) -> None:
    assert plugins_set.plugins.items == []
    assert plugins_set.plugins.busy is False and plugins_set.plugins.message == {}


def test_every_kind_of_source_is_listed_with_its_fields(
    plugins_set: PluginsSet, tmp_path: Path
) -> None:
    ps = plugins_set
    make_plugin(ps.shipped / "alpha", "alpha", "0.7.0")
    make_plugin(ps.settings / "plugins" / "gamma_tool", "gamma_tool", "1.2.3")
    make_plugin(ps.settings / "plugins" / "delta", "delta", "2.0.0")
    mine = make_plugin(tmp_path / "lab" / "my-sweep", "my-sweep", "0.1.0")
    record(
        ps.settings,
        Source(
            "git", ps.settings / "plugins" / "delta", "https://example.org/d.git", "v2"
        ),
        Source("folder", mine),
    )
    ps.plugins.refresh()
    assert [i["label"] for i in ps.plugins.items] == [
        "Alpha",
        "Delta",
        "Gamma tool",
        "My sweep",
    ]
    kinds = {i["name"]: i["sourceKind"] for i in ps.plugins.items}
    assert kinds == {
        "alpha": "shipped",
        "delta": "git",
        "gamma_tool": "user",
        "my-sweep": "folder",
    }
    delta = ps.item("delta")
    assert delta == {
        "name": "delta",
        "label": "Delta",
        "version": "2.0.0",
        "sourceKind": "git",
        "path": str(ps.settings / "plugins" / "delta"),
        "url": "https://example.org/d.git",
        "ref": "v2",
        "hidden": False,
        "systems": delta["systems"],
        "problem": "",
        "problemCode": "",
        "problemFacts": {},
        "notes": [],
        "env": "to-prepare",
        "envCause": "",
        "envDetail": "",
        "updateTo": "",
    }
    assert isinstance(delta["systems"], list)
    assert ps.item("my-sweep")["path"] == str(mine.resolve())
    assert ps.item("alpha")["url"] == "" and ps.item("alpha")["ref"] == ""


def test_a_checkout_lists_its_own_plugins_and_not_the_installed_ones(
    plugins_set: PluginsSet, tmp_path: Path
) -> None:
    ps = plugins_set
    make_plugin(ps.shipped / "alpha", "alpha")
    root = tmp_path / "app"
    make_plugin(root / "plugins" / "beta", "beta", "0.3.0")
    ps.rs.base.context.app_root = root
    ps.plugins.refresh()
    assert [(i["name"], i["sourceKind"]) for i in ps.plugins.items] == [
        ("beta", "checkout")
    ]


def test_a_plugin_that_cannot_be_used_is_listed_with_its_problem(
    plugins_set: PluginsSet,
) -> None:
    ps = plugins_set
    broken = make_plugin(ps.shipped / "broken", "broken")
    (broken / "pyproject.toml").write_text(
        "[tool.nanoapp]\nentries = 3\n", encoding="utf-8"
    )
    (ps.shipped / "notes").mkdir()
    (ps.shipped / "notes" / "pyproject.toml").write_text(
        '[project]\nname = "notes"\n', encoding="utf-8"
    )
    ps.plugins.refresh()
    # a folder without [tool.nanoapp] is no plugin at all
    (found,) = ps.plugins.items
    assert found["name"] == "broken" and found["problem"]
    # the sentence stays; the code and the facts let the screen word it in its own language
    assert found["problemCode"] == "manifest"
    assert found["problemFacts"] == {"detail": found["problem"]}


def test_the_environment_state_is_ready_to_prepare_or_failed(
    plugins_set: PluginsSet, monkeypatch: pytest.MonkeyPatch
) -> None:
    ps = plugins_set
    make_plugin(ps.shipped / "alpha", "alpha")
    make_plugin(ps.shipped / "beta", "beta")
    ps.plugins.refresh()
    assert {i["name"]: i["env"] for i in ps.plugins.items} == {
        "alpha": "to-prepare",
        "beta": "to-prepare",
    }
    monkeypatch.setattr(environments, "is_ready", lambda name, folder: name == "alpha")
    ps.plugins.refresh()
    assert ps.item("alpha")["env"] == "ready" and ps.item("beta")["env"] == "to-prepare"
    ps.plugins._failed[ps.item("beta")["path"]] = (
        "build-failed",
        "error: no such thing",
    )
    ps.plugins.refresh()
    assert ps.item("beta")["env"] == "failed"
    assert ps.item("beta")["envCause"] == "build-failed"
    assert (
        ps.item("beta")["envDetail"] == "error: no such thing"
    )  # the tool's words only


def test_refresh_tells_only_when_the_list_changed(plugins_set: PluginsSet) -> None:
    ps = plugins_set
    told: list[int] = []
    ps.plugins.itemsChanged.connect(lambda: told.append(1))
    ps.plugins.refresh()
    assert told == []
    make_plugin(ps.shipped / "alpha", "alpha")
    ps.plugins.refresh()
    assert told == [1] and ps.names() == ["alpha"]
    ps.plugins.refresh()
    assert told == [1]


def test_the_newest_tag_is_the_highest_by_its_numbers() -> None:
    assert newest_tag(["v0.9", "v0.10", "v0.2.1", "latest"]) == "v0.10"
    assert newest_tag(["v1.0.0", "v1.0.1"]) == "v1.0.1"
    assert newest_tag(["nightly", "stable"]) == "" and newest_tag([]) == ""


# --- add from a folder, forget -------------------------------------------------------------


def test_a_folder_is_added_where_it_is_and_forgotten_without_touching_it(
    plugins_set: PluginsSet, tmp_path: Path
) -> None:
    ps = plugins_set
    mine = make_plugin(tmp_path / "lab" / "mine", "mine")
    ps.plugins.addFolder(str(mine))
    assert ps.done == [("addFolder", str(mine))] and ps.seen == []
    assert ps.item("mine")["sourceKind"] == "folder"
    assert sources.read(ps.settings) == [Source("folder", mine)]
    ps.plugins.forget(ps.item("mine")["path"])
    assert ps.done[-1][0] == "forget" and ps.names() == []
    assert (mine / "pyproject.toml").is_file()  # the folder is never touched
    assert sources.read(ps.settings) == []


def test_a_folder_that_cannot_be_added_is_refused_and_left_off_the_record(
    plugins_set: PluginsSet, tmp_path: Path
) -> None:
    ps = plugins_set
    empty = tmp_path / "empty"
    empty.mkdir()
    ps.plugins.addFolder(str(empty))
    assert ps.seen[-1][0] == "no-manifest"
    broken = make_plugin(tmp_path / "broken", "broken")
    (broken / "pyproject.toml").write_text("[tool.nanoapp]\nentries = 3\n", "utf-8")
    ps.plugins.addFolder(str(broken))
    assert ps.seen[-1][0] == "bad-manifest" and ps.seen[-1][1]
    ps.plugins.addFolder(str(tmp_path / "missing"))
    assert ps.seen[-1][0] == "not-found"
    assert [code for code, _ in ps.seen] == ["no-manifest", "bad-manifest", "not-found"]
    assert sources.read(ps.settings) == [] and ps.names() == []
    mine = make_plugin(tmp_path / "mine", "mine")
    ps.plugins.addFolder(str(mine))
    ps.plugins.addFolder(str(mine))
    assert ps.seen[-1][0] == "exists" and ps.names() == ["mine"]
    assert ps.done == [("addFolder", str(mine))]


def test_a_refusal_is_the_message_until_the_next_action(
    plugins_set: PluginsSet, tmp_path: Path
) -> None:
    ps = plugins_set
    told: list[int] = []
    ps.plugins.messageChanged.connect(lambda: told.append(1))
    ps.plugins.addFolder(str(tmp_path / "missing"))
    assert ps.plugins.message == {
        "action": "addFolder",
        "code": "not-found",
        "detail": ps.plugins.message["detail"],
    }
    assert str(tmp_path / "missing") in ps.plugins.message["detail"]
    ps.plugins.addFolder(str(make_plugin(tmp_path / "ok", "ok")))
    assert ps.plugins.message == {} and told == [1, 1]


def test_forget_is_for_folder_plugins_and_never_for_the_apps_own(
    plugins_set: PluginsSet,
) -> None:
    ps = plugins_set
    make_plugin(ps.shipped / "alpha", "alpha")
    make_plugin(ps.settings / "plugins" / "delta", "delta")
    record(ps.settings, Source("git", ps.settings / "plugins" / "delta", "u", ""))
    ps.plugins.refresh()
    ps.plugins.forget(ps.item("alpha")["path"])
    assert ps.seen[-1][0] == "shipped"
    ps.plugins.forget(ps.item("delta")["path"])
    assert ps.seen[-1][0] == "not-folder"
    ps.plugins.forget(str(ps.settings / "nowhere"))
    assert ps.seen[-1][0] == "not-found"
    assert ps.names() == ["alpha", "delta"] and ps.done == []


# --- hide ----------------------------------------------------------------------------------


def test_a_shipped_plugin_is_hidden_and_shown_again(plugins_set: PluginsSet) -> None:
    ps = plugins_set
    make_plugin(ps.shipped / "alpha", "alpha")
    ps.plugins.refresh()
    path = ps.item("alpha")["path"]
    ps.plugins.hide(path, True)
    assert (
        ps.item("alpha")["hidden"] is True
        and ps.item("alpha")["sourceKind"] == "shipped"
    )
    assert [s.hidden for s in sources.read(ps.settings)] == [True]
    ps.plugins.hide(path, False)
    assert ps.item("alpha")["hidden"] is False and sources.read(ps.settings) == []
    assert [action for action, _ in ps.done] == ["hide", "hide"]
    ps.plugins.hide(str(ps.settings / "nowhere"), True)
    assert ps.seen == [("not-found", str(ps.settings / "nowhere"))]


def test_a_folder_plugin_keeps_its_record_when_hidden(
    plugins_set: PluginsSet, tmp_path: Path
) -> None:
    ps = plugins_set
    mine = make_plugin(tmp_path / "mine", "mine")
    ps.plugins.addFolder(str(mine))
    ps.plugins.hide(ps.item("mine")["path"], True)
    (source,) = sources.read(ps.settings)
    assert source.kind == "folder" and source.hidden
    assert (
        ps.item("mine")["hidden"] is True and ps.item("mine")["sourceKind"] == "folder"
    )


# --- remove --------------------------------------------------------------------------------


def clone_on_record(ps: PluginsSet, name: str = "delta") -> Path:
    folder = make_plugin(ps.settings / "plugins" / name, name)
    record(ps.settings, Source("git", folder, "https://example.org/d.git", ""))
    ps.plugins.refresh()
    return folder


def test_a_git_plugin_is_removed_to_the_trash_and_off_the_record(
    plugins_set: PluginsSet, trashed: list[Path]
) -> None:
    ps = plugins_set
    folder = clone_on_record(ps)
    ps.plugins.remove(ps.item("delta")["path"])
    ps.settle()  # a job
    assert ps.done == [("remove", str(folder))] and ps.names() == []
    assert [t.name.split("-", 1)[1] for t in trashed] == ["delta"]
    assert not folder.exists() and sources.read(ps.settings) == []


def test_a_plugin_the_trash_refuses_stays(
    plugins_set: PluginsSet, refusing_trash: list[Path]
) -> None:
    ps = plugins_set
    folder = clone_on_record(ps)
    ps.plugins.remove(str(folder))
    ps.settle()  # a job
    assert ps.seen == [("trash-failed", "no trash here")]
    assert (
        ps.names() == ["delta"]
        and folder.is_dir()
        and len(sources.read(ps.settings)) == 1
    )


def test_remove_is_for_git_plugins_and_never_for_the_apps_own(
    plugins_set: PluginsSet, tmp_path: Path, trashed: list[Path]
) -> None:
    ps = plugins_set
    make_plugin(ps.shipped / "alpha", "alpha")
    mine = make_plugin(tmp_path / "mine", "mine")
    ps.plugins.addFolder(str(mine))
    ps.plugins.remove(ps.item("alpha")["path"])
    ps.settle()  # a job
    assert ps.seen[-1][0] == "shipped"
    ps.plugins.remove(ps.item("mine")["path"])
    ps.settle()  # a job
    assert ps.seen[-1][0] == "not-git"
    ps.plugins.remove(str(tmp_path / "nowhere"))
    ps.settle()  # a job
    assert ps.seen[-1][0] == "not-found"
    assert trashed == [] and mine.is_dir()


# --- show the folder -----------------------------------------------------------------------


def test_a_listed_folder_is_shown_and_no_other(
    plugins_set: PluginsSet, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from nanoapp.bridges import settings

    folder_opened: list[Path] = []
    monkeypatch.setattr(
        settings, "open_folder", lambda folder: folder_opened.append(folder) or True
    )
    ps = plugins_set
    make_plugin(ps.shipped / "alpha", "alpha")
    ps.plugins.refresh()
    path = ps.item("alpha")["path"]
    ps.plugins.showFolder(path)
    assert folder_opened == [Path(path)] and ps.done == [("showFolder", path)]
    ps.plugins.showFolder(str(tmp_path))
    assert ps.seen == [("not-found", str(tmp_path))] and len(folder_opened) == 1


def test_a_file_manager_that_does_not_open_is_an_os_error(
    plugins_set: PluginsSet, monkeypatch: pytest.MonkeyPatch
) -> None:
    from nanoapp.bridges import settings

    ps = plugins_set
    make_plugin(ps.shipped / "alpha", "alpha")
    ps.plugins.refresh()
    monkeypatch.setattr(settings, "open_folder", lambda folder: False)
    ps.plugins.showFolder(ps.item("alpha")["path"])
    assert ps.seen[0][0] == "os-error"


# --- in use --------------------------------------------------------------------------------


@pytest.mark.parametrize("queued", [False, True], ids=["a run", "a queued entry"])
def test_nothing_changes_while_a_run_or_a_queued_entry_uses_the_plugin(
    plugins_set: PluginsSet, tmp_path: Path, trashed: list[Path], queued: bool
) -> None:
    ps = plugins_set
    mine = make_plugin(tmp_path / "mine", "mine")
    make_plugin(ps.shipped / "plug", "plug")
    clone = make_plugin(ps.settings / "plugins" / "gitted", "gitted")
    record(
        ps.settings,
        Source("folder", mine),
        Source("git", clone, "https://example.org/g.git", ""),
    )
    ps.plugins.refresh()
    open_project(ps.rs)
    until(lambda: ps.rs.base.bench.hub.queue is not None, what="the queue")
    use(ps.rs, "plug:mod:exp", queued=queued)
    for name, slot, args in (
        ("plug", ps.plugins.hide, (True,)),
        ("plug", ps.plugins.prepare, ()),
    ):
        slot(ps.item(name)["path"], *args)
        assert ps.seen[-1] == ("in-use", "plug")
    use(ps.rs, "mine:mod:exp", queued=queued)
    ps.plugins.forget(ps.item("mine")["path"])
    assert ps.seen[-1] == ("in-use", "mine")
    use(ps.rs, "gitted:mod:exp", queued=queued)
    ps.plugins.remove(ps.item("gitted")["path"])
    assert ps.seen[-1] == ("in-use", "gitted")
    ps.plugins.update(ps.item("gitted")["path"])
    assert ps.seen[-1] == ("in-use", "gitted")
    assert ps.done == [] and trashed == [] and clone.is_dir()
    assert len(sources.read(ps.settings)) == 2 and ps.plugins.busy is False
    # another plugin is free, and so is this one once the run is over
    use(ps.rs, "other:mod:exp", queued=queued)
    ps.plugins.hide(ps.item("plug")["path"], True)
    assert ps.done == [("hide", ps.item("plug")["path"])]


def test_a_run_whose_request_is_not_known_holds_every_plugin(
    plugins_set: PluginsSet,
) -> None:
    ps = plugins_set
    make_plugin(ps.shipped / "alpha", "alpha")
    ps.plugins.refresh()
    open_project(ps.rs)
    ps.rs.controls.control.show(busy=True, state="running", run="r1", started=1.0)
    ps.plugins.hide(ps.item("alpha")["path"], True)
    assert ps.seen == [("in-use", "alpha")]


def test_an_instrument_a_run_holds_keeps_the_plugin_of_its_driver(
    plugins_set: PluginsSet,
) -> None:
    from dataclasses import replace

    from tests.bridges_support import blank_view

    ps = plugins_set
    make_plugin(ps.shipped / "simmeter", "simmeter")
    ps.plugins.refresh()
    open_project(ps.rs)
    hub = ps.rs.base.bench.hub
    live = ps.rs.live.live
    held = replace(_instrument("smu1", "simmeter:sim:Meter"), in_use=True)
    live.current = blank_view(instruments=(held,))
    use(ps.rs, "other:mod:exp")
    assert hub.uses_plugin("simmeter") is True
    live.current = blank_view(instruments=(replace(held, in_use=False),))
    assert hub.uses_plugin("simmeter") is False


def _instrument(name: str, driver: str):
    from nanoapp_core.live.views import InstrumentView

    return InstrumentView(
        name=name,
        driver=driver,
        driver_name="Meter",
        address="a",
        simulated=True,
        state="connected",
        reason=None,
        identity=None,
        channels=("a",),
        in_use=False,
        problem=None,
    )


# --- the bench reads the plugins again -------------------------------------------------------


def test_the_experiments_are_read_again_after_a_change(
    plugins_set: PluginsSet,
) -> None:
    ps = plugins_set
    make_plugin(ps.shipped / "alpha", "alpha")
    ps.plugins.refresh()
    first = open_project(ps.rs)
    ps.plugins.hide(ps.item("alpha")["path"], True)
    # the folders the bench reads changed (the hidden plugin's is left out): a control made again
    until(
        lambda: (
            len(ps.rs.controls.made) == 2 and ps.rs.controls.control.called("offers")
        ),
        what="the offers read again",
    )
    assert first.closed


def test_a_control_made_for_old_folders_is_replaced_when_a_folder_is_added(
    plugins_set: PluginsSet, tmp_path: Path
) -> None:
    ps = plugins_set
    first = open_project(ps.rs)
    mine = make_plugin(tmp_path / "mine", "mine")
    ps.plugins.addFolder(str(mine))
    until(lambda: len(ps.rs.controls.made) == 2, what="the control made again")
    second = ps.rs.controls.control
    assert mine.resolve() in [Path(f).resolve() for f in second.folders]
    assert mine.resolve() not in [Path(f).resolve() for f in first.folders]
    assert first.closed and not second.closed
    # a hidden folder plugin is left out of the folders: a control made again
    ps.plugins.hide(ps.item("mine")["path"], True)
    until(lambda: len(ps.rs.controls.made) == 3, what="the control made again")
    third = ps.rs.controls.control
    assert mine.resolve() not in [Path(f).resolve() for f in third.folders]


def test_a_control_is_kept_while_a_run_goes_or_an_entry_waits(
    plugins_set: PluginsSet, tmp_path: Path
) -> None:
    ps = plugins_set
    open_project(ps.rs)
    until(lambda: ps.rs.base.bench.hub.queue is not None, what="the queue")
    use(ps.rs, "plug:mod:exp", queued=True)
    ps.plugins.addFolder(str(make_plugin(tmp_path / "one", "one")))
    assert len(ps.rs.controls.made) == 1 and ps.names() == ["one"]
    use(ps.rs, "plug:mod:exp")
    ps.rs.base.bench.hub.queue.current = make_queue_view()  # none waits, a run goes
    ps.plugins.addFolder(str(make_plugin(tmp_path / "two", "two")))
    assert len(ps.rs.controls.made) == 1 and ps.names() == ["one", "two"]


# --- the app's bridges ---------------------------------------------------------------------


def test_register_builds_the_plugins_bridge_and_close_ends_it(
    qapp, context, tmp_path: Path
) -> None:
    made = register(context, tmp_path / "i18n")
    assert isinstance(made.plugins, Plugins)
    made.close()
    assert made.plugins._shut


def test_the_environment_of_a_plugin_prepared_elsewhere_shows_here(
    plugins_set: PluginsSet, monkeypatch: pytest.MonkeyPatch
) -> None:
    ps = plugins_set
    make_plugin(ps.shipped / "alpha", "alpha")
    ps.plugins.refresh()
    assert ps.item("alpha")["env"] == "to-prepare"
    monkeypatch.setattr(environments, "is_ready", lambda name, folder: True)
    ps.rs.experiments.done.emit("prepare", "alpha")
    assert ps.item("alpha")["env"] == "ready"


def test_a_slot_that_blows_up_says_internal_and_leaves_the_bridge_alive(
    plugins_set: PluginsSet, monkeypatch: pytest.MonkeyPatch
) -> None:
    ps = plugins_set

    def boom(*args: object, **more: object) -> None:
        raise RuntimeError("it broke\nbadly")

    monkeypatch.setattr(sources, "hide", boom)
    make_plugin(ps.shipped / "alpha", "alpha")
    ps.plugins.refresh()
    ps.plugins.hide(ps.item("alpha")["path"], True)
    assert ps.seen == [("internal", "it broke badly")]


def test_only_release_tags_count_and_they_compare_by_number() -> None:
    assert newest_tag(["v1.3.0-rc1", "latest", "nightly", "v1.0"]) == "v1.0"
    assert newest_tag(["v1.9.0", "v1.10.0"]) == "v1.10.0"
    assert newest_tag(["v1.3.0-rc1", "latest"]) == ""
