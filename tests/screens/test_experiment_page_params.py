"""The form's parameters (M6.4 step 7b): groups that fold, fields shown only when needed, the
segmented choice, the file field. By keys and by mouse, on the fake control's offers; the file
dialog is never shown (its `accepted` path is called in its place)."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import QMetaObject, Qt, QUrl
from nanoapp_sdk.problem import Problem

from tools.fakes import run as run_fake
from tests.bridges_support import until
from tests.harness.page import form_offer, open_page, PageScreen
from tests.harness.experiments import ExperimentsScreen, Make, offer
from tests.harness.items import Handle

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.bench",
    "tests.harness.experiments",
)


def _when(name: str, *values: str) -> dict[str, Any]:
    return {"name": name, "values": list(values)}


PARAMS: tuple[dict[str, Any], ...] = (
    {"name": "use", "label": "Axis", "type": "str", "choices": ["inner", "fixed"], "default": "inner"},
    {"name": "start", "label": "Start", "type": "float", "unit": "V", "default": 0.0,
     "when": _when("use", "inner")},
    {"name": "value", "label": "Value", "type": "float", "unit": "V", "default": 0.5,
     "when": _when("use", "fixed")},
    {"name": "shape", "label": "Shape", "type": "str", "choices": list("abcde"), "default": "a"},
    {"name": "frequency", "label": "Frequency", "type": "float", "unit": "Hz", "default": 137.0,
     "min": 0.0, "group": "Reference"},
    {"name": "harmonic", "label": "Harmonic", "type": "int", "default": 1, "min": 1,
     "group": "Reference"},
    {"name": "tau", "label": "Time constant", "type": "float", "unit": "s", "default": 0.1,
     "min": 0.0, "group": "Timing", "folded": True},
    {"name": "wait", "label": "Wait", "type": "float", "unit": "s", "default": 0.0, "min": 0.0,
     "group": "Timing", "folded": True},
)  # fmt: skip
GROUPED = form_offer("Lock-in sweep", parameters=PARAMS)
# a second experiment: its own "Timing" group, folded as declared
OTHER = form_offer(
    "Pulse train",
    parameters=(
        {"name": "n", "label": "Pulses", "type": "int", "default": 3},
        {"name": "period", "label": "Period", "type": "float", "unit": "s", "default": 1.0,
         "group": "Timing", "folded": True},
    ),
)  # fmt: skip
FILES = form_offer(
    "Gate pulses",
    parameters=(
        {"name": "table", "label": "Gate values", "type": "file", "suffixes": [".csv"], "max_kb": 1},
        {"name": "wait", "label": "Wait after each", "type": "float", "unit": "s", "default": 0.1},
    ),
)  # fmt: skip
SPARE = offer("Spare", roles=())


def opened(make: Make, shown: Any = GROUPED) -> tuple[ExperimentsScreen, PageScreen]:
    screen = make((shown, OTHER, FILES, SPARE), real_open=True)
    return screen, open_page(screen, shown.ref)


def labels(page: PageScreen) -> list[str]:
    return page.parameter_texts("label")


def groups(page: PageScreen) -> list[Handle]:
    return page.handle("paramsCard.groupViews").all()


def toggles(page: PageScreen) -> list[Handle]:
    """The shown fold buttons of the groups, in order."""
    found = [group.part("headingRow.toggle") for group in groups(page)]
    return [h for h in found if h.shown()]


def headings(page: PageScreen) -> list[Handle]:
    """The shown headings of the groups, in order."""
    found = [group.part("heading") for group in groups(page)]
    return [h for h in found if h.shown()]


def toggle(page: PageScreen, index: int) -> Any:
    return toggles(page)[index]


def drawn(page: PageScreen) -> None:
    """A frame drawn, so the layout has placed what a change showed or hid."""
    page.screen.shown.grab()
    page.screen.shown.settle()


def folded(page: PageScreen) -> list[str]:
    """The toggles' texts: what each group offers (`Show more` while folded)."""
    return [str(h.property("text")) for h in toggles(page)]


