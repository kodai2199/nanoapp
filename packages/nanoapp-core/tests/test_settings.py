"""The settings document (two scopes), the app's JSON-lines log and the plugin folders."""

from __future__ import annotations

import json
import logging
from dataclasses import fields
from pathlib import Path

import pytest

from nanoapp_core.settings import (
    APP_FORMAT,
    LOG_FILE,
    SETTINGS_FILE,
    USER_FORMAT,
    AppSettings,
    UserSettings,
    instruments_path,
    plugin_folders,
    read_settings,
    setup_app_log,
    write_settings,
)
from nanoapp_core.store import DAMAGED_SUFFIX

_WARNINGS = "nanoapp.core.settings"


def _warnings(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    return [
        r
        for r in caplog.records
        if r.name == _WARNINGS and r.levelno == logging.WARNING
    ]


@pytest.fixture
def app_logger():
    """The "nanoapp" logger, put back as found after a test added handlers."""
    logger = logging.getLogger("nanoapp")
    handlers, level = list(logger.handlers), logger.level
    yield logger
    for handler in list(logger.handlers):
        if handler not in handlers:
            logger.removeHandler(handler)
            handler.close()
    logger.setLevel(level)


def _app(folder: Path) -> tuple[AppSettings, Path | None]:
    return read_settings(AppSettings, folder)


def _user(folder: Path) -> tuple[UserSettings, Path | None]:
    return read_settings(UserSettings, folder, name="anna")


def _file(folder: Path, data: dict) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / SETTINGS_FILE).write_text(json.dumps(data), encoding="utf-8")


# --- one declaration per scope ---


def test_a_setting_has_one_scope() -> None:
    app = {field.name for field in fields(AppSettings)}
    user = {field.name for field in fields(UserSettings)}
    assert app & user == set()
    # `last_language` is the computer's, `language` is the person's: two different settings
    assert {"last_language"} <= app and {"language", "other_language"} <= user


def test_every_field_has_a_check_and_the_defaults_are_good() -> None:
    for scope, required in ((AppSettings, {}), (UserSettings, {"name": "anna"})):
        defaults = scope(**required)
        assert {field.name for field in fields(scope)} == set(scope.checks)
        for name, check in scope.checks.items():
            assert check(getattr(defaults, name)) == getattr(defaults, name)


def test_defaults() -> None:
    assert AppSettings() == AppSettings(
        data_folder=None,
        last_user=None,
        window=None,
        last_language="en",
        font="inter",
        simulated=False,
        queue_notifications=True,
        intro_seen=False,
        update_check=True,
    )
    assert UserSettings(name="anna") == UserSettings(
        "anna", "en", None, "system", None, ("csv", "png"), "overview"
    )


# --- reading ---


def test_a_missing_file_gives_defaults_without_a_log(tmp_path: Path, caplog) -> None:
    with caplog.at_level(logging.DEBUG, logger=_WARNINGS):
        assert _app(tmp_path) == (AppSettings(), None)
        assert _user(tmp_path) == (UserSettings(name="anna"), None)
    assert _warnings(caplog) == []


def test_a_bad_field_falls_back_alone_and_is_reported_once(
    tmp_path: Path, caplog
) -> None:
    _file(
        tmp_path,
        {
            "format": APP_FORMAT,
            "data_folder": "relative/x",
            "last_user": "anna",
            "window": [1280, 100],
            "font": "arial",
            "simulated": "yes",
            "unknown": 1,
        },
    )
    with caplog.at_level(logging.WARNING, logger=_WARNINGS):
        settings, kept = _app(tmp_path)
    assert kept is None
    assert settings == AppSettings(last_user="anna")
    (record,) = _warnings(caplog)
    for name in ("data_folder", "window", "font", "simulated"):
        assert name in record.getMessage()
    assert "last_user" not in record.getMessage()


