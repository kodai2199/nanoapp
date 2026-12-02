"""The language bridge: the translator, the list of languages, the language per user."""

import subprocess
import sys
from pathlib import Path

import pytest
from nanoapp.bridges.context import AppContext
from nanoapp_core.datafolder import DataFolder
from PySide6.QtCore import QCoreApplication

from tests.bridges_support import collect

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
    assert one.language.languages == [EN]
    assert one.language.language == "en"
    empty = tmp_path / "empty"
    empty.mkdir()
    (empty / "notes.txt").write_text("x", encoding="utf-8")
    (empty / "app_.qm").write_bytes(b"")
    (empty / "app_toolongcode.qm").write_bytes(b"")
    assert make_set(i18n=empty).language.languages == [EN]


def test_the_languages_are_the_qm_files_found(make_set, tmp_path: Path) -> None:
    compile_qm(tmp_path / "i18n", "it", "Ciao")
    compile_qm(tmp_path / "i18n", "xx", "Xx")
    one = make_set(i18n=tmp_path / "i18n")
    assert one.language.languages == [EN, IT, {"code": "xx", "name": "xx"}]


def test_an_unloadable_file_is_still_listed_but_means_english(
    make_set, tmp_path: Path
) -> None:
    folder = tmp_path / "i18n"
    folder.mkdir()
    (folder / "app_it.qm").write_bytes(b"this is not a catalogue")
    one = make_set(i18n=folder)
    assert one.language.languages == [EN, IT]
    assert one.language.setLanguage("it")
    assert one.language.language == "it"
    assert hello() == "Hello"


def test_switching_installs_and_removes_the_translator(
    make_set, tmp_path: Path
) -> None:
    compile_qm(tmp_path / "i18n", "it", "Ciao")
    one = make_set(i18n=tmp_path / "i18n")
    changed: list[str] = []
    one.language.languageChanged.connect(lambda: changed.append(one.language.language))
    failures = collect(one.language)
    assert hello() == "Hello"
    assert one.language.setLanguage("it")
    assert hello() == "Ciao" and one.language.language == "it"
    assert one.language.setLanguage("en")
    assert hello() == "Hello" and one.language.language == "en"
    assert changed == ["it", "en"] and not failures


def test_switching_twice_to_one_language_installs_one_translator(
    make_set, tmp_path: Path
) -> None:
    compile_qm(tmp_path / "i18n", "it", "Ciao")
    one = make_set(i18n=tmp_path / "i18n")
    one.language.setLanguage("it")
    one.language.setLanguage("it")
    one.language.setLanguage("en")
    assert hello() == "Hello"


def test_an_unknown_code_is_invalid(make_set, tmp_path: Path) -> None:
    compile_qm(tmp_path / "i18n", "it", "Ciao")
    one = make_set(i18n=tmp_path / "i18n")
    one.language.setLanguage("it")
    failures = collect(one.language)
    for code in ("de", "", "../it", "IT"):
        assert not one.language.setLanguage(code)
    assert [c for c, _ in failures] == ["invalid"] * 4
    assert failures[0][1] == "de"
    assert one.language.language == "it" and hello() == "Ciao"


def test_the_engine_is_asked_to_retranslate(make_set, tmp_path: Path) -> None:
    compile_qm(tmp_path / "i18n", "it", "Ciao")
    one = make_set(i18n=tmp_path / "i18n")

    class Engine:
        calls = 0

        def retranslate(self) -> None:
            Engine.calls += 1

    one.language.engine = Engine()
    one.language.setLanguage("it")
    assert Engine.calls == 1
    one.language.setLanguage("zz")
    assert Engine.calls == 1


def test_the_choice_is_saved_in_the_settings(make_set, tmp_path: Path) -> None:
    compile_qm(tmp_path / "i18n", "it", "Ciao")
    one = make_set(i18n=tmp_path / "i18n")
    one.language.setLanguage("it")
    assert one.context.settings.language == "it"
    assert AppContext.load(one.context.folders).settings.language == "it"
    again = make_set(AppContext.load(one.context.folders), tmp_path / "i18n")
    assert again.language.language == "it" and hello() == "Ciao"