def toggled(page: PageScreen, texts: list[str]) -> None:
    until(lambda: folded(page) == texts, what=f"the toggles to say {texts}")
    page.screen.shown.settle()


# 1. groups


def test_ungrouped_parameters_come_first_then_each_group_under_its_heading(
    experiments_screen: Make,
) -> None:
    _, page = opened(experiments_screen)
    assert [str(h.property("text")) for h in headings(page)] == ["Reference", "Timing"]
    # `value` is hidden by its `when`; Timing is folded
    assert labels(page) == ["Axis", "Start", "Shape", "Frequency", "Harmonic"]
    assert folded(page) == ["Show less", "Show more"]
    # headings sit between their own fields, in order
    inputs = page.inputs()
    heading_y = [h.item().mapToScene(h.item().position()).y() for h in headings(page)]
    input_y = [i.item().mapToScene(i.item().position()).y() for i in inputs]
    assert input_y[2] < heading_y[0] < input_y[3] <= input_y[4] < heading_y[1]


def test_a_folded_group_shows_its_heading_and_opens_by_mouse_and_closes_again(
    experiments_screen: Make,
) -> None:
    screen, page = opened(experiments_screen)
    assert len(page.inputs()) == 5
    screen.click(toggle(page, 1))
    toggled(page, ["Show less", "Show less"])
    assert labels(page)[-2:] == ["Time constant", "Wait"]
    assert len(page.inputs()) == 7
    assert [str(i.property("text")) for i in page.inputs()[-2:]] == ["0.1", "0"]
    screen.click(toggle(page, 1))
    toggled(page, ["Show less", "Show more"])
    assert len(page.inputs()) == 5
    screen.click(toggle(page, 0))  # an open group folds too
    toggled(page, ["Show more", "Show more"])
    assert labels(page) == ["Axis", "Start", "Shape"]


@pytest.mark.parametrize("key", [Qt.Key.Key_Space, Qt.Key.Key_Return])
def test_space_and_enter_on_a_heading_fold_and_unfold_it(
    experiments_screen: Make, key: Qt.Key
) -> None:
    screen, page = opened(experiments_screen)
    screen.focus_on(toggle(page, 1))
    screen.shown.key(key)
    toggled(page, ["Show less", "Show less"])
    assert screen.focus_name() == "groupToggle"  # focus stays on the heading
    screen.shown.key(key)
    toggled(page, ["Show less", "Show more"])
    assert screen.focus_name() == "groupToggle"


def test_tab_goes_through_the_fields_and_the_headings_in_the_order_drawn(
    experiments_screen: Make,
) -> None:
    screen, page = opened(experiments_screen)
    screen.focus_on(page.inputs()[3])  # frequency
    names = []
    for _ in range(2):
        screen.shown.tab()
        names.append(screen.focus_name())
    # harmonic, then Timing's toggle
    assert names == ["parameterInput", "groupToggle"]
    assert screen.shown.focus_item().property("text") == "Show more"


def test_a_group_keeps_its_state_for_its_experiment_and_starts_declared_in_another(
    experiments_screen: Make,
) -> None:
    screen, page = opened(experiments_screen)
    screen.click(toggle(page, 1))
    toggled(page, ["Show less", "Show less"])
    screen.shown.key(Qt.Key.Key_Escape)
    screen.shown.wait_until(lambda: screen.cards() == 4, "the list")
    open_page(screen, OTHER.ref)
    toggled(page, ["Show more"])  # its own Timing, folded as declared
    assert labels(page) == ["Pulses"]
    screen.shown.key(Qt.Key.Key_Escape)
    screen.shown.wait_until(lambda: screen.cards() == 4, "the list")
    open_page(screen, GROUPED.ref)
    toggled(page, ["Show less", "Show less"])  # as it was left


