"""The language bridge: the translator, the list of languages, the language per user."""

import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest
from nanoapp.bridges.context import AppContext
from nanoapp_core.datafolder import DataFolder
from PySide6.QtCore import QCoreApplication

from tests.bridges_support import act, collect
from tests.bridges_support import make_user

pytest_plugins = ("tests.bridges_support",)

TS = """<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE TS>
<TS version="2.1" language="{code}">
<context><name>probe</name>
<message><source>Hello</source><translation>{text}</translation></message>
</context>
</TS>
"""


def lrelease() -> Path | None:
    name = "pyside6-lrelease" + (".exe" if sys.platform == "win32" else "")
    beside = Path(sys.executable).parent / name
    return beside if beside.is_file() else None


def compile_qm(folder: Path, code: str, text: str) -> None:
    tool = lrelease()
    if tool is None:
        pytest.skip("pyside6-lrelease is not installed")
    folder.mkdir(parents=True, exist_ok=True)
    ts = folder / f"app_{code}.ts"
    ts.write_text(TS.format(code=code, text=text), encoding="utf-8")
    done = subprocess.run(
        [str(tool), str(ts), "-qm", str(folder / f"app_{code}.qm")],
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    ts.unlink()


def hello() -> str:
    return QCoreApplication.translate("probe", "Hello")


EN = {"code": "en", "name": "English"}
IT = {"code": "it", "name": "Italiano"}


def test_only_english_without_a_folder_or_files(make_set, tmp_path: Path) -> None:
    one = make_set(i18n=tmp_path / "missing")
    assert one.language.snapshot["languages"] == [EN]
    assert one.language.snapshot["language"] == "en"
    empty = tmp_path / "empty"
    empty.mkdir()
    (empty / "notes.txt").write_text("x", encoding="utf-8")
    (empty / "app_.qm").write_bytes(b"")
    (empty / "app_toolongcode.qm").write_bytes(b"")
    assert make_set(i18n=empty).language.snapshot["languages"] == [EN]


def test_the_languages_are_the_qm_files_found(make_set, tmp_path: Path) -> None:
    compile_qm(tmp_path / "i18n", "it", "Ciao")
    compile_qm(tmp_path / "i18n", "xx", "Xx")
    one = make_set(i18n=tmp_path / "i18n")
    assert one.language.snapshot["languages"] == [EN, IT, {"code": "xx", "name": "xx"}]


def test_an_unloadable_file_is_still_listed_but_means_english(
    make_set, tmp_path: Path
) -> None:
    folder = tmp_path / "i18n"
    folder.mkdir()
    (folder / "app_it.qm").write_bytes(b"this is not a catalogue")
    one = make_set(i18n=folder)
    assert one.language.snapshot["languages"] == [EN, IT]
    assert act(one.language, "setLanguage", code="it")["ok"]
    assert one.language.snapshot["language"] == "it"
    assert hello() == "Hello"


def test_switching_installs_and_removes_the_translator(
    make_set, tmp_path: Path
) -> None:
    compile_qm(tmp_path / "i18n", "it", "Ciao")
    one = make_set(i18n=tmp_path / "i18n")
    changed: list[str] = []
    one.language.languageChanged.connect(
        lambda: changed.append(one.language.snapshot["language"])
    )
    failures = collect(one.language)
    assert hello() == "Hello"
    assert act(one.language, "setLanguage", code="it")["ok"]
    assert hello() == "Ciao" and one.language.snapshot["language"] == "it"
    assert act(one.language, "setLanguage", code="en")["ok"]
    assert hello() == "Hello" and one.language.snapshot["language"] == "en"
    assert changed == ["it", "en"] and not failures


def test_switching_twice_to_one_language_installs_one_translator(
    make_set, tmp_path: Path
) -> None:
    compile_qm(tmp_path / "i18n", "it", "Ciao")
    one = make_set(i18n=tmp_path / "i18n")
    act(one.language, "setLanguage", code="it")
    act(one.language, "setLanguage", code="it")
    act(one.language, "setLanguage", code="en")
    assert hello() == "Hello"


def test_an_unknown_code_is_invalid(make_set, tmp_path: Path) -> None:
    compile_qm(tmp_path / "i18n", "it", "Ciao")
    one = make_set(i18n=tmp_path / "i18n")
    act(one.language, "setLanguage", code="it")
    failures = collect(one.language)
    for code in ("de", "", "../it", "IT"):
        assert not act(one.language, "setLanguage", code=code)["ok"]
    assert [c for c, _ in failures] == ["invalid-value"] * 4
    assert failures[0][1] == {"value": "de"}
    assert one.language.snapshot["language"] == "it" and hello() == "Ciao"


def test_the_engine_is_asked_to_retranslate(make_set, tmp_path: Path) -> None:
    compile_qm(tmp_path / "i18n", "it", "Ciao")
    one = make_set(i18n=tmp_path / "i18n")

    class Engine:
        calls = 0

        def retranslate(self) -> None:
            Engine.calls += 1

    one.language.engine = Engine()
    act(one.language, "setLanguage", code="it")
    assert Engine.calls == 1
    act(one.language, "setLanguage", code="zz")
    assert Engine.calls == 1


def test_the_choice_is_saved_in_the_settings(make_set, tmp_path: Path) -> None:
    compile_qm(tmp_path / "i18n", "it", "Ciao")
    one = make_set(i18n=tmp_path / "i18n")
    act(one.language, "setLanguage", code="it")
    assert one.context.settings.last_language == "it"
    assert AppContext.load(one.context.folders).settings.last_language == "it"
    again = make_set(AppContext.load(one.context.folders), tmp_path / "i18n")
    assert again.language.snapshot["language"] == "it" and hello() == "Ciao"


def test_a_saved_language_that_has_no_file_any_more_starts_in_english(
    make_set, tmp_path: Path, context: AppContext
) -> None:
    context.settings = replace(context.settings, last_language="it")
    one = make_set(context, tmp_path / "missing")
    assert one.language.snapshot["language"] == "en"
    assert hello() == "Hello"


def test_with_a_user_the_choice_is_saved_in_the_settings_and_restored(
    make_set, tmp_path: Path
) -> None:
    compile_qm(tmp_path / "i18n", "it", "Ciao")
    one = make_set(i18n=tmp_path / "i18n")
    for name in ("a", "b"):
        make_user(one, name)
    one.shell.chooseUser("a")
    assert one.language.snapshot["language"] == "en"
    assert act(one.language, "setLanguage", code="it")["ok"]
    ws = DataFolder(one.context.data_folder.path)
    assert ws.user("a").settings.language == "it"
    assert ws.user("b").settings.language == "en"
    one.shell.chooseUser("b")
    assert one.language.snapshot["language"] == "en" and hello() == "Hello"
    one.shell.chooseUser("a")
    assert one.language.snapshot["language"] == "it" and hello() == "Ciao"
    assert one.users.snapshot["users"][0]["language"] == "it"


def test_a_settings_language_that_is_not_available_falls_back_to_english(
    make_set, tmp_path: Path
) -> None:
    compile_qm(tmp_path / "i18n", "it", "Ciao")
    one = make_set(i18n=tmp_path / "i18n")
    make_user(one, "a")
    one.shell.chooseUser("a")
    act(one.language, "setLanguage", code="it")
    make_user(one, "b")
    ws = DataFolder(one.context.data_folder.path)
    ws.save_settings(
        ws.user("b"), ws.user("b").settings.__class__(name="b", language="de")
    )
    one.shell.chooseUser("b")
    assert one.language.snapshot["language"] == "en" and hello() == "Hello"


def test_a_failed_settings_save_changes_nothing(make_set, tmp_path: Path) -> None:
    import shutil

    compile_qm(tmp_path / "i18n", "it", "Ciao")
    one = make_set(i18n=tmp_path / "i18n")
    folder = make_user(one, "a")
    one.shell.chooseUser(folder)
    shutil.rmtree(one.context.data_folder.path / folder)
    failures = collect(one.language)
    assert not act(one.language, "setLanguage", code="it")["ok"]
    assert len(failures) == 1 and failures[0][0] in ("os-error", "not-writable")
    assert one.language.snapshot["language"] == "en" and hello() == "Hello"
    assert one.context.settings.last_language == "en"


def test_closing_removes_the_translator_and_may_be_repeated(
    make_set, tmp_path: Path
) -> None:
    compile_qm(tmp_path / "i18n", "it", "Ciao")
    one = make_set(i18n=tmp_path / "i18n")
    assert act(one.language, "setLanguage", code="it")["ok"]
    assert hello() == "Ciao"
    one.language.close()
    one.language.close()
    assert hello() == "Hello"


DE = {"code": "de", "name": "Deutsch"}
FR = {"code": "fr", "name": "Français"}


def install(tmp_path: Path, *codes: str) -> Path:
    for code in codes:
        compile_qm(tmp_path / "i18n", code, code)
    return tmp_path / "i18n"


def user_with(one, **fields: str) -> None:
    """A user "a" holding ``fields`` in settings, chosen."""
    folder = make_user(one, "a")
    ws = DataFolder(one.context.data_folder.path)
    user = ws.user(folder)
    ws.save_settings(user, replace(user.settings, **fields))
    one.shell.chooseUser(folder)


@pytest.mark.parametrize(
    ("installed", "fields", "expected"),
    [
        ((), {}, [EN]),
        (("it",), {}, [EN, IT]),
        (("it", "de", "fr"), {}, [EN, IT]),
        (("fr", "de"), {}, [EN, DE]),  # no Italian: the first by code
        (("it", "de", "fr"), {"other_language": "de"}, [EN, DE]),
        (("it", "de", "fr"), {"language": "fr", "other_language": "de"}, [EN, FR]),
        (("it", "de"), {"other_language": "pl"}, [EN, IT]),  # no longer installed
    ],
)
def test_the_pair_is_english_and_one_other(
    make_set, tmp_path: Path, installed: tuple, fields: dict, expected: list
) -> None:
    folder = install(tmp_path, *installed) if installed else tmp_path / "missing"
    one = make_set(i18n=folder)
    if fields:
        user_with(one, **fields)
    assert one.language.snapshot["pair"] == expected


def test_choosing_a_language_puts_it_on_the_pair_and_english_keeps_it(
    make_set, tmp_path: Path
) -> None:
    one = make_set(i18n=install(tmp_path, "it", "de"))
    user_with(one)
    changed: list[int] = []
    one.language.snapshotChanged.connect(lambda: changed.append(1))
    assert act(one.language, "setLanguage", code="de")["ok"]
    assert one.language.snapshot["pair"] == [EN, DE] and changed
    assert act(one.language, "setLanguage", code="en")["ok"]
    assert one.language.snapshot["pair"] == [EN, DE]
    ws = DataFolder(one.context.data_folder.path)
    assert ws.user("a").settings.other_language == "de"
    assert act(one.language, "setLanguage", code="it")["ok"]
    assert act(one.language, "setLanguage", code="en")["ok"]
    assert one.language.snapshot["pair"] == [EN, IT]


def test_the_pair_is_kept_for_each_user(make_set, tmp_path: Path) -> None:
    one = make_set(i18n=install(tmp_path, "it", "de", "fr"))
    for name in ("a", "b"):
        make_user(one, name)
    one.shell.chooseUser("a")
    assert act(one.language, "setLanguage", code="fr")["ok"]
    assert act(one.language, "setLanguage", code="en")["ok"]
    ws = DataFolder(one.context.data_folder.path)
    assert ws.user("a").settings.other_language == "fr"
    assert ws.user("b").settings.other_language is None
    assert one.language.snapshot["pair"] == [EN, FR]
    one.shell.chooseUser("b")
    assert one.language.snapshot["language"] == "en"
    assert one.language.snapshot["pair"] == [EN, IT]  # b remembers nothing: the default
    assert act(one.language, "setLanguage", code="de")["ok"]
    assert act(one.language, "setLanguage", code="en")["ok"]
    assert one.language.snapshot["pair"] == [EN, DE]
    one.shell.chooseUser("a")
    assert one.language.snapshot["language"] == "en" and one.language.snapshot[
        "pair"
    ] == [EN, FR]


def test_leaving_a_language_for_english_remembers_it(make_set, tmp_path: Path) -> None:
    one = make_set(i18n=install(tmp_path, "it", "fr"))
    make_user(one, "a")
    one.shell.chooseUser("a")
    ws = DataFolder(one.context.data_folder.path)
    user = ws.user("a")
    ws.save_settings(user, user.settings.__class__(name="a", language="fr"))
    one.shell.chooseUser("a")
    assert one.language.snapshot["language"] == "fr"
    assert ws.user("a").settings.other_language is None  # as saved before this field
    assert act(one.language, "setLanguage", code="en")["ok"]
    assert one.language.snapshot["pair"] == [EN, FR]
    assert ws.user("a").settings.other_language == "fr"
