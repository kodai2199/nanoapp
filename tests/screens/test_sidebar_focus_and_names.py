"""The last polish round (M4.1): the side bar follows the focus, an unusable folder, one name per action,
a wide window, the live first step, the choices of a switch as radio buttons.

Driven through `app.create` off-screen on temporary folders; nothing waits a fixed time.
"""

from __future__ import annotations

import re
import shutil
from pathlib import Path

import pytest
from nanoapp_core.datafolder import DataFolder
from tests.conftest import ShownApp
from tests.harness.items import checked, walk
from tests.screens.test_screens import (
    Start,
    box,
    context,
    ctrl,
    keys,
    open_state,
    populate,
    rows,
)

pytest_plugins = ("tests.bridges_support",)

REPO = Path(__file__).resolve().parent.parent.parent
QML = REPO / "src" / "nanoapp" / "qml" / "NanoApp"
I18N = REPO / "src" / "nanoapp" / "i18n"


# --- F1: the side bar scrolls to the focused row -------------------------------------------------------


def descend(item, name: str) -> list:
    """The items named `name` below `item`, by the visual tree."""
    return [c for c in walk(item, f"looking for {name!r}") if c.objectName() == name]


def inside_view(app: ShownApp, item) -> bool:
    """The item lies inside the visible part of the side bar's scrolling body."""
    view = box(descend(app.find("sidebar"), "sidebarScroll")[0])
    row = box(item)
    return view[1] <= row[1] and row[1] + row[3] <= view[1] + view[3]


def test_the_side_bar_scrolls_to_the_focused_row_and_the_foot_stays(
    start_app: Start, tmp_path: Path
) -> None:
    Key, _ = keys()
    data_folder = DataFolder(tmp_path / "data")
    for number in range(12):
        data_folder.create_user(f"User {number:02d}")
    app = start_app(context=context(tmp_path, tmp_path / "data", "User 00"))
    foot = box(app.find("settingsRow"))
    first = rows(app, "userRow")[0]
    first.forceActiveFocus()
    app.settle()
    assert app.focus_name() == "userRow" and inside_view(app, app.focus_item())

    seen = []
    for _ in range(13):  # the 12 users, then the New user row
        app.key(Key.Key_Down)
        item = app.focus_item()
        assert inside_view(app, item), (item.property("title"), box(item))
        seen.append(item.objectName())
    assert seen[-1] == "newUserRow"
    assert descend(app.find("sidebar"), "sidebarScroll")[0].property("contentY") > 0
    assert box(app.find("settingsRow")) == foot
    for _ in range(13):
        app.key(Key.Key_Up)
        assert inside_view(app, app.focus_item())
    assert app.focus_item().property("title") == "User 00"
    assert app.warnings == []


# --- one name per action ---------------------------------------------------------------------------

FORBIDDEN = {
    "en": ("Remove", "Delete", "Last used", "Trash it", "Show in file manager"),
    "it": ("Rimuovi", "Rimuovere", "Elimina", "Eliminare", "Ultimo usato", "Cancella"),
}
# An instrument is "removed from this PC" (no data goes to the trash): its own action, its own name.
FOR_INSTRUMENTS = re.compile(r"this PC|questo PC")
# An entry or a hold point of the run queue is "removed" from the queue (nothing goes to the trash): the
# menu and the buttons of M6.3 say so.
FOR_THE_QUEUE = {
    "Remove",
    "Remove the hold",
    "Remove the hold before this run",
    "Rimuovi",
}
# The tag of the user last used on the screen of users (a project is "Last opened").
FOR_USERS = {"Last used", "Ultimo usato"}
EXPECTED = {
    "en": {
        "Move to trash",
        "Move %1 to the trash?",
        "Last opened",
        "New user",
        "New project",
        "Settings",
        "Show in the file manager",
        "Appearance: Light",
        "Appearance: Dark",
        "Appearance: Follow the system",
        "Language: %1",
    },
    "it": {
        "Sposta nel cestino",
        "Spostare %1 nel cestino?",
        "Ultimo aperto",
        "Aspetto: Chiaro",
        "Aspetto: Scuro",
        "Aspetto: Segui il sistema",
        "Lingua: %1",
    },
}