def test_a_problem_in_a_folded_group_unfolds_it(experiments_screen: Make) -> None:
    screen, page = opened(experiments_screen)
    assert folded(page) == ["Show less", "Show more"]
    page.run.setValue("tau", "-1")  # a value typed into a field now out of sight
    until(lambda: "tau" in page.run.problems, what="the problem")
    toggled(page, ["Show less", "Show less"])
    assert page.parameter_texts("errorLine") == ["at least 0 s"]
    # the person folds it again, the problem still there: it stays folded
    screen.click(toggle(page, 1))
    toggled(page, ["Show less", "Show more"])
    # a second problem inside unfolds it again
    page.run.setValue("wait", "-2")
    until(lambda: "wait" in page.run.problems, what="the second problem")
    toggled(page, ["Show less", "Show less"])
    assert page.parameter_texts("errorLine") == ["at least 0 s", "at least 0 s"]


def test_a_group_the_person_folded_stays_folded_while_the_wrong_fields_stay_the_same(
    experiments_screen: Make,
) -> None:
    screen, page = opened(experiments_screen)
    page.run.setValue("tau", "-1")
    until(lambda: "tau" in page.run.problems, what="the problem")
    toggled(page, ["Show less", "Show less"])
    screen.click(toggle(page, 1))
    toggled(page, ["Show less", "Show more"])
    page.run.setValue("harmonic", "0")  # another field goes wrong, in an open group
    until(lambda: "harmonic" in page.run.problems, what="the other problem")
    drawn(page)
    assert "tau" in page.run.problems
    assert folded(page) == ["Show less", "Show more"]
    page.run.setValue("tau", "0.2")  # fixed ...
    until(lambda: "tau" not in page.run.problems, what="fixed")
    page.run.setValue("tau", "-3")  # ... and wrong again: a new wrong field
    until(lambda: "tau" in page.run.problems, what="wrong again")
    toggled(page, ["Show less", "Show less"])


# 2. when


def test_a_field_its_when_hides_is_not_shown_and_the_ones_after_it_close_up(
    experiments_screen: Make,
) -> None:
    screen, page = opened(experiments_screen)
    assert "value" in page.run.hidden and "start" not in page.run.hidden
    assert "Value" not in labels(page) and "Start" in labels(page)
    # no gap: the cells are the three of the loose fields and the two of Reference
    assert len([f for f in page.fields() if f.shown()]) == 5
    assert [str(i.property("text")) for i in page.inputs()[1:2]] == ["0"]


def test_changing_the_choice_a_when_reads_swaps_the_fields_by_key_and_by_mouse(
    experiments_screen: Make,
) -> None:
    screen, page = opened(experiments_screen)
    use = page.inputs()[0]
    assert use.property("currentValue") == "inner"
    screen.focus_on(use)
    screen.shown.key(Qt.Key.Key_Right)
    until(lambda: page.run.values["use"] == "fixed", what="the choice")
    until(lambda: "start" in page.run.hidden, what="start hidden")
    drawn(page)
    assert (
        screen.focus_name() == "parameterInput"
    )  # the choice kept the focus through the swap
    assert labels(page)[:3] == ["Axis", "Value", "Shape"]
    assert "Start" not in labels(page)
    assert str(page.inputs()[1].property("text")) == "0.5"
    # back by mouse: the left segment
    screen.shown.click_at(page.inputs()[0].item(), across=0.25)
    until(lambda: page.run.values["use"] == "inner", what="the choice back")
    drawn(page)
    assert labels(page)[:3] == ["Axis", "Start", "Shape"]
    assert "value" in page.run.hidden


# 3. the segmented choice


def class_of(handle: Any) -> str:
    return str(handle.item().metaObject().className())


def test_a_choice_of_up_to_four_is_segmented_and_more_is_a_list(
    experiments_screen: Make,
) -> None:
    _, page = opened(experiments_screen)
    use, shape = page.inputs()[0], page.inputs()[2]
    assert class_of(use).startswith("AppSegmented")
    assert class_of(shape).startswith("ComboBox")
    assert [m["text"] for m in use.property("model").toVariant()] == ["inner", "fixed"]


