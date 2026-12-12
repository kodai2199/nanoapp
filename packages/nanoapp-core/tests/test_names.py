"""Folder names valid everywhere, unique folders, the per-user folders of each system."""

from __future__ import annotations

import threading
import unicodedata
from datetime import datetime
from pathlib import Path

import pytest
from nanoapp_core.names import (
    plain_text,
    SystemFolders,
    folder_name,
    START_STAMP,
    free_name,
    natural_key,
    run_folder_name,
    system_folders,
    unique_folder,
)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("S12 sweep", "S12 sweep"),
        ("V=1.5+2, a-b.c", "V=1.5+2, a-b.c"),
        ("CON", "CON_"),
        ("con", "con_"),
        ("con.txt", "con_.txt"),
        ("Nul.tar.gz", "Nul_.tar.gz"),
        ("COM1", "COM1_"),
        ("lpt9", "lpt9_"),
        ("COM0", "COM0"),
        ("CONSOLE", "CONSOLE"),
        ("a/b", "a_b"),
        ("a\\b", "a_b"),
        ('<>:"|?*', "_______"),
        ("a\x00b\x7fc", "a_b_c"),
        ("  name  ", "name"),
        ("name...", "name"),
        (". name. .", "name"),
        ("a  \t b\n\nc", "a b c"),
        ("Élodie", "Élodie"),
        ("", "unnamed"),
        ("   ", "unnamed"),
        ("....", "unnamed"),
    ],
)
def test_folder_name(text, expected):
    assert folder_name(text) == expected


def test_folder_name_normalises_to_nfc():
    nfd = unicodedata.normalize("NFD", "Élodie")
    assert nfd != "Élodie"
    assert folder_name(nfd) == "Élodie"
    assert unicodedata.is_normalized("NFC", folder_name(nfd))


def test_folder_name_fallback():
    assert folder_name("", fallback="run") == "run"
    assert folder_name("///") == "___"


def test_folder_name_limits_characters():
    out = folder_name("x" * 300)
    assert out == "x" * 80
    assert folder_name("x" * 300, limit=10) == "x" * 10


def test_folder_name_limits_bytes_on_a_character_boundary():
    out = folder_name("😀" * 100)
    assert out == "😀" * 50
    assert len(out.encode("utf-8")) <= 200
    assert folder_name("é" * 150) == "é" * 80


def test_folder_name_strips_again_after_the_cut():
    assert folder_name("ab. " + "c" * 10, limit=3) == "ab"
    assert folder_name(". . .", limit=2) == "unnamed"


def test_free_name_makes_nothing_and_skips_taken_names(tmp_path):
    assert free_name(tmp_path, "a") == "a"
    (tmp_path / "a").mkdir()
    (tmp_path / "A (2)").mkdir()
    assert free_name(tmp_path, "a") == "a (3)"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["A (2)", "a"]


def test_free_name_does_not_count_the_own_folder(tmp_path):
    (tmp_path / "S12").mkdir()
    assert free_name(tmp_path, "s12", own=tmp_path / "S12") == "s12"
    assert free_name(tmp_path, "s12") == "s12 (2)"


def test_free_name_in_a_missing_parent_is_the_name(tmp_path):
    assert free_name(tmp_path / "missing", "x") == "x"


def test_unique_folder_numbers_the_second(tmp_path):
    first = unique_folder(tmp_path, "S12")
    second = unique_folder(tmp_path, "S12")
    third = unique_folder(tmp_path, "S12")
    assert first == tmp_path / "S12"
    assert second == tmp_path / "S12 (2)"
    assert third == tmp_path / "S12 (3)"
    assert all(p.is_dir() for p in (first, second, third))


def test_unique_folder_compares_case_insensitively(tmp_path):
    (tmp_path / "S12").mkdir()
    again = unique_folder(tmp_path, "s12")
    assert again.name == "s12 (2)"
    assert again.is_dir()


def test_unique_folder_skips_a_taken_number(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "A (2)").mkdir()
    assert unique_folder(tmp_path, "a").name == "a (3)"


def test_unique_folder_needs_the_parent(tmp_path):
    with pytest.raises(OSError):
        unique_folder(tmp_path / "missing", "x")