def visible_strings() -> dict[str, set[str]]:
    """Every string a screen or a component of the app can show, in English and in Italian."""
    english: set[str] = set()
    for path in sorted(QML.rglob("*.qml")):
        if "Dev" in path.relative_to(QML).parts:
            continue
        english |= set(
            re.findall(r'qsTr\("((?:[^"\\]|\\.)*)"', path.read_text(encoding="utf-8"))
        )
    italian = set()
    ts = (I18N / "app_it.ts").read_text(encoding="utf-8")
    for message in re.findall(r"<message.*?</message>", ts, re.S):
        source = re.search(r"<source>(.*?)</source>", message, re.S).group(1)
        if source in english:
            italian |= {
                form.replace("&#xa0;", " ").replace("&amp;", "&")
                for form in re.findall(
                    r"<(?:translation|numerusform)[^>]*>([^<]+)<", message
                )
            }
    return {"en": english, "it": italian}


@pytest.mark.parametrize("language", ["en", "it"])
def test_no_action_has_a_second_name(language: str) -> None:
    strings = visible_strings()[language]
    found = {
        word: sorted(
            text
            for text in strings
            if re.search(rf"\b{word}", text)
            and not FOR_INSTRUMENTS.search(text)
            and text not in FOR_THE_QUEUE
            and text not in FOR_USERS
        )
        for word in FORBIDDEN[language]
    }
    assert {word: texts for word, texts in found.items() if texts} == {}
    assert EXPECTED[language] <= strings, sorted(EXPECTED[language] - strings)


@pytest.mark.parametrize("code", ["en", "it"])
def test_the_finder_commands_and_the_dialogs_carry_the_one_name(
    start_app: Start, tmp_path: Path, code: str
) -> None:
    populate(tmp_path / "data")
    app = start_app(context=context(tmp_path, tmp_path / "data", "Alice"))
    assert app.bridges.language.setLanguage(code)
    app.settle()
    appearance = "Appearance" if code == "en" else "Aspetto"
    language = "Language" if code == "en" else "Lingua"
    titles = set()
    # One query for each word: the finder lists eight, and the Help command also starts with "a".
    for query in ("a", appearance, language):
        for entry in app.bridges.finder.find(query):
            if entry["kind"] == "command":
                titles.add(entry["title"])
    assert any(title.startswith(f"{appearance}: ") for title in titles)
    assert any(title.startswith(f"{language}: ") for title in titles)
    Key, _ = keys()
    app.key(Key.Key_Delete)
    app.wait_until(lambda: open_state(app, "removeProjectDialog"), "the confirmation")
    dialog = app.find("removeProjectDialog")
    trash = "trash" if code == "en" else "cestino"
    assert "Curves" in dialog.property("title") and trash in dialog.property("title")
    assert dialog.property("confirmText") == (
        "Move to trash" if code == "en" else "Sposta nel cestino"
    )


# --- F3: the data folder cannot be used ------------------------------------------------------------


def blocked_app(start_app: Start, tmp_path: Path) -> ShownApp:
    (tmp_path / "file").write_text("x", encoding="utf-8")
    return start_app(data=tmp_path / "file" / "data")


def test_an_unusable_folder_makes_settings_the_main_button_and_disables_the_makers(
    start_app: Start, tmp_path: Path
) -> None:
    app = blocked_app(start_app, tmp_path)
    button = app.find("mainButton")
    assert (
        button.property("text") == "Settings" and button.property("variant") == "accent"
    )
    assert app.focus_name() == "mainButton"
    for name in ("newUserRow",):
        row = rows(app, name)[0]
        assert not row.isEnabled() and row.property("disabledReason") != ""
    # Ctrl+U and Ctrl+N do nothing; the button opens the sheet.
    Key, _ = keys()
    ctrl(app, Key.Key_U)
    assert not open_state(app, "newUserDialog")
    app.click(button)
    app.wait_until(lambda: open_state(app, "settingsSheet"), "the sheet")
    assert app.warnings == []


