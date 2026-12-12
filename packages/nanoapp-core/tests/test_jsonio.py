"""jsonio: reading a JSON file fails with the errors callers expect. (The atomic write is in test_record.py.)"""

import pytest

from nanoapp_core import jsonio
from nanoapp_core.jsonio import read_json, rename, write_json


def test_a_missing_file_raises_file_not_found(tmp_path):
    with pytest.raises(FileNotFoundError):
        read_json(tmp_path / "x.json")


def test_unreadable_content_raises_value_error(tmp_path):
    path = tmp_path / "x.json"
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(ValueError):
        read_json(path)
    path.write_bytes(b"\xff\xfe\x00")
    with pytest.raises(ValueError):
        read_json(path)


def test_the_temp_file_is_removed_when_the_folder_is_missing(tmp_path):
    with pytest.raises(OSError):
        write_json(tmp_path / "gone" / "x.json", {"a": 1})
    assert list(tmp_path.iterdir()) == []


def test_a_rename_refused_for_a_moment_is_tried_again(tmp_path, monkeypatch):
    old = tmp_path / "old"
    old.mkdir()
    real = jsonio.os.rename
    refused = []

    def holding(src, dst):  # a reader holds a file in the folder, then lets go
        if len(refused) < 2:
            refused.append(src)
            raise PermissionError(5, "Access is denied")
        real(src, dst)

    monkeypatch.setattr(jsonio.os, "rename", holding)
    monkeypatch.setattr(jsonio, "_REPLACE_PAUSE", 0.0)
    rename(old, tmp_path / "new")
    assert (tmp_path / "new").is_dir() and len(refused) == 2


def test_a_rename_refused_for_good_raises_the_refusal(tmp_path, monkeypatch):
    def holding(src, dst):
        raise PermissionError(5, "Access is denied")

    monkeypatch.setattr(jsonio.os, "rename", holding)
    monkeypatch.setattr(jsonio, "_REPLACE_PAUSE", 0.0)
    with pytest.raises(PermissionError):
        rename(tmp_path, tmp_path / "new")