def test_a_choice_list_follows_the_form_after_the_person_picked_in_it(
    experiments_screen: Make,
) -> None:
    screen, page = opened(experiments_screen)
    shape = page.inputs()[2]
    screen.focus_on(shape)
    screen.shown.key(Qt.Key.Key_Down)
    until(lambda: page.run.values["shape"] == "b", what="the pick")
    assert shape.property("currentValue") == "b"
    page.run.defaults()  # the form puts its own value back
    until(lambda: page.run.values["shape"] == "a", what="the default")
    until(lambda: shape.property("currentValue") == "a", what="the box follows")
    assert shape.property("currentText") == "a"


def test_four_options_are_segmented_and_five_are_not(experiments_screen: Make) -> None:
    four = form_offer(
        "Four",
        parameters=(
            {"name": "c4", "label": "Four", "type": "str", "choices": list("abcd"), "default": "a"},
            {"name": "c5", "label": "Five", "type": "str", "choices": list("abcde"), "default": "a"},
            {"name": "n", "label": "Number choice", "type": "int", "choices": [1, 2, 3], "default": 2},
        ),
    )  # fmt: skip
    screen = experiments_screen((four,), real_open=True)
    page = open_page(screen, four.ref)
    kinds = [class_of(i) for i in page.inputs()]
    assert kinds[0].startswith("AppSegmented") and kinds[1].startswith("ComboBox")
    # choices are text: a number choice matches by its text
    assert (
        kinds[2].startswith("AppSegmented")
        and page.inputs()[2].property("currentValue") == "2"
    )


def test_the_arrows_move_the_segmented_choice_and_stop_at_the_ends(
    experiments_screen: Make,
) -> None:
    form = form_offer(
        "Three",
        parameters=(
            {
                "name": "m",
                "label": "Mode",
                "type": "str",
                "choices": list("abc"),
                "default": "b",
            },
        ),
    )
    screen = experiments_screen((form,), real_open=True)
    page = open_page(screen, form.ref)
    screen.focus_on(page.inputs()[0])
    screen.shown.key(Qt.Key.Key_Right)
    until(lambda: page.run.values["m"] == "c", what="c")
    screen.shown.key(Qt.Key.Key_Right)
    screen.shown.settle()
    assert page.run.values["m"] == "c"
    screen.shown.key(Qt.Key.Key_Left)
    screen.shown.key(Qt.Key.Key_Left)
    until(lambda: page.run.values["m"] == "a", what="a")
    assert page.inputs()[0].property("currentValue") == "a"
    assert screen.focus_name() == "parameterInput"


# 4. the file field


def csv(
    tmp_path: Path, name: str = "gate-pulses.csv", text: str = "-5\n0\n5\n"
) -> Path:
    path = tmp_path / name
    path.write_bytes(text.encode())  # bytes: no CRLF on Windows
    return path


def file_page(make: Make) -> tuple[ExperimentsScreen, PageScreen]:
    return opened(make, FILES)


def field(page: PageScreen) -> Handle:
    """The one file field of the form (a handle: found afresh on every use)."""
    found = [f.part("fileField") for f in page.fields()]
    found = [h for h in found if h.exists()]
    assert len(found) == 1, f"{len(found)} file fields"
    assert found[0].shown()
    return found[0]


def dialog_of(page: PageScreen) -> Handle:
    """The file dialog, QObject of the field (a handle: found afresh on every use)."""
    return field(page).part("dialog")


def file_says(page: PageScreen, part: str) -> str:
    """What the shown `part` of the file field (`fileName`, `fileSize`, `fileChanged`) says."""
    found = field(page).part(part)
    assert found.shown(), part
    return str(found.property("text"))