def test_unique_folder_ten_threads_get_ten_folders(tmp_path):
    results: list[Path] = []
    barrier = threading.Barrier(10)

    def work():
        barrier.wait()
        results.append(unique_folder(tmp_path, "run"))

    threads = [threading.Thread(target=work) for _ in range(10)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(set(results)) == 10
    assert len(list(tmp_path.iterdir())) == 10


def test_system_folders_linux_defaults(tmp_path):
    f = system_folders({}, "linux", tmp_path)
    assert f.settings == tmp_path / ".config" / "nanoapp"
    assert f.logs == tmp_path / ".local" / "state" / "nanoapp" / "logs"
    assert f.documents == tmp_path / "Documents"
    assert f.data == tmp_path / "Documents" / "NanoApp"


def test_system_folders_linux_xdg(tmp_path):
    env = {
        "XDG_CONFIG_HOME": str(tmp_path / "cfg"),
        "XDG_STATE_HOME": str(tmp_path / "state"),
        "XDG_DOCUMENTS_DIR": str(tmp_path / "docs"),
    }
    f = system_folders(env, "linux", tmp_path / "home")
    assert f.settings == tmp_path / "cfg" / "nanoapp"
    assert f.logs == tmp_path / "state" / "nanoapp" / "logs"
    assert f.documents == tmp_path / "docs"


def test_system_folders_linux_ignores_empty_and_relative_xdg(tmp_path):
    env = {
        "XDG_CONFIG_HOME": "",
        "XDG_STATE_HOME": "rel/state",
        "XDG_DOCUMENTS_DIR": "docs",
    }
    f = system_folders(env, "linux", tmp_path)
    assert f.settings == tmp_path / ".config" / "nanoapp"
    assert f.logs == tmp_path / ".local" / "state" / "nanoapp" / "logs"
    assert f.documents == tmp_path / "Documents"


def test_system_folders_windows(tmp_path):
    env = {
        "APPDATA": str(tmp_path / "Roaming"),
        "LOCALAPPDATA": str(tmp_path / "Local"),
        "USERPROFILE": str(tmp_path / "profile"),
    }
    f = system_folders(env, "win32", tmp_path / "home")
    assert f.settings == tmp_path / "Roaming" / "NanoApp"
    assert f.logs == tmp_path / "Local" / "NanoApp" / "Logs"
    assert f.documents == tmp_path / "profile" / "Documents"


def test_system_folders_windows_falls_back_to_home(tmp_path):
    f = system_folders({}, "win32", tmp_path)
    assert f.settings == tmp_path / "AppData" / "Roaming" / "NanoApp"
    assert f.logs == tmp_path / "AppData" / "Local" / "NanoApp" / "Logs"
    assert f.documents == tmp_path / "Documents"


def test_system_folders_macos(tmp_path):
    f = system_folders(
        {"XDG_CONFIG_HOME": str(tmp_path / "ignored")}, "darwin", tmp_path
    )
    assert f.settings == tmp_path / "Library" / "Application Support" / "NanoApp"
    assert f.logs == tmp_path / "Library" / "Logs" / "NanoApp"
    assert f.documents == tmp_path / "Documents"


def test_system_folders_creates_nothing(tmp_path):
    system_folders({}, "linux", tmp_path)
    system_folders({}, "darwin", tmp_path)
    system_folders({}, "win32", tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_system_folders_is_frozen(tmp_path):
    f = system_folders({}, "linux", tmp_path)
    assert isinstance(f, SystemFolders)
    with pytest.raises(AttributeError):
        f.settings = tmp_path  # type: ignore[misc]


WHEN = datetime(2026, 11, 28, 14, 2, 13)


def test_run_folder_name_has_date_experiment_name_and_parameters():
    name = run_folder_name(WHEN, "Transfer curve", "S12", [("vds", 0.1, "V")])
    assert name == "2026-11-28_140213_transfer-curve_S12_vds=0.1V"


def test_run_folder_name_without_name_or_parameters():
    assert run_folder_name(WHEN, "Gate sweep") == "2026-11-28_140213_gate-sweep"
    assert run_folder_name(WHEN, "Gate sweep", "  ") == "2026-11-28_140213_gate-sweep"


def test_run_folder_name_values_and_unsafe_text():
    name = run_folder_name(
        WHEN,
        "Map",
        "a/b",
        [("n", 3, None), ("fast", True, None), ("vg", -2e-05, "V"), ("tag", "x:y", "")],
    )
    assert name == "2026-11-28_140213_map_a_b_n=3_fast=true_vg=-2e-05V_tag=x_y"


def test_run_folder_name_of_a_run_not_begun_has_the_placeholder_for_the_time():
    name = run_folder_name(None, "Transfer curve", "S12", [("vds", 0.1, "V")])
    assert name == "YYYY-MM-DD_hhmmss_transfer-curve_S12_vds=0.1V"
    assert name.startswith(START_STAMP)


def test_run_folder_name_stays_short():
    name = run_folder_name(WHEN, "Sweep", "x" * 300)
    assert len(name) <= 120 and name.startswith("2026-11-28_140213_sweep_x")


def test_plain_text_is_the_text_or_the_english_one():
    assert plain_text("Gate") == "Gate"
    assert plain_text({"en": "Gate", "it": "Porta"}) == "Gate"
    assert plain_text({"it": "Porta"}) == "" and plain_text(None) == ""


def test_natural_key_reads_digits_as_numbers() -> None:
    names = ["S10", "S2", "chip 1", "S1", "s3"]
    assert sorted(names, key=natural_key) == ["chip 1", "S1", "S2", "s3", "S10"]