def test_a_bad_user_field_falls_back_alone(tmp_path: Path, caplog) -> None:
    _file(
        tmp_path,
        {
            "format": USER_FORMAT,
            "name": "",
            "language": "en us",
            "other_language": "de",
            "theme": "dark",
            "landing": "elsewhere",
            "export_after_run": ["csv", 4],
            "last_project": 5,
        },
    )
    with caplog.at_level(logging.WARNING, logger=_WARNINGS):
        settings, _ = _user(tmp_path)
    assert settings == UserSettings(name="anna", other_language="de", theme="dark")
    (record,) = _warnings(caplog)
    for name in ("name", "language", "landing", "export_after_run", "last_project"):
        assert name in record.getMessage()


@pytest.mark.parametrize("window", [[200, 200], [20000, 20000], [1280, 800]])
def test_a_good_window_reads_as_a_tuple(tmp_path: Path, window) -> None:
    _file(tmp_path, {"format": APP_FORMAT, "window": window})
    assert _app(tmp_path)[0].window == tuple(window)


@pytest.mark.parametrize(
    "bad", [[1280], [199, 800], [1280, 20001], ["a", "b"], [True, 800], "1280x800", 5]
)
def test_a_bad_window_is_dropped(tmp_path: Path, bad) -> None:
    _file(tmp_path, {"format": APP_FORMAT, "window": bad})
    assert _app(tmp_path)[0].window is None


@pytest.mark.parametrize("code", ["en", "it", "pt_BR", "zh-Hans", "abcdefgh"])
def test_a_good_language_code_reads(tmp_path: Path, code) -> None:
    _file(tmp_path, {"format": USER_FORMAT, "language": code, "other_language": code})
    settings, _ = _user(tmp_path)
    assert (settings.language, settings.other_language) == (code, code)


@pytest.mark.parametrize("code", ["e", "en us", "../x", 5, ["it"], True])
def test_a_bad_language_code_is_dropped(tmp_path: Path, code) -> None:
    _file(tmp_path, {"format": USER_FORMAT, "language": code, "other_language": code})
    assert _user(tmp_path)[0] == UserSettings(name="anna")


# --- a file that cannot be used ---


@pytest.mark.parametrize(
    "content",
    [b"{not json", b"\xff\xfe\x00\x01", b"[1, 2]"],
    ids=["not json", "not utf-8", "not an object"],
)
def test_a_damaged_file_is_set_aside_and_reported(
    tmp_path: Path, caplog, content: bytes
) -> None:
    (tmp_path / SETTINGS_FILE).write_bytes(content)
    with caplog.at_level(logging.WARNING, logger=_WARNINGS):
        settings, kept = _app(tmp_path)
    assert settings == AppSettings()
    assert kept == tmp_path / (SETTINGS_FILE + DAMAGED_SUFFIX)
    assert kept.read_bytes() == content
    assert not (tmp_path / SETTINGS_FILE).exists()
    assert len(_warnings(caplog)) == 1


@pytest.mark.parametrize("found", [1, 3, "2", True, None])
def test_a_file_of_another_format_is_set_aside_and_reported(
    tmp_path: Path, caplog, found
) -> None:
    data = {"language": "it", "theme": "dark"}
    if found is not None:
        data["format"] = found
    _file(tmp_path, data)
    with caplog.at_level(logging.WARNING, logger=_WARNINGS):
        settings, kept = _user(tmp_path)
    assert settings == UserSettings(name="anna")
    assert json.loads(kept.read_text(encoding="utf-8")) == data
    assert not (tmp_path / SETTINGS_FILE).exists()
    assert len(_warnings(caplog)) == 1


def test_a_file_that_cannot_be_read_is_not_moved(tmp_path: Path, caplog) -> None:
    (tmp_path / SETTINGS_FILE).mkdir()  # a folder where the file should be
    with caplog.at_level(logging.WARNING, logger=_WARNINGS):
        assert _app(tmp_path) == (AppSettings(), None)
    assert (tmp_path / SETTINGS_FILE).is_dir()
    assert len(_warnings(caplog)) == 1


