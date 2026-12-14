"""The Plugins bridge and the plugin index (M8.1 R10): the list with each entry's state, offline
fallbacks, and Install through the one add from Git. The fetcher is injected: no network."""

from __future__ import annotations

import threading
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from nanoapp_core import sources

from nanoapp.bridges import plugins as plugins_module
from tests.plugins_support import PluginsSet, Remote, make_plugin, needs_git

pytest_plugins = ("tests.bridges_support", "tests.run_support", "tests.plugins_support")

TODAY = date(2026, 12, 14)
ENTRY = """
[[plugin]]
id = "{id}"
name = {{en = "Name of {id}", it = "Nome di {id}"}}
description = {{en = "About {id}.", it = "Su {id}."}}
git = "https://github.com/lab/{id}"
first_party = {first}
min_app = "{min_app}"
"""


def _file(*rows: tuple[str, str, str]) -> str:
    return "version = 1\n" + "".join(
        ENTRY.format(id=i, first=first, min_app=min_app) for i, first, min_app in rows
    )


LIST = _file(
    ("output-curve", "true", "0.2.0"),
    ("remote-plugin", "false", "0.2.0"),
    ("hand-made", "false", "0.2.0"),
    ("future", "false", "99.0.0"),
    ("fresh", "false", "0.2.0"),
)


class Web:
    def __init__(self, answer: str | Exception) -> None:
        self.answer = answer
        self.threads: list[str] = []

    def __call__(self, url: str) -> str:
        self.threads.append(threading.current_thread().name)
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


@pytest.fixture
def ps(plugins_set: PluginsSet, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    release = tmp_path / "release-index.toml"
    release.write_text(_file(("from-release", "true", "0.2.0")), encoding="utf-8")
    monkeypatch.setattr(plugins_module, "shipped_index", lambda: release)
    plugins_set.plugins.today = lambda: TODAY
    plugins_set.plugins.fetch_index = Web(LIST)
    make_plugin(plugins_set.shipped / "output-curve", "output-curve")
    make_plugin(tmp_path / "mine" / "hand-made", "hand-made")
    plugins_set.plugins.addFolder(str(tmp_path / "mine" / "hand-made"))
    return plugins_set


def _browse(ps: PluginsSet) -> dict[str, Any]:
    ps.plugins.browse()
    ps.settle()
    return ps.plugins.index


def _states(index: dict[str, Any]) -> dict[str, str]:
    return {e["id"]: e["state"] for e in index["entries"]}


def test_nothing_is_listed_until_browse_asks_and_it_asks_off_the_window_thread(
    ps: PluginsSet,
) -> None:
    assert ps.plugins.index == {}
    index = _browse(ps)
    assert (index["source"], index["day"]) == ("web", "2026-12-14")
    web = ps.plugins.fetch_index
    assert web.threads and web.threads[0] != threading.current_thread().name
    assert ps.seen == []


def test_each_entry_says_its_state_and_keeps_its_words_in_both_languages(
    ps: PluginsSet,
) -> None:
    index = _browse(ps)
    assert _states(index) == {
        "output-curve": "builtin",
        "remote-plugin": "install",
        "hand-made": "installed",
        "future": "needs",
        "fresh": "install",
    }
    first, *_, future, _fresh = index["entries"]
    assert first["firstParty"] is True and first["name"]["it"] == "Nome di output-curve"
    assert first["description"]["en"] == "About output-curve."
    assert (future["minApp"], future["git"]) == (
        "99.0.0",
        "https://github.com/lab/future",
    )


def test_offline_the_cached_copy_then_the_releases_own_say_which(
    ps: PluginsSet,
) -> None:
    release = _browse(ps)  # the list is fetched and cached
    ps.plugins.fetch_index = Web(OSError("offline"))
    ps.plugins.today = lambda: date(2026, 12, 20)
    again = _browse(ps)
    assert (again["source"], again["day"]) == ("cache", "2026-12-14")
    assert len(again["entries"]) == len(release["entries"])
    (ps.settings / "plugins-index.json").unlink()
    last = _browse(ps)
    assert (last["source"], last["day"]) == ("release", "")
    assert [e["id"] for e in last["entries"]] == ["from-release"]


def test_the_state_follows_the_plugins_the_app_finds(
    ps: PluginsSet, tmp_path: Path
) -> None:
    _browse(ps)
    assert _states(ps.plugins.index)["remote-plugin"] == "install"
    ps.plugins.forget(str(tmp_path / "mine" / "hand-made"))
    assert _states(ps.plugins.index)["hand-made"] == "install"


@needs_git
def test_install_is_the_add_from_git_with_the_newest_tag(
    ps: PluginsSet, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    remote = Remote(tmp_path)
    asked: list[tuple[str, str]] = []
    real = sources.add_git

    def add_git(settings: Path, url: str, ref: str, **more: Any) -> Any:
        asked.append((url, ref))
        return real(settings, remote.url, ref, **more)

    monkeypatch.setattr(sources, "add_git", add_git)
    _browse(ps)
    ps.plugins.install("remote-plugin")
    ps.settle()
    assert asked == [("https://github.com/lab/remote-plugin", "")]
    assert _states(ps.plugins.index)["remote-plugin"] == "installed"
    assert ps.done[-1][0] == "addGit" and ps.seen == []


@pytest.mark.parametrize("entry", ["output-curve", "hand-made", "future", "nobody"])
def test_install_refuses_what_the_list_does_not_offer_to_install(
    ps: PluginsSet, entry: str
) -> None:
    _browse(ps)
    ps.plugins.install(entry)
    assert [code for code, _ in ps.seen] == ["not-found"]
    assert ps.done == [("addFolder", ps.done[0][1])]  # only the hand-made add