def test_the_new_project_card_is_disabled_with_its_reason_when_the_folder_is_unusable(
    start_app: Start, tmp_path: Path
) -> None:
    populate(tmp_path / "data")
    app = start_app(context=context(tmp_path, tmp_path / "data", "Alice"))
    card = app.find("newProjectCard")
    assert card.isEnabled() and card.property("disabledReason") != ""
    # The folder turns unusable while the app runs: the warning, the button and the card follow.
    shutil.rmtree(tmp_path / "data")
    (tmp_path / "data").write_text("x", encoding="utf-8")
    app.bridges.settings.refreshProblem()
    app.wait_until(
        lambda: app.find("mainButton").property("text") == "Settings", "settings"
    )
    assert not card.isEnabled()
    Key, _ = keys()
    ctrl(app, Key.Key_N)
    assert not open_state(app, "newProjectDialog")


def test_the_warning_says_our_sentence_then_the_systems_reason_on_a_muted_line(
    start_app: Start, tmp_path: Path
) -> None:
    app = blocked_app(start_app, tmp_path)
    warning = app.find("folderWarning")
    detail = descend(warning, "messageDetail")[0]
    reason = app.bridges.settings.problemDetail
    assert reason != "" and detail.property("text") == reason
    assert reason not in warning.property("text")
    assert warning.property("text").startswith("NanoApp cannot use the data folder")
    # The reason is under the sentence, in the muted colour.
    sentence = [
        item
        for item in walk(warning, "the folder warning")
        if item is not warning
        and item.property("text") == warning.property("text")
        and item.isVisible()
    ]
    assert sentence and box(detail)[1] >= box(sentence[0])[1] + box(sentence[0])[3]
    assert detail.property("color") != sentence[0].property("color")


# --- F7: a slash in a project name is refused, never renamed ----------------------------------------


@pytest.mark.parametrize("name", ["a/b", "a\\b"])
def test_a_slash_in_the_new_project_dialog_is_refused_with_a_sentence(
    start_app: Start, tmp_path: Path, name: str
) -> None:
    Key, _ = keys()
    populate(tmp_path / "data")
    app = start_app(context=context(tmp_path, tmp_path / "data", "Alice"))
    ctrl(app, Key.Key_N)
    app.wait_until(lambda: open_state(app, "newProjectDialog"), "the dialog")
    app.type(name)
    app.key(Key.Key_Return)
    field = app.find("newProjectName")
    app.wait_until(lambda: field.property("errorText") != "", "the sentence")
    text = field.property("errorText")
    assert "slash" in text and "Inside" not in text
    assert open_state(app, "newProjectDialog")
    assert sorted(g["path"] for g in app.bridges.projects.projects) == [
        "Curves",
        "Device A",
        "Noise",
    ]
    assert app.warnings == []


# --- F9: a wide window centres the content column --------------------------------------------------


def test_the_content_is_centred_right_of_the_side_bar_on_a_wide_window(
    start_app: Start, tmp_path: Path
) -> None:
    populate(tmp_path / "data")
    app = start_app(context=context(tmp_path, tmp_path / "data", "Alice"))
    app.window.resize(2560, 1440)
    app.wait_until(lambda: app.window.width() == 2560, "the width")
    app.settle()
    side = box(app.find("sidebar"))
    area_left, area_right = side[0] + side[2], 2560
    for name in ("startHeader", "projectGrid"):
        x, _, width, _ = box(app.find(name))
        assert abs((x - area_left) - (area_right - (x + width))) <= 2 * 8 + 2, name
    header = box(app.find("startHeader"))
    assert header[2] <= 1280 and header[0] > area_left + 32
    line = box(app.find("statusLine"))
    assert (line[0], line[2]) == (0, 2560)
    assert app.warnings == []


# --- the live step: the first start's current step is itself the action -----------------------------