def test_a_damaged_copy_already_there_is_kept_too(tmp_path: Path) -> None:
    (tmp_path / (SETTINGS_FILE + DAMAGED_SUFFIX)).write_text("older")
    (tmp_path / SETTINGS_FILE).write_text("{bad", encoding="utf-8")
    _, kept = _app(tmp_path)
    assert kept == tmp_path / (SETTINGS_FILE + DAMAGED_SUFFIX + ".2")
    assert (tmp_path / (SETTINGS_FILE + DAMAGED_SUFFIX)).read_text() == "older"


# --- writing ---


def test_the_app_scope_round_trips(tmp_path: Path) -> None:
    settings = AppSettings(
        data_folder=tmp_path / "data",
        last_user="anna",
        window=(1280, 800),
        last_language="it",
        font="system",
        simulated=True,
        queue_notifications=False,
        intro_seen=True,
        update_check=False,
    )
    write_settings(tmp_path / "new" / "folder", settings)  # the folder is made
    assert _app(tmp_path / "new" / "folder") == (settings, None)


def test_the_user_scope_round_trips(tmp_path: Path) -> None:
    settings = UserSettings(
        "Élodie",
        language="fr",
        other_language="it",
        theme="dark",
        last_project="a/b",
        export_after_run=("csv",),
        landing="runs",
    )
    write_settings(tmp_path, settings)
    assert _user(tmp_path) == (settings, None)


def test_the_file_is_json_with_its_format_first(tmp_path: Path) -> None:
    write_settings(tmp_path, AppSettings(data_folder=tmp_path / "d", window=(300, 400)))
    write_settings(tmp_path / "u", UserSettings(name="anna"))
    written = json.loads((tmp_path / SETTINGS_FILE).read_text(encoding="utf-8"))
    assert next(iter(written)) == "format"
    assert written["format"] == APP_FORMAT
    assert written["data_folder"] == str(tmp_path / "d")
    assert written["window"] == [300, 400]
    user = json.loads((tmp_path / "u" / SETTINGS_FILE).read_text(encoding="utf-8"))
    assert user["format"] == USER_FORMAT
    assert user["export_after_run"] == ["csv", "png"]
    assert sorted(p.name for p in (tmp_path / "u").iterdir()) == [SETTINGS_FILE]


# --- changing one setting ---


def test_with_value_checks_and_changes_only_that_field() -> None:
    settings = AppSettings(last_user="anna")
    assert settings.with_value("simulated", True) == AppSettings(
        last_user="anna", simulated=True
    )
    assert settings.with_value("window", [640, 480]).window == (640, 480)
    assert settings.simulated is False  # frozen: the old one is untouched


@pytest.mark.parametrize(
    ("scope", "name", "value"),
    [
        (AppSettings, "simulated", "yes"),
        (AppSettings, "data_folder", "relative"),
        (AppSettings, "language", "it"),  # the person's, not the computer's
        (UserSettings, "last_language", "it"),  # the computer's, not the person's
        (UserSettings, "theme", "blue"),
        (UserSettings, "nothing", 1),
    ],
)
def test_with_value_refuses_a_bad_value_or_another_scopes_setting(
    scope, name, value
) -> None:
    settings = scope(**({"name": "anna"} if scope is UserSettings else {}))
    with pytest.raises(ValueError, match=name):
        settings.with_value(name, value)


# --- the app's log ---


def _lines(folder: Path) -> list[dict]:
    text = (folder / LOG_FILE).read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines()]


def test_log_lines_are_json_with_the_fields(tmp_path: Path, app_logger) -> None:
    handler = setup_app_log(tmp_path / "logs")
    logging.getLogger("nanoapp.test").warning("hello %s", "world")
    handler.flush()
    (line,) = _lines(tmp_path / "logs")
    assert set(line) == {"time", "level", "logger", "message"}
    assert line["level"] == "warning"
    assert line["logger"] == "nanoapp.test"
    assert line["message"] == "hello world"
    assert line["time"].endswith("+00:00")


