"""The header's crumbs inside a project: `User > Project: <name>`, in English and Italian, and how they
elide at the smallest window. Off-screen, real window; folders only under `tmp_path`."""

from __future__ import annotations

import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from tests.conftest import ShownApp
from tests.harness.items import Handle, walk
from tests.screens.test_moving_around import HEADERS, alice, go_to, inside
from tests.screens.test_screens import context, populate

pytest_plugins = ("tests.bridges_support",)

Start = Callable[..., ShownApp]

SECTIONS = ["instruments", "experiments", "runs"]
# the glyph's width may differ by a pixel or two between font engines
SLACK = 2


def crumb_boxes(app: ShownApp, section: str) -> dict[str, Any]:
    """The header's crumb texts, as plain data read in one go: for each the scene `left` and `right`
    of its label, whether it is `truncated`, and the header's own `left` and `right`."""
    header = app.find(HEADERS[section])
    texts = list(header.property("crumbs").toVariant())
    found: dict[str, Any] = {}
    for item in walk(header, f"the crumbs of {section}"):
        text = item.property("text")
        if text in texts and item.isVisible() and text not in found:
            left = item.mapToScene(item.boundingRect().topLeft())
            found[text] = {
                "left": left.x(),
                "right": left.x() + item.width(),
                "truncated": bool(item.property("truncated")),
                "top": left.y(),
                "height": item.height(),
                "lines": item.property("lineCount"),
            }
    start = header.mapToScene(header.boundingRect().topLeft())
    found["header"] = {"left": start.x(), "right": start.x() + header.width()}
    found["texts"] = texts
    return found


@pytest.mark.parametrize("section", SECTIONS)
def test_the_crumb_names_the_project_in_english_and_in_italian(
    start_app: Start, tmp_path: Path, section: str
) -> None:
    app = alice(start_app, tmp_path)
    inside(app)
    if section != "instruments":
        go_to(app, section)
    header = HEADERS[section]
    assert app.find(header).property("crumbs").toVariant() == [
        "Alice",
        "Project: Curves",
    ]
    app.bridges.language.setLanguage("it")
    app.wait_until(
        lambda: (
            app.find(header).property("crumbs").toVariant()
            == ["Alice", "Progetto: Curves"]
        ),
        "the Italian crumb",
    )
    app.bridges.language.setLanguage("en")
    app.wait_until(
        lambda: (
            app.find(header).property("crumbs").toVariant()
            == ["Alice", "Project: Curves"]
        ),
        "the English crumb",
    )


@pytest.mark.parametrize("language", ["en", "it"])
@pytest.mark.parametrize("section", SECTIONS)
def test_long_crumbs_elide_at_the_smallest_window_and_keep_their_prefix(
    start_app: Start, tmp_path: Path, section: str, language: str
) -> None:
    user, project = "U" * 20 + " Rossi " + "V" * 33, "G" * 25 + " " + "H" * 34
    populate(tmp_path / "data")
    app = start_app(context=context(tmp_path, tmp_path / "data", "Alice"))
    folder = app.bridges.users.create(user)
    assert folder != "" and app.bridges.shell.chooseUser(folder)
    app.wait_until(lambda: app.bridges.shell.user == user, "the user")
    assert app.bridges.projects.create(project) != ""
    app.bridges.language.setLanguage(language)
    app.wait_until(lambda: app.bridges.language.language == language, "the language")
    app.window.resize(1024, 768)
    app.wait_until(lambda: app.window.width() == 1024, "the minimum size")
    assert app.bridges.shell.chooseProject(project)
    app.wait_until(lambda: app.bridges.shell.project == project, "the project")
    app.bridges.shell.setSection("instruments")  # a project opens on its overview
    if section != "instruments":
        go_to(app, section)
    prefix = "Project: " if language == "en" else "Progetto: "

    def settled() -> bool:
        boxes = crumb_boxes(app, section)
        return (
            boxes["texts"][1].startswith(prefix)
            and section == app.bridges.shell.section
            and boxes[boxes["texts"][1]]["right"] > 0
        )

    app.wait_until(settled, "the crumbs")
    app.settle()
    boxes = crumb_boxes(app, section)
    first, second = (boxes[text] for text in boxes["texts"])
    assert boxes["texts"] == [user, prefix + project]
    buttons = app.find("windowButtons")  # not on macOS, whose own are at the left
    inset = buttons.width() if buttons.isVisible() else 0
    assert inset > 0 or sys.platform == "darwin"
    header = boxes["header"]
    # inside the header minus the window buttons' inset, in order, apart
    assert header["left"] - SLACK <= first["left"]
    assert first["right"] <= second["left"] + SLACK
    assert second["right"] <= header["right"] - inset + SLACK
    # one line, elided with an ellipsis (truncated), not clipped
    for one in (first, second):
        assert one["truncated"] is True
        assert one["lines"] <= 1 and one["height"] <= 30
        assert one["right"] > one["left"] + 40
    # room enough for the prefix to show before the elision
    assert second["right"] - second["left"] > 100


def test_an_elided_crumb_says_its_whole_text_on_hover(
    start_app: Start, tmp_path: Path
) -> None:
    user = "U" * 20 + " Rossi " + "V" * 33
    populate(tmp_path / "data")
    app = start_app(context=context(tmp_path, tmp_path / "data", "Alice"))
    folder = app.bridges.users.create(user)
    assert folder != "" and app.bridges.shell.chooseUser(folder)
    assert app.bridges.projects.create("Short") != ""
    assert app.bridges.shell.chooseProject("Short")
    app.bridges.shell.setSection("instruments")  # a project opens on its overview
    app.window.resize(1024, 768)
    app.wait_until(lambda: app.window.width() == 1024, "the minimum size")
    link = Handle.named(app.window.contentItem, "instrumentsHeaderCrumb0")
    app.wait_until(lambda: link.exists(), "the crumb")
    app.wait_until(lambda: link.property("truncated") is True, "the user crumb elided")
    tip = link.object_below("crumbTip")
    assert tip.property("visible") is False
    app.hover(link)
    app.wait_until(lambda: tip.property("visible") is True, "the tip")
    assert tip.property("text") == user


def test_the_side_bar_card_names_only_the_user(
    start_app: Start, tmp_path: Path
) -> None:
    app = alice(start_app, tmp_path)
    inside(app)
    card = app.find("userProjectCard")
    texts = [
        str(item.property("text"))
        for item in walk(card, "the side bar card")
        if item.property("text") not in (None, "") and item.isVisible()
    ]
    # the avatar's initials and the name, and no project
    assert texts == ["A", "Alice"] or texts == ["Alice", "A"]
    assert card.property("accessibleTitle") == "Alice"
    # the avatar and the name sit on the card's middle line
    middle = card.height() / 2
    for item in walk(card, "the side bar card"):
        if item.property("text") == "Alice":
            centre = item.mapToItem(card, item.boundingRect().center()).y()
            assert abs(centre - middle) <= 1
