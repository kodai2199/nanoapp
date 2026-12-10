"""The app's settings file and its JSON-lines log."""

from __future__ import annotations

import json
import logging
from pathlib import Path

import pytest

from nanoapp_core.settings import (
    LOG_FILE,
    DAMAGED_SUFFIX,
    SETTINGS_FILE,
    AppSettings,
    is_damaged,
    instruments_path,
    keep_damaged_copy,
    load_settings,
    plugin_folders,
    save_settings,
    setup_app_log,
)

_WARNINGS = "nanoapp.core.settings"


def _warnings(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    return [
        r
        for r in caplog.records
        if r.name == _WARNINGS and r.levelno == logging.WARNING
    ]


@pytest.fixture
def app_logger():
    """The "nanoapp" logger, put back as found whatever a test added."""
    logger = logging.getLogger("nanoapp")
    handlers, level = list(logger.handlers), logger.level
    yield logger
    for handler in list(logger.handlers):
        if handler not in handlers:
            logger.removeHandler(handler)
            handler.close()
    logger.setLevel(level)


def test_round_trip(tmp_path: Path) -> None:
    saved = AppSettings(
        data_folder=tmp_path / "data", last_user="elodie", window=(1280, 800)
    )
    save_settings(tmp_path / "cfg", saved)
    assert load_settings(tmp_path / "cfg") == saved


def test_defaults_are_none() -> None:
    assert AppSettings() == AppSettings(data_folder=None, last_user=None, window=None)


def test_missing_file_gives_defaults_without_a_log(tmp_path: Path, caplog) -> None:
    with caplog.at_level(logging.DEBUG):
        assert load_settings(tmp_path / "nowhere") == AppSettings()
    assert not caplog.records


def test_save_writes_the_documented_shape(tmp_path: Path) -> None:
    save_settings(tmp_path, AppSettings(data_folder=tmp_path / "d", last_user="a"))
    data = json.loads((tmp_path / SETTINGS_FILE).read_text(encoding="utf-8"))
    assert data == {
        "format": 1,
        "data_folder": str(tmp_path / "d"),
        "last_user": "a",
        "window": None,
    }
    save_settings(tmp_path, AppSettings(window=(1024, 768)))
    data = json.loads((tmp_path / SETTINGS_FILE).read_text(encoding="utf-8"))
    assert data == {
        "format": 1,
        "data_folder": None,
        "last_user": None,
        "window": [1024, 768],
    }


def test_save_creates_missing_parents_and_leaves_no_temp_file(tmp_path: Path) -> None:
    folder = tmp_path / "a" / "b" / "c"
    save_settings(folder, AppSettings(last_user="x"))
    assert [p.name for p in folder.iterdir()] == [SETTINGS_FILE]


def test_not_json_gives_defaults_and_one_warning(tmp_path: Path, caplog) -> None:
    (tmp_path / SETTINGS_FILE).write_text("{not json", encoding="utf-8")
    assert load_settings(tmp_path) == AppSettings()
    (warning,) = _warnings(caplog)
    assert SETTINGS_FILE in warning.getMessage()


def test_binary_file_gives_defaults_and_one_warning(tmp_path: Path, caplog) -> None:
    (tmp_path / SETTINGS_FILE).write_bytes(b"\xff\xfe\x00")
    assert load_settings(tmp_path) == AppSettings()
    assert len(_warnings(caplog)) == 1


def test_unreadable_file_gives_defaults_and_one_warning(tmp_path: Path, caplog) -> None:
    (tmp_path / SETTINGS_FILE).mkdir()  # a folder where the file should be
    assert load_settings(tmp_path) == AppSettings()
    (warning,) = _warnings(caplog)
    assert SETTINGS_FILE in warning.getMessage()


def test_a_json_list_gives_defaults_and_one_warning(tmp_path: Path, caplog) -> None:
    (tmp_path / SETTINGS_FILE).write_text("[1, 2]", encoding="utf-8")
    assert load_settings(tmp_path) == AppSettings()
    (warning,) = _warnings(caplog)
    assert SETTINGS_FILE in warning.getMessage()


def test_a_wrong_type_drops_only_that_field(tmp_path: Path, caplog) -> None:
    data = {"format": 1, "data_folder": 12, "last_user": "elodie"}
    (tmp_path / SETTINGS_FILE).write_text(json.dumps(data), encoding="utf-8")
    assert load_settings(tmp_path) == AppSettings(data_folder=None, last_user="elodie")
    (warning,) = _warnings(caplog)
    message = warning.getMessage()
    assert SETTINGS_FILE in message
    assert "data_folder" in message


def test_two_wrong_fields_give_one_warning(tmp_path: Path, caplog) -> None:
    data = {"data_folder": ["a"], "last_user": 3}
    (tmp_path / SETTINGS_FILE).write_text(json.dumps(data), encoding="utf-8")
    assert load_settings(tmp_path) == AppSettings()
    assert len(_warnings(caplog)) == 1


def test_a_relative_data_folder_is_a_wrong_type(tmp_path: Path, caplog) -> None:
    data = {"data_folder": "relative/data", "last_user": "a"}
    (tmp_path / SETTINGS_FILE).write_text(json.dumps(data), encoding="utf-8")
    assert load_settings(tmp_path) == AppSettings(last_user="a")
    (warning,) = _warnings(caplog)
    assert SETTINGS_FILE in warning.getMessage()


def test_unknown_keys_are_ignored(tmp_path: Path, caplog) -> None:
    data = {"format": 7, "theme": "dark", "last_user": "a"}
    (tmp_path / SETTINGS_FILE).write_text(json.dumps(data), encoding="utf-8")
    assert load_settings(tmp_path) == AppSettings(last_user="a")
    assert not _warnings(caplog)


def test_an_old_file_without_window_loads_silently(tmp_path: Path, caplog) -> None:
    data = {"format": 1, "data_folder": None, "last_user": "a"}
    (tmp_path / SETTINGS_FILE).write_text(json.dumps(data), encoding="utf-8")
    assert load_settings(tmp_path) == AppSettings(last_user="a")
    assert not _warnings(caplog)


@pytest.mark.parametrize("window", [[200, 200], [20000, 20000], [1280, 800]])
def test_a_good_window_loads_as_a_tuple(tmp_path: Path, caplog, window) -> None:
    (tmp_path / SETTINGS_FILE).write_text(
        json.dumps({"window": window}), encoding="utf-8"
    )
    assert load_settings(tmp_path).window == tuple(window)
    assert not _warnings(caplog)


@pytest.mark.parametrize(
    "window",
    [
        [199, 800],
        [800, 20001],
        [800],
        [800, 600, 400],
        [],
        [800.0, 600],
        ["800", "600"],
        [True, 600],
        [None, 600],
        "800x600",
        {"w": 800, "h": 600},
        800,
    ],
)
def test_a_bad_window_is_dropped_with_one_warning(
    tmp_path: Path, caplog, window
) -> None:
    data = {"window": window, "last_user": "a"}
    (tmp_path / SETTINGS_FILE).write_text(json.dumps(data), encoding="utf-8")
    assert load_settings(tmp_path) == AppSettings(last_user="a", window=None)
    (warning,) = _warnings(caplog)
    assert SETTINGS_FILE in warning.getMessage() and "window" in warning.getMessage()


def test_language_defaults_to_none_and_round_trips(tmp_path: Path) -> None:
    assert AppSettings().language is None
    saved = AppSettings(language="it")
    save_settings(tmp_path, saved)
    assert load_settings(tmp_path) == saved
    data = json.loads((tmp_path / SETTINGS_FILE).read_text(encoding="utf-8"))
    assert data["language"] == "it"


def test_an_old_file_without_language_loads_silently(tmp_path: Path, caplog) -> None:
    data = {"format": 1, "last_user": "a", "window": [800, 600]}
    (tmp_path / SETTINGS_FILE).write_text(json.dumps(data), encoding="utf-8")
    assert load_settings(tmp_path).language is None
    assert not _warnings(caplog)


@pytest.mark.parametrize("code", ["en", "it", "pt_BR", "zh-Hans", "abcdefgh"])
def test_a_good_language_loads(tmp_path: Path, caplog, code) -> None:
    (tmp_path / SETTINGS_FILE).write_text(
        json.dumps({"language": code}), encoding="utf-8"
    )
    assert load_settings(tmp_path).language == code
    assert not _warnings(caplog)


@pytest.mark.parametrize(
    "code", ["e", "abcdefghi", "", "en us", "it/x", "../x", "en1", 5, ["en"], True]
)
def test_a_bad_language_is_dropped_with_one_warning(
    tmp_path: Path, caplog, code
) -> None:
    data = {"language": code, "last_user": "a"}
    (tmp_path / SETTINGS_FILE).write_text(json.dumps(data), encoding="utf-8")
    assert load_settings(tmp_path) == AppSettings(last_user="a", language=None)
    (warning,) = _warnings(caplog)
    assert SETTINGS_FILE in warning.getMessage()
    assert "language" in warning.getMessage()


def test_font_defaults_to_inter_and_is_saved_only_when_not_the_default(
    tmp_path: Path,
) -> None:
    assert AppSettings().font == "inter"
    save_settings(tmp_path, AppSettings())
    data = json.loads((tmp_path / SETTINGS_FILE).read_text(encoding="utf-8"))
    assert "font" not in data
    save_settings(tmp_path, AppSettings(font="system"))
    data = json.loads((tmp_path / SETTINGS_FILE).read_text(encoding="utf-8"))
    assert data["font"] == "system"
    assert load_settings(tmp_path) == AppSettings(font="system")


def test_an_old_file_without_font_loads_silently(tmp_path: Path, caplog) -> None:
    data = {"format": 1, "last_user": "a", "language": "it"}
    (tmp_path / SETTINGS_FILE).write_text(json.dumps(data), encoding="utf-8")
    assert load_settings(tmp_path).font == "inter"
    assert not _warnings(caplog)


@pytest.mark.parametrize("font", ["inter", "system"])
def test_a_good_font_loads(tmp_path: Path, caplog, font) -> None:
    (tmp_path / SETTINGS_FILE).write_text(json.dumps({"font": font}), encoding="utf-8")
    assert load_settings(tmp_path).font == font
    assert not _warnings(caplog)


@pytest.mark.parametrize("font", ["Inter", "arial", "", 5, ["inter"], True, ["a"]])
def test_a_bad_font_loads_as_inter_with_one_warning(
    tmp_path: Path, caplog, font
) -> None:
    data = {"font": font, "last_user": "a"}
    (tmp_path / SETTINGS_FILE).write_text(json.dumps(data), encoding="utf-8")
    assert load_settings(tmp_path) == AppSettings(last_user="a", font="inter")
    (warning,) = _warnings(caplog)
    assert SETTINGS_FILE in warning.getMessage() and "font" in warning.getMessage()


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


# --- a damaged file is never lost ---


@pytest.mark.parametrize(
    "content", [b"{not json", b"[1, 2]", b"\xff\xfe", b"", b"null"]
)
def test_a_file_that_is_not_a_json_object_is_damaged(
    tmp_path: Path, content: bytes
) -> None:
    (tmp_path / SETTINGS_FILE).write_bytes(content)
    assert is_damaged(tmp_path)


def test_a_good_or_missing_file_is_not_damaged(tmp_path: Path) -> None:
    assert not is_damaged(tmp_path)
    assert not is_damaged(tmp_path / "no-such-folder")
    save_settings(tmp_path, AppSettings(language="it"))
    assert not is_damaged(tmp_path)
    # A well-formed object with a wrong field is loaded with that field ignored: not damaged.
    (tmp_path / SETTINGS_FILE).write_text('{"window": "wide"}', encoding="utf-8")
    assert not is_damaged(tmp_path)


def test_saving_over_a_damaged_file_keeps_its_bytes_beside_it(tmp_path: Path) -> None:
    (tmp_path / SETTINGS_FILE).write_bytes(b'{"data_folder": "/lab/data", oops')
    save_settings(tmp_path, AppSettings(language="it"))
    kept = tmp_path / (SETTINGS_FILE + DAMAGED_SUFFIX)
    assert kept.read_bytes() == b'{"data_folder": "/lab/data", oops'
    assert load_settings(tmp_path).language == "it"
    assert not is_damaged(tmp_path)


def test_an_existing_damaged_copy_is_kept_not_overwritten(tmp_path: Path) -> None:
    kept = tmp_path / (SETTINGS_FILE + DAMAGED_SUFFIX)
    kept.write_bytes(b"the first one")
    (tmp_path / SETTINGS_FILE).write_bytes(b"{second")
    save_settings(tmp_path, AppSettings())
    assert kept.read_bytes() == b"the first one"


def test_saving_over_a_good_file_makes_no_copy(tmp_path: Path) -> None:
    save_settings(tmp_path, AppSettings(language="it"))
    save_settings(tmp_path, AppSettings(language="en"))
    assert not (tmp_path / (SETTINGS_FILE + DAMAGED_SUFFIX)).exists()


def test_keep_damaged_copy_says_where_and_does_nothing_when_all_is_well(
    tmp_path: Path,
) -> None:
    assert keep_damaged_copy(tmp_path) is None
    (tmp_path / SETTINGS_FILE).write_bytes(b"{")
    kept = keep_damaged_copy(tmp_path)
    assert kept == tmp_path / (SETTINGS_FILE + DAMAGED_SUFFIX)
    assert kept.read_bytes() == b"{"
    assert (tmp_path / SETTINGS_FILE).read_bytes() == b"{"  # a copy, not a move
    assert keep_damaged_copy(tmp_path) == kept  # again: the same copy, untouched


def test_simulated_defaults_to_off_is_saved_only_when_on_and_round_trips(
    tmp_path: Path,
) -> None:
    assert AppSettings().simulated is False
    save_settings(tmp_path, AppSettings())
    data = json.loads((tmp_path / SETTINGS_FILE).read_text(encoding="utf-8"))
    assert "simulated" not in data
    save_settings(tmp_path, AppSettings(simulated=True))
    data = json.loads((tmp_path / SETTINGS_FILE).read_text(encoding="utf-8"))
    assert data["simulated"] is True
    assert load_settings(tmp_path) == AppSettings(simulated=True)


def test_an_old_file_without_simulated_loads_silently(tmp_path: Path, caplog) -> None:
    (tmp_path / SETTINGS_FILE).write_text(
        json.dumps({"format": 1, "last_user": "a"}), encoding="utf-8"
    )
    with caplog.at_level(logging.DEBUG):
        assert load_settings(tmp_path) == AppSettings(last_user="a")
    assert not caplog.records


@pytest.mark.parametrize("value", ["yes", 1, 0, [True], {}])
def test_a_bad_simulated_loads_as_off_with_one_warning(
    tmp_path: Path, caplog, value: object
) -> None:
    (tmp_path / SETTINGS_FILE).write_text(
        json.dumps({"format": 1, "last_user": "a", "simulated": value}),
        encoding="utf-8",
    )
    assert load_settings(tmp_path) == AppSettings(last_user="a", simulated=False)
    (warning,) = _warnings(caplog)
    assert "simulated" in warning.getMessage()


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


def test_other_language_defaults_to_none_and_round_trips(tmp_path: Path) -> None:
    assert AppSettings().other_language is None
    save_settings(tmp_path, AppSettings())
    data = json.loads((tmp_path / SETTINGS_FILE).read_text(encoding="utf-8"))
    assert "other_language" not in data
    saved = AppSettings(language="en", other_language="de")
    save_settings(tmp_path, saved)
    assert load_settings(tmp_path) == saved
    data = json.loads((tmp_path / SETTINGS_FILE).read_text(encoding="utf-8"))
    assert data["other_language"] == "de"


@pytest.mark.parametrize("code", ["e", "en us", "../x", 5, ["it"], True])
def test_a_bad_other_language_is_dropped_alone(tmp_path: Path, caplog, code) -> None:
    data = {"other_language": code, "language": "it", "last_user": "a"}
    (tmp_path / SETTINGS_FILE).write_text(json.dumps(data), encoding="utf-8")
    assert load_settings(tmp_path) == AppSettings(last_user="a", language="it")
    (warning,) = _warnings(caplog)
    assert "other_language" in warning.getMessage()


def test_queue_notifications_default_to_on_are_saved_only_when_off_and_round_trip(
    tmp_path: Path,
) -> None:
    assert AppSettings().queue_notifications is True
    save_settings(tmp_path, AppSettings())
    data = json.loads((tmp_path / SETTINGS_FILE).read_text(encoding="utf-8"))
    assert "queue_notifications" not in data
    save_settings(tmp_path, AppSettings(queue_notifications=False))
    data = json.loads((tmp_path / SETTINGS_FILE).read_text(encoding="utf-8"))
    assert data["queue_notifications"] is False
    assert load_settings(tmp_path) == AppSettings(queue_notifications=False)


@pytest.mark.parametrize("value", ["no", 0, [False]])
def test_a_bad_queue_notifications_loads_as_on_with_one_warning(
    tmp_path: Path, caplog, value: object
) -> None:
    (tmp_path / SETTINGS_FILE).write_text(
        json.dumps({"format": 1, "queue_notifications": value}), encoding="utf-8"
    )
    with caplog.at_level(logging.WARNING):
        assert load_settings(tmp_path).queue_notifications is True
    assert len(caplog.records) == 1


def test_intro_seen_defaults_to_false_is_saved_only_when_true_and_round_trips(
    tmp_path: Path,
) -> None:
    assert AppSettings().intro_seen is False
    save_settings(tmp_path, AppSettings())
    data = json.loads((tmp_path / SETTINGS_FILE).read_text(encoding="utf-8"))
    assert "intro_seen" not in data
    assert load_settings(tmp_path).intro_seen is False
    save_settings(tmp_path, AppSettings(intro_seen=True))
    data = json.loads((tmp_path / SETTINGS_FILE).read_text(encoding="utf-8"))
    assert data["intro_seen"] is True
    assert load_settings(tmp_path) == AppSettings(intro_seen=True)


@pytest.mark.parametrize("value", ["yes", 1, [True]])
def test_a_bad_intro_seen_loads_as_false_with_one_warning(
    tmp_path: Path, caplog, value: object
) -> None:
    (tmp_path / SETTINGS_FILE).write_text(
        json.dumps({"format": 1, "intro_seen": value}), encoding="utf-8"
    )
    with caplog.at_level(logging.WARNING):
        assert load_settings(tmp_path).intro_seen is False
    assert len(caplog.records) == 1
    assert "intro_seen" in caplog.records[0].getMessage()


def test_update_check_defaults_to_on_is_saved_only_when_off_and_round_trips(
    tmp_path: Path,
) -> None:
    assert AppSettings().update_check is True
    save_settings(tmp_path, AppSettings())
    data = json.loads((tmp_path / SETTINGS_FILE).read_text(encoding="utf-8"))
    assert "update_check" not in data
    save_settings(tmp_path, AppSettings(update_check=False))
    data = json.loads((tmp_path / SETTINGS_FILE).read_text(encoding="utf-8"))
    assert data["update_check"] is False
    assert load_settings(tmp_path) == AppSettings(update_check=False)


@pytest.mark.parametrize("value", ["no", 0, [False]])
def test_a_bad_update_check_loads_as_on_with_one_warning(
    tmp_path: Path, caplog, value: object
) -> None:
    (tmp_path / SETTINGS_FILE).write_text(
        json.dumps({"format": 1, "update_check": value}), encoding="utf-8"
    )
    with caplog.at_level(logging.WARNING):
        assert load_settings(tmp_path).update_check is True
    assert len(caplog.records) == 1
