"""jsonio: reading a JSON file fails with the errors callers expect. (The atomic write is in test_record.py.)"""

import pytest

from nanoapp_core.jsonio import read_json, write_json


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