def test_a_saved_language_that_has_no_file_any_more_starts_in_english(
    make_set, tmp_path: Path, context: AppContext
) -> None:
    context.settings.language = "it"
    one = make_set(context, tmp_path / "missing")
    assert one.language.language == "en"
    assert hello() == "Hello"


def test_with_a_user_the_choice_is_saved_in_the_settings_and_restored(
    make_set, tmp_path: Path
) -> None:
    compile_qm(tmp_path / "i18n", "it", "Ciao")
    one = make_set(i18n=tmp_path / "i18n")
    for name in ("a", "b"):
        one.users.create(name)
    one.shell.chooseUser("a")
    assert one.language.language == "en"
    assert one.language.setLanguage("it")
    ws = DataFolder(one.context.data_folder.path)
    assert ws.user("a").settings.language == "it"
    assert ws.user("b").settings.language == "en"
    one.shell.chooseUser("b")
    assert one.language.language == "en" and hello() == "Hello"
    one.shell.chooseUser("a")
    assert one.language.language == "it" and hello() == "Ciao"
    assert one.users.users[0]["language"] == "it"


def test_a_settings_language_that_is_not_available_falls_back_to_english(
    make_set, tmp_path: Path
) -> None:
    compile_qm(tmp_path / "i18n", "it", "Ciao")
    one = make_set(i18n=tmp_path / "i18n")
    one.users.create("a")
    one.shell.chooseUser("a")
    one.language.setLanguage("it")
    one.users.create("b")
    ws = DataFolder(one.context.data_folder.path)
    ws.save_settings(
        ws.user("b"), ws.user("b").settings.__class__(name="b", language="de")
    )
    one.shell.chooseUser("b")
    assert one.language.language == "en" and hello() == "Hello"


def test_a_failed_settings_save_changes_nothing(make_set, tmp_path: Path) -> None:
    import shutil

    compile_qm(tmp_path / "i18n", "it", "Ciao")
    one = make_set(i18n=tmp_path / "i18n")
    folder = one.users.create("a")
    one.shell.chooseUser(folder)
    shutil.rmtree(one.context.data_folder.path / folder)
    failures = collect(one.language)
    assert not one.language.setLanguage("it")
    assert len(failures) == 1 and failures[0][0] in ("os-error", "not-writable")
    assert one.language.language == "en" and hello() == "Hello"
    assert one.context.settings.language is None


def test_a_damaged_settings_is_never_overwritten_by_the_language(
    make_set, tmp_path: Path
) -> None:
    compile_qm(tmp_path / "i18n", "it", "Ciao")
    one = make_set(i18n=tmp_path / "i18n")
    folder = one.users.create("Anna")
    path = one.context.data_folder.path / folder / "settings.json"
    path.write_bytes(b'{"name": "Anna Maria", BROKEN')
    one.shell.chooseUser(folder)
    failures = collect(one.language)
    assert one.language.setLanguage("it")  # for the session
    assert one.language.language == "it" and hello() == "Ciao"
    assert one.context.settings.language == "it"
    assert failures == [("damaged-user-settings", str(path))]
    assert path.read_bytes() == b'{"name": "Anna Maria", BROKEN'


def test_closing_removes_the_translator_and_may_be_repeated(
    make_set, tmp_path: Path
) -> None:
    compile_qm(tmp_path / "i18n", "it", "Ciao")
    one = make_set(i18n=tmp_path / "i18n")
    assert one.language.setLanguage("it")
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


def test_the_pair_is_english_alone_when_nothing_else_is_installed(
    make_set, tmp_path: Path
) -> None:
    assert make_set(i18n=tmp_path / "missing").language.pair == [EN]


