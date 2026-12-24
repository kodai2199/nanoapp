"""Settings > Plugins > Browse: the plugin index dialog (M8.1 R10). The real app on temporary folders,
off-screen, the index given by an injected fetcher: nothing reaches the network."""

from __future__ import annotations

import threading
from datetime import date
from typing import Any

from tests.bridges_support import until
from tests.harness.items import walk
from tests.screens.test_screens import keys, open_state
from tests.screens.test_settings_pages import Pages, section, settled, text_of

pytest_plugins = ("tests.bridges_support", "tests.screens.test_settings_pages")

ENTRY = """
[[plugin]]
id = "{id}"
name = {{en = "Name of {id}", it = "Nome di {id}"}}
description = {{en = "About {id}.", it = "Su {id}."}}
git = "https://github.com/lab/{id}"
first_party = {first}
min_app = "{min_app}"
"""
LIST = "version = 1\n" + "".join(
    ENTRY.format(id=i, first=first, min_app=min_app)
    for i, first, min_app in (
        ("lab-first", "true", "0.2.0"),
        ("lab-community", "false", "0.2.0"),
        ("lab-future", "false", "99.1.0"),
    )
)
WARNING = (
    "Its code runs on this computer with your rights. "
    "Install it only if you trust its author."
)


def named(app: Any, name: str) -> list[Any]:
    """The visible items called `name` in the dialog, top to bottom."""
    content = app.find("indexDialog").property("contentItem")
    found = [i for i in walk(content, f"the {name} items") if i.objectName() == name]
    return sorted((i for i in found if i.isVisible()), key=_top)


def _open_dialog(pages: Pages, fetch: Any, today: date = date(2026, 12, 14)):
    app = pages.open()
    app.bridges.plugins.fetch_index = fetch
    app.bridges.plugins.today = lambda: today
    section(app, "plugins")
    app.click(app.find("browseIndex"))
    app.wait_until(lambda: open_state(app, "indexDialog"), "the dialog")
    settled(app)
    return app


def _offline(url: str) -> str:
    raise OSError("offline")


def test_the_dialog_lists_name_description_kind_and_state_and_says_where_the_list_is_from(
    pages: Pages,
) -> None:
    app = _open_dialog(pages, lambda url: LIST)
    assert text_of(app, "indexSource") == "List from 14 Dec"
    names = [str(i.property("text")) for i in named(app, "indexName")]
    assert names == ["Name of lab-first", "Name of lab-community", "Name of lab-future"]
    details = [str(i.property("text")) for i in named(app, "indexAbout")]
    assert details[0] == "About lab-first."
    kinds = [str(i.property("text")) for i in named(app, "indexKind")]
    assert kinds == ["First party", "Community", "Community"]
    states = [str(i.property("text")) for i in named(app, "indexState")]
    assert states == ["Needs NanoApp 99.1.0"]
    assert len(named(app, "indexInstall")) == 2


def _top(item: Any) -> float:
    return item.mapToScene(item.boundingRect().topLeft()).y()


def test_only_a_community_entry_carries_the_warning_before_its_install(
    pages: Pages,
) -> None:
    app = _open_dialog(pages, lambda url: LIST)
    (warning,) = named(app, "indexWarning")
    assert str(warning.property("text")) == WARNING
    first_install, community_install = named(app, "indexInstall")
    assert _top(first_install) < _top(warning) < _top(community_install)


def test_install_asks_the_plugins_bridge_to_add_that_entry(pages: Pages) -> None:
    app = _open_dialog(pages, lambda url: LIST)
    asked: list[tuple[str, str]] = []
    app.bridges.plugins.addGit = lambda url, ref: asked.append((url, ref))
    app.click(named(app, "indexInstall")[1])
    until(lambda: asked, what="the add")
    assert asked == [("https://github.com/lab/lab-community", "")]


def test_offline_the_dialog_says_so(pages: Pages) -> None:
    app = _open_dialog(pages, _offline)
    assert text_of(app, "indexSource") == "List that came with this version, offline"


def test_a_cached_list_says_from_when_and_offline(pages: Pages) -> None:
    app = pages.open()
    plugins = app.bridges.plugins
    plugins.today = lambda: date(2026, 12, 9)
    plugins.fetch_index = lambda url: LIST
    plugins.browse()
    settled(app)
    plugins.today = lambda: date(2026, 12, 14)
    plugins.fetch_index = _offline
    section(app, "plugins")
    app.click(app.find("browseIndex"))
    app.wait_until(lambda: open_state(app, "indexDialog"), "the dialog")
    settled(app)
    assert text_of(app, "indexSource") == "List from 9 Dec, offline"


def test_escape_closes_the_dialog(pages: Pages) -> None:
    app = _open_dialog(pages, lambda url: LIST)
    app.key(keys()[0].Key_Escape)
    app.wait_until(lambda: not open_state(app, "indexDialog"), "the dialog closing")


def test_after_escape_the_focus_is_back_on_browse_even_while_the_list_is_read(
    pages: Pages,
) -> None:
    Key = keys()[0]
    go, asked = threading.Event(), []

    def slow(url: str) -> str:
        asked.append(url)
        assert go.wait(60)
        return LIST

    app = pages.open()
    app.bridges.plugins.fetch_index = slow
    section(app, "plugins")
    app.find("browseIndex").forceActiveFocus()

    def open_and_leave() -> None:
        app.key(Key.Key_Space)
        app.wait_until(lambda: open_state(app, "indexDialog"), "the dialog")
        app.settle()
        app.key(Key.Key_Escape)
        app.wait_until(
            lambda: not app.find("indexDialog").property("visible"), "closed"
        )
        app.settle()
        assert app.focus_name() == "browseIndex"

    try:
        open_and_leave()
        until(lambda: asked, what="the read")
        open_and_leave()  # a second press shows it again and starts no other read
    finally:
        go.set()
    settled(app)
    assert len(asked) == 1
    open_and_leave()