def read_again(page: PageScreen) -> Handle:
    """The "Read again" button of the file field (it may not be shown)."""
    return field(page).part("readAgainButton")


def test_the_file_field_asks_for_a_file_and_chooses_one_through_its_dialog(
    experiments_screen: Make, tmp_path: Path
) -> None:
    screen, page = file_page(experiments_screen)
    assert page.inputs()[0].property("text") == "Choose\u2026"
    assert file_says(page, "fileName") == "No file chosen"
    # the dialog's accepted signal, with the file it holds (a file: URL), in place of the dialog
    dialog = dialog_of(page)
    assert dialog.setProperty("selectedFile", QUrl.fromLocalFile(str(csv(tmp_path))))
    assert QMetaObject.invokeMethod(dialog.item(), "accepted")
    until(lambda: "table" in page.run.files, what="the file read")
    screen.shown.settle()
    entry = page.run.files["table"]
    assert entry["name"] == "gate-pulses.csv" and entry["size"] == 7
    assert file_says(page, "fileName") == "gate-pulses.csv"
    assert file_says(page, "fileSize") == "7 bytes"
    assert page.parameter_texts("errorLine") == []
    assert not read_again(page).shown()


def test_the_file_field_filters_the_dialog_by_the_suffixes(
    experiments_screen: Make,
) -> None:
    _, page = file_page(experiments_screen)
    dialog = dialog_of(page)
    assert list(dialog.property("nameFilters")) == ["Files (*.csv)"]


@pytest.mark.parametrize("how", ["mouse", "key"])
def test_choose_opens_the_dialog_by_mouse_and_by_key(
    experiments_screen: Make, how: str
) -> None:
    screen, page = file_page(experiments_screen)
    dialog = dialog_of(page)
    assert dialog.property("visible") is False
    button = page.inputs()[0]
    if how == "mouse":
        screen.click(button)
    else:
        screen.focus_on(button)
        screen.shown.key(Qt.Key.Key_Space)
    try:
        until(
            lambda: dialog.property("visible") is True, what="the dialog asked to open"
        )
    finally:
        QMetaObject.invokeMethod(dialog.item(), "close")


def test_a_chosen_file_that_changed_on_disk_says_so_and_can_be_read_again(
    experiments_screen: Make, tmp_path: Path
) -> None:
    screen, page = file_page(experiments_screen)
    path = csv(tmp_path)
    page.run.chooseFile("table", str(path))
    until(lambda: "table" in page.run.files, what="the file")
    form = page.run._form
    path.write_bytes(b"1\n2\n3\n4\n")
    form.changed.add("table")
    page.run._edit.files.moved(form)
    until(lambda: page.run.files["table"]["changed"] is True, what="changed")
    screen.shown.settle()
    assert file_says(page, "fileChanged") == "gate-pulses.csv changed on disk"
    assert read_again(page).property("text") == "Read again"
    # the message and the button read one under the other, with no separator between
    message, button = field(page).part("fileChanged"), read_again(page)
    assert button.rect_in(message).y() >= message.property("height")
    # a button the way the app draws one (outlined), its box flush with the message's text
    assert button.property("variant") == "plain"
    assert button.rect_in(message).x() == pytest.approx(0)
    screen.click(read_again(page))
    until(
        lambda: (
            page.run.files["table"]["changed"] is False
            and page.run.files["table"]["size"] == 8
            and page.run.files["table"]["sha256"]
            == hashlib.sha256(path.read_bytes()).hexdigest()
        ),
        what="read again",
    )
    screen.shown.settle()
    assert not read_again(page).shown() and not field(page).part("fileChanged").shown()


def test_read_again_by_keys(experiments_screen: Make, tmp_path: Path) -> None:
    screen, page = file_page(experiments_screen)
    page.run.chooseFile("table", str(csv(tmp_path)))
    until(lambda: "table" in page.run.files, what="the file")
    page.run._form.changed.add("table")
    page.run._edit.files.moved(page.run._form)
    until(lambda: page.run.files["table"]["changed"] is True, what="changed")
    screen.shown.settle()
    screen.focus_on(read_again(page))
    screen.shown.key(Qt.Key.Key_Return)
    until(lambda: page.run.files["table"]["changed"] is False, what="read again")