def test_the_pair_is_english_and_italian(make_set, tmp_path: Path) -> None:
    one = make_set(i18n=install(tmp_path, "it"))
    assert one.language.pair == [EN, IT]


def test_the_pair_defaults_to_italian_among_many(make_set, tmp_path: Path) -> None:
    one = make_set(i18n=install(tmp_path, "it", "de", "fr"))
    assert one.language.pair == [EN, IT]


def test_the_pair_without_italian_takes_the_first_by_code(
    make_set, tmp_path: Path
) -> None:
    one = make_set(i18n=install(tmp_path, "fr", "de"))
    assert one.language.pair == [EN, DE]


def test_the_pair_holds_the_remembered_language(
    make_set, tmp_path: Path, context: AppContext
) -> None:
    context.settings.other_language = "de"
    one = make_set(context, install(tmp_path, "it", "de", "fr"))
    assert one.language.pair == [EN, DE]


def test_the_pair_holds_the_current_language_when_not_english(
    make_set, tmp_path: Path, context: AppContext
) -> None:
    context.settings.language = "fr"
    context.settings.other_language = "de"
    one = make_set(context, install(tmp_path, "it", "de", "fr"))
    assert one.language.pair == [EN, FR]


def test_a_remembered_language_no_longer_installed_gives_italian(
    make_set, tmp_path: Path, context: AppContext
) -> None:
    context.settings.other_language = "pl"
    one = make_set(context, install(tmp_path, "it", "de"))
    assert one.language.pair == [EN, IT]


def test_choosing_a_language_puts_it_on_the_pair_and_english_keeps_it(
    make_set, tmp_path: Path
) -> None:
    one = make_set(i18n=install(tmp_path, "it", "de"))
    changed: list[int] = []
    one.language.pairChanged.connect(lambda: changed.append(1))
    assert one.language.setLanguage("de")
    assert one.language.pair == [EN, DE] and changed
    assert one.language.setLanguage("en")
    assert one.language.pair == [EN, DE]
    assert one.context.settings.other_language == "de"
    assert AppContext.load(one.context.folders).settings.other_language == "de"
    assert one.language.setLanguage("it")
    assert one.language.setLanguage("en")
    assert one.language.pair == [EN, IT]


def test_the_pair_is_kept_for_each_user(make_set, tmp_path: Path) -> None:
    one = make_set(i18n=install(tmp_path, "it", "de", "fr"))
    for name in ("a", "b"):
        one.users.create(name)
    one.shell.chooseUser("a")
    assert one.language.setLanguage("fr")
    assert one.language.setLanguage("en")
    ws = DataFolder(one.context.data_folder.path)
    assert ws.user("a").settings.other_language == "fr"
    assert ws.user("b").settings.other_language is None
    assert one.language.pair == [EN, FR]
    one.shell.chooseUser("b")
    assert one.language.language == "en"
    assert one.language.pair == [EN, FR]  # b remembers nothing: the app's last choice
    assert one.language.setLanguage("de")
    assert one.language.setLanguage("en")
    assert one.language.pair == [EN, DE]
    one.shell.chooseUser("a")
    assert one.language.language == "en" and one.language.pair == [EN, FR]


def test_leaving_a_language_for_english_remembers_it(make_set, tmp_path: Path) -> None:
    one = make_set(i18n=install(tmp_path, "it", "fr"))
    one.users.create("a")
    one.shell.chooseUser("a")
    ws = DataFolder(one.context.data_folder.path)
    user = ws.user("a")
    ws.save_settings(user, user.settings.__class__(name="a", language="fr"))
    one.shell.chooseUser("a")
    assert one.language.language == "fr"
    assert ws.user("a").settings.other_language is None  # as saved before this field
    assert one.language.setLanguage("en")
    assert one.language.pair == [EN, FR]
    assert ws.user("a").settings.other_language == "fr"
    assert one.context.settings.other_language == "fr"
