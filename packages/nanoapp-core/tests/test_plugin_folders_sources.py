"""The places plugins are looked in: the app's, the shipped ones, the user's and the added folders."""

import shutil
from pathlib import Path

from nanoapp_core import plugins, sources
from nanoapp_core.settings import plugin_folders

PLUGIN = Path(__file__).parent / "plugins" / "pulses"


def make_plugin(folder: Path) -> Path:
    shutil.copytree(
        PLUGIN, folder, ignore=shutil.ignore_patterns(".venv", "__pycache__")
    )
    return folder


def test_the_order_is_checkout_then_shipped_then_user_then_added_folders(
    tmp_path: Path,
) -> None:
    root, shipped, settings = tmp_path / "app", tmp_path / "shipped", tmp_path / "cfg"
    mine = make_plugin(tmp_path / "mine")
    for folder in (root / "plugins", shipped, settings / "plugins"):
        folder.mkdir(parents=True)
    sources.add_folder(settings, mine)
    assert plugin_folders(settings, root, shipped) == [
        root / "plugins",
        settings / "plugins",
        mine,
    ]
    assert plugin_folders(settings, None, shipped) == [
        shipped,
        settings / "plugins",
        mine,
    ]
    assert plugin_folders(settings, None) == [settings / "plugins", mine]


def test_only_folders_that_exist_count_and_git_records_add_nothing(
    tmp_path: Path,
) -> None:
    settings = tmp_path / "cfg"
    settings.mkdir()
    gone = make_plugin(tmp_path / "gone")
    sources.add_folder(settings, gone)
    shutil.rmtree(gone)
    sources.record_path(settings).write_text(
        sources.record_path(settings).read_text(encoding="utf-8")
        + '\n[[plugin]]\nkind = "git"\npath = "'
        + (tmp_path / "clone").as_posix()
        + '"\nurl = "u"\nref = ""\nhidden = false\n',
        encoding="utf-8",
    )
    (tmp_path / "clone").mkdir()
    assert plugin_folders(settings, None, tmp_path / "no-shipped") == []


def test_a_folder_named_twice_is_named_once(tmp_path: Path) -> None:
    settings = tmp_path / "cfg"
    mine = make_plugin(tmp_path / "mine")
    sources.add_folder(settings, mine)
    sources.hide(settings, mine, True)
    assert plugin_folders(settings, None, mine) == [mine]


def test_a_folder_added_in_place_is_found_as_the_plugin_it_is(tmp_path: Path) -> None:
    settings = tmp_path / "cfg"
    mine = make_plugin(tmp_path / "mine")
    sources.add_folder(settings, mine)
    (settings / "plugins").mkdir()
    found = plugins.find(plugin_folders(settings, None))
    assert [(plugin.name, plugin.folder, plugin.problem) for plugin in found] == [
        ("pulses", mine.resolve(), None)
    ]


def test_a_folder_of_plugins_is_still_searched_below(tmp_path: Path) -> None:
    make_plugin(tmp_path / "plugins" / "pulses")
    found = plugins.find([tmp_path / "plugins"])
    assert [plugin.name for plugin in found] == ["pulses"]


def test_a_hidden_shipped_plugin_adds_no_folder(tmp_path: Path) -> None:
    settings = tmp_path / "cfg"
    shipped = make_plugin(tmp_path / "app" / "plugins" / "pulses")
    sources.hide(settings, shipped, True)
    assert sources.read(settings) == [sources.Source("shipped", shipped, hidden=True)]
    assert plugin_folders(settings, None) == []
    assert plugin_folders(settings, tmp_path / "other") == []


def test_a_hidden_plugin_leaves_its_folder_listed_as_the_others_only(
    tmp_path: Path,
) -> None:
    settings, shipped = tmp_path / "cfg", tmp_path / "shipped"
    kept = make_plugin(shipped / "kept")
    hidden = make_plugin(shipped / "hidden")
    (shipped / ".cache").mkdir()
    (shipped / "notes").mkdir()
    sources.hide(settings, hidden, True)

    assert plugin_folders(settings, None, shipped) == [kept, shipped / "notes"]
    assert plugin_folders(settings, None, shipped, include_hidden=True) == [shipped]
    sources.hide(settings, hidden, False)
    assert plugin_folders(settings, None, shipped) == [shipped]


def test_a_hidden_plugin_is_not_found_by_what_the_bench_reads(tmp_path: Path) -> None:
    settings, shipped = tmp_path / "cfg", tmp_path / "shipped"
    make_plugin(shipped / "kept")
    gone = make_plugin(shipped / "gone")
    text = (gone / "pyproject.toml").read_text(encoding="utf-8")
    (gone / "pyproject.toml").write_text(
        text.replace('name = "pulses"', 'name = "gone"', 1), encoding="utf-8"
    )
    sources.hide(settings, gone, True)

    assert [p.name for p in plugins.find(plugin_folders(settings, None, shipped))] == [
        "pulses"
    ]
    everything = plugins.find(
        plugin_folders(settings, None, shipped, include_hidden=True)
    )
    assert [p.name for p in everything] == ["gone", "pulses"]


def test_a_hidden_folder_source_is_not_listed_until_shown_again(tmp_path: Path) -> None:
    settings = tmp_path / "cfg"
    mine = make_plugin(tmp_path / "mine")
    sources.add_folder(settings, mine)
    sources.hide(settings, mine, True)

    assert plugin_folders(settings, None) == []
    assert plugin_folders(settings, None, include_hidden=True) == [mine]
    sources.hide(settings, mine, False)
    assert plugin_folders(settings, None) == [mine]