@pytest.mark.parametrize("state", ["welcome", "noprojects"])
@pytest.mark.parametrize("how", ["enter", "click"])
def test_the_current_step_does_what_the_main_button_does(
    start_app: Start, tmp_path: Path, state: str, how: str
) -> None:
    Key, _ = keys()
    if state == "welcome":
        app = start_app()
        dialog = "newUserDialog"
    else:
        populate(tmp_path / "data")
        app = start_app(context=context(tmp_path, tmp_path / "data", "Bob"))
        dialog = "newProjectDialog"
    steps = app.find("startSteps")
    live = steps.property("liveItem")
    assert live is not None and live.isEnabled() and live.isVisible()
    assert live.property("current") is True
    # The Enter key cap is on it, and the header button stays.
    caps = descend(live, "stepKeys")[0]
    assert caps.isVisible() and caps.property("keys").toVariant() == ["↵"]
    assert app.find("mainButton").isVisible()
    if how == "click":
        app.click(live)
    else:
        for _ in range(
            3
        ):  # the header button, then the steps that can be done, in order
            app.key(Key.Key_Tab)
            if app.focus_item() == live:
                break
        assert app.focus_item() == live
        assert app.ring_visible(live)
        app.key(Key.Key_Return)
    app.wait_until(lambda: open_state(app, dialog), dialog)
    assert app.warnings == []


def test_only_the_current_step_is_a_button(start_app: Start) -> None:
    app = start_app()
    steps = app.find("startSteps")
    buttons = [
        child
        for child in map(checked, steps.childItems())
        if child.property("isLive") is True
    ]
    assert len(buttons) == 1


def step_items(app: ShownApp) -> list:
    return [
        child
        for child in map(checked, app.find("startSteps").childItems())
        if child.property("stepState") is not None
    ]


def test_the_steps_tick_when_done_and_each_that_can_be_done_is_a_button(
    start_app: Start, tmp_path: Path
) -> None:
    app = start_app()
    assert [s.property("stepState") for s in step_items(app)] == [
        "current",
        "todo",
        "todo",
    ]
    # With nobody yet only "Add yourself" can be done.
    assert [s.property("isButton") for s in step_items(app)] == [True, False, False]


@pytest.mark.parametrize("how", ["click", "keys"])
def test_a_done_step_shows_its_tick_and_every_step_that_can_be_done_does_it(
    start_app: Start, tmp_path: Path, how: str
) -> None:
    Key, _ = keys()
    populate(tmp_path / "data")
    app = start_app(context=context(tmp_path, tmp_path / "data", "Bob"))
    first, second, third = step_items(app)
    assert [s.property("stepState") for s in (first, second, third)] == [
        "done",
        "current",
        "todo",
    ]
    tick = [i for i in descend(first, "stepTick") if i.isVisible()]
    assert tick and not [i for i in descend(second, "stepTick") if i.isVisible()]
    assert [s.property("isButton") for s in (first, second, third)] == [
        True,
        True,
        False,
    ]
    for step, dialog in ((first, "newUserDialog"), (second, "newProjectDialog")):
        if how == "click":
            app.click(step)
        else:
            app.find("mainButton").forceActiveFocus()
            while app.focus_item() != step:
                app.key(Key.Key_Tab)
            assert app.ring_visible(step)
            app.key(Key.Key_Return)
        app.wait_until(lambda: open_state(app, dialog), dialog)
        app.key(Key.Key_Escape)
        app.wait_until(
            lambda: not app.find(dialog).property("visible"), f"{dialog} gone"
        )
    # The third cannot be done before a project exists: disabled, so a click does nothing.
    assert not third.isEnabled()
    app.click(third)
    app.settle()
    assert not open_state(app, "newUserDialog")
    assert not open_state(app, "newProjectDialog")
    assert app.warnings == []


# --- the choices of a switch are radio buttons in a project -------------------------------------------


def test_a_segmented_switch_is_a_group_of_radio_buttons(
    start_app: Start, tmp_path: Path
) -> None:
    from PySide6.QtGui import QAccessible

    populate(tmp_path / "data")
    app = start_app(context=context(tmp_path, tmp_path / "data", "Alice"))
    QAccessible.setActive(True)
    switch = app.find("schemeSwitch")
    interface = QAccessible.queryAccessibleInterface(switch)
    assert interface.role() == QAccessible.Role.Grouping
    assert interface.text(QAccessible.Text.Name) == "Appearance"
    radios = [interface.child(i) for i in range(interface.childCount())]
    assert [r.role() for r in radios] == [QAccessible.Role.RadioButton] * 2
    assert [r.text(QAccessible.Text.Name) for r in radios] == ["Light", "Dark"]
    assert [r.state().checked for r in radios] == [True, False]
