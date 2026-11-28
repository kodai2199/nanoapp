"""No test writes under the real home folder (M3 spec, F14); see the root conftest.py."""

import os
from pathlib import Path

import pytest
from nanoapp_core.names import system_folders

REAL_HOME = Path(os.environ["NANOAPP_TEST_REAL_HOME"])


def test_home_and_system_folders_are_not_the_real_ones() -> None:
    fake = Path.home()
    assert fake != REAL_HOME
    folders = system_folders()
    # On Windows the temporary folder, and so the fake home, lies inside the real home.
    for folder in (folders.settings, folders.logs, folders.documents):
        assert folder.is_relative_to(fake), folder


def test_writing_under_the_real_home_is_refused() -> None:
    probe = REAL_HOME / ".nanoapp-test-guard-probe"
    folder = REAL_HOME / ".nanoapp-test-guard-folder"
    with pytest.raises(PermissionError, match="real home"):
        probe.write_text("x", encoding="utf-8")
    with pytest.raises(PermissionError, match="real home"):
        folder.mkdir()
    assert not probe.exists() and not folder.exists()


def test_writing_under_a_temporary_folder_is_allowed(tmp_path: Path) -> None:
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "b.txt").write_text("x", encoding="utf-8")
    assert (tmp_path / "a" / "b.txt").read_text(encoding="utf-8") == "x"