def test_log_levels_are_lower_case_words(tmp_path: Path, app_logger) -> None:
    handler = setup_app_log(tmp_path, level=logging.DEBUG)
    log = logging.getLogger("nanoapp.test")
    log.debug("a")
    log.error("b")
    log.critical("c")
    handler.flush()
    assert [line["level"] for line in _lines(tmp_path)] == [
        "debug",
        "error",
        "critical",
    ]


def test_log_keeps_non_ascii_text(tmp_path: Path, app_logger) -> None:
    handler = setup_app_log(tmp_path)
    logging.getLogger("nanoapp.test").info("Élodie")
    handler.flush()
    assert _lines(tmp_path)[0]["message"] == "Élodie"


def test_an_exception_traceback_is_in_exc(tmp_path: Path, app_logger) -> None:
    handler = setup_app_log(tmp_path)
    try:
        raise ValueError("boom")
    except ValueError:
        logging.getLogger("nanoapp.test").exception("failed")
    handler.flush()
    (line,) = _lines(tmp_path)
    assert "Traceback" in line["exc"]
    assert "ValueError: boom" in line["exc"]


def test_level_is_set_when_notset_or_higher(tmp_path: Path, app_logger) -> None:
    app_logger.setLevel(logging.NOTSET)
    setup_app_log(tmp_path / "a", level=logging.INFO)
    assert app_logger.level == logging.INFO
    app_logger.setLevel(logging.ERROR)
    setup_app_log(tmp_path / "b", level=logging.INFO)
    assert app_logger.level == logging.INFO
    app_logger.setLevel(logging.DEBUG)
    setup_app_log(tmp_path / "c", level=logging.INFO)
    assert app_logger.level == logging.DEBUG


def test_log_rotates_and_keeps_at_most_backups(tmp_path: Path, app_logger) -> None:
    handler = setup_app_log(tmp_path, max_bytes=300, backups=2)
    log = logging.getLogger("nanoapp.test")
    for number in range(60):
        log.info("line %d %s", number, "x" * 40)
    handler.flush()
    names = sorted(p.name for p in tmp_path.iterdir())
    assert names == [LOG_FILE, f"{LOG_FILE}.1", f"{LOG_FILE}.2"]
    assert (tmp_path / LOG_FILE).stat().st_size <= 600


def test_setup_twice_gives_one_handler_and_no_duplicate_lines(
    tmp_path: Path, app_logger
) -> None:
    first = setup_app_log(tmp_path)
    second = setup_app_log(tmp_path)
    assert first is second
    assert app_logger.handlers.count(first) == 1
    logging.getLogger("nanoapp.test").info("once")
    first.flush()
    assert len(_lines(tmp_path)) == 1


def test_setup_creates_the_folder(tmp_path: Path, app_logger) -> None:
    folder = tmp_path / "x" / "y"
    setup_app_log(folder)
    assert (folder / LOG_FILE).exists()


# --- where plugins are looked for ---


def test_instruments_path_is_beside_the_settings_file(tmp_path: Path) -> None:
    assert instruments_path(tmp_path) == tmp_path / "instruments.toml"


def test_plugin_folders_are_the_apps_then_the_settings_folders_when_they_exist(
    tmp_path: Path,
) -> None:
    root, settings = tmp_path / "app", tmp_path / "cfg"
    assert plugin_folders(settings, None) == []
    assert plugin_folders(settings, root) == []
    (settings / "plugins").mkdir(parents=True)
    assert plugin_folders(settings, None) == [settings / "plugins"]
    assert plugin_folders(settings, root) == [settings / "plugins"]
    (root / "plugins").mkdir(parents=True)
    assert plugin_folders(settings, root) == [root / "plugins", settings / "plugins"]
    assert plugin_folders(settings, None) == [settings / "plugins"]


def test_plugin_folders_name_a_folder_once(tmp_path: Path) -> None:
    (tmp_path / "plugins").mkdir()
    assert plugin_folders(tmp_path, tmp_path) == [tmp_path / "plugins"]
    (tmp_path / "plugins" / "x").write_text("a file is not a folder", encoding="utf-8")
    assert plugin_folders(tmp_path, tmp_path / "plugins") == [tmp_path / "plugins"]