# by the name each case goes under: the code, its facts and the sentence under the field
FILE_PROBLEMS = {
    "missing-file": ("missing-file", {}, "choose a file"),
    "bad-file-name": ("bad-file-name", {"name": "CON"}, "the file name cannot be used"),
    "wrong-suffix": (
        "wrong-suffix",
        {"suffixes": [".csv", ".txt"]},
        "must be a .csv or .txt file",
    ),
    "one-suffix": ("wrong-suffix", {"suffixes": [".csv"]}, "must be a .csv file"),
    "too-large": ("too-large", {"max_kb": 64}, "larger than 64 kB"),
    "too-large-1": ("too-large", {"max_kb": 1}, "larger than 1 kB"),
    "file-unreadable": (
        "file-unreadable",
        {"reason": "No such file"},
        "cannot be read: No such file",
    ),
    "not-local": ("not-local", {}, "not a file on this computer"),
    "changed": ("changed", {}, "changed on disk: read it again"),
}


@pytest.mark.parametrize("case", sorted(FILE_PROBLEMS))
def test_every_file_problem_has_its_sentence_under_the_field(
    experiments_screen: Make, monkeypatch: pytest.MonkeyPatch, case: str
) -> None:
    code, facts, sentence = FILE_PROBLEMS[case]
    original = run_fake.StillControl.check

    def check(self: Any, request: Any) -> Any:
        values, problems, blockers = original(self, request)
        return values, {**problems, "table": Problem(code, facts)}, blockers

    monkeypatch.setattr(run_fake.StillControl, "check", check)
    screen, page = file_page(experiments_screen)
    until(
        lambda: page.run.problems.get("table", {}).get("code") == code,
        what="the problem",
    )
    screen.shown.settle()
    assert page.parameter_texts("errorLine") == [sentence]


@pytest.mark.parametrize(
    ("name", "code", "sentence"),
    [
        ("notes.txt", "wrong-suffix", "must be a .csv file"),
        ("gone.csv", "file-unreadable", "cannot be read:"),
    ],
)
def test_a_refused_pick_shows_its_reason_and_the_field_asks_again(
    experiments_screen: Make, tmp_path: Path, name: str, code: str, sentence: str
) -> None:
    screen, page = file_page(experiments_screen)
    page.run.chooseFile("table", str(csv(tmp_path)))
    until(lambda: "table" in page.run.files, what="the file")
    bad = tmp_path / name
    if code == "wrong-suffix":
        bad.write_text("x")
    page.run.chooseFile("table", str(bad))
    until(
        lambda: page.run.problems.get("table", {}).get("code") == code,
        what="the refusal",
    )
    screen.shown.settle()
    # the file before is let go: the field asks again, with the reason under it
    assert "table" not in page.run.files
    assert file_says(page, "fileName") == "No file chosen"
    errors = page.parameter_texts("errorLine")
    assert len(errors) == 1 and errors[0].startswith(sentence)


def test_the_bytes_never_reach_the_page(
    experiments_screen: Make, tmp_path: Path
) -> None:
    screen, page = file_page(experiments_screen)
    page.run.chooseFile("table", str(csv(tmp_path)))
    until(lambda: "table" in page.run.files, what="the file")
    entry = page.run.files["table"]
    assert set(entry) == {"name", "path", "size", "sha256", "changed"}


def test_a_locked_form_cannot_choose_a_file(experiments_screen: Make) -> None:
    screen, page = file_page(experiments_screen)
    assert page.inputs()[0].property("enabled") is True
    page.run._set(locked=True)
    screen.shown.settle()
    assert page.inputs()[0].property("enabled") is False
