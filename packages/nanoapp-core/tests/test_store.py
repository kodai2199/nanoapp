"""store: the one way a file we keep is read, written whole or not at all, and set aside when damaged."""

import os
import threading
import time

import pytest

import nanoapp_core.store as store_module
from nanoapp_core.store import Store, StoreRefused, read_json


def _names(folder):
    return sorted(p.name for p in folder.iterdir())


# -- reading -----------------------------------------------------------------------------


def test_a_missing_file_reads_as_none_and_nothing_is_made(tmp_path):
    assert Store(tmp_path / "x.json", 1).read() is None
    assert list(tmp_path.iterdir()) == []


def test_a_file_reads_back_as_it_was_written(tmp_path):
    store = Store(tmp_path / "x.json", None)
    store.write({"name": "Zoë", "n": [1, 2]})
    assert store.read() == {"name": "Zoë", "n": [1, 2]}


@pytest.mark.parametrize(
    "content",
    [b"{not json", b"\xff\xfe\x00", b"[1, 2]", b""],
    ids=["not parseable", "not UTF-8", "not an object", "empty"],
)
def test_a_damaged_json_file_is_set_aside_and_reads_as_none(tmp_path, content):
    path = tmp_path / "x.json"
    path.write_bytes(content)
    assert Store(path, 1).read() is None
    assert _names(tmp_path) == ["x.json.damaged"]
    assert (tmp_path / "x.json.damaged").read_bytes() == content


def test_read_kept_says_where_a_damaged_file_went(tmp_path):
    store = Store(tmp_path / "x.json", 1)
    assert store.read_kept() == (None, None)  # missing: nothing moved
    store.write({"a": 1})
    assert store.read_kept() == ({"format": 1, "a": 1}, None)
    store.path.write_text("{bad", encoding="utf-8")
    assert store.read_kept() == (None, tmp_path / "x.json.damaged")


@pytest.mark.parametrize(
    "content", [b"a = [", b"\xff\xfe\x00"], ids=["not parseable", "not UTF-8"]
)
def test_a_damaged_toml_file_is_set_aside_and_reads_as_none(tmp_path, content):
    path = tmp_path / "x.toml"
    path.write_bytes(content)
    assert Store(path, None, "toml").read() is None
    assert _names(tmp_path) == ["x.toml.damaged"]


def test_a_toml_file_reads_as_a_dict(tmp_path):
    path = tmp_path / "x.toml"
    path.write_text('format = 1\nname = "a"\n', encoding="utf-8")
    assert Store(path, 1, "toml").read() == {"format": 1, "name": "a"}


def test_a_file_of_another_version_is_refused_and_not_moved(tmp_path):
    path = tmp_path / "x.json"
    path.write_text('{"format": 2, "a": 1}', encoding="utf-8")
    with pytest.raises(StoreRefused) as refused:
        Store(path, 1).read()
    assert (refused.value.path, refused.value.found, refused.value.wanted) == (
        path,
        2,
        1,
    )
    assert _names(tmp_path) == ["x.json"]


@pytest.mark.parametrize("text", ['{"a": 1}', '{"format": true}', '{"format": "1"}'])
def test_a_file_without_the_version_or_with_another_kind_of_it_is_refused(
    tmp_path, text
):
    path = tmp_path / "x.json"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(StoreRefused):
        Store(path, 1).read()
    assert _names(tmp_path) == ["x.json"]


def test_a_store_without_a_version_asks_for_none(tmp_path):
    path = tmp_path / "x.json"
    path.write_text('{"format": 7}', encoding="utf-8")
    assert Store(path, None).read() == {"format": 7}


def test_a_folder_in_the_files_place_is_an_error_and_is_not_moved(tmp_path):
    (tmp_path / "x.json").mkdir()
    with pytest.raises(OSError):
        Store(tmp_path / "x.json", 1).read()
    assert _names(tmp_path) == ["x.json"]


def test_a_file_that_cannot_be_read_is_an_error_and_is_not_moved(tmp_path, monkeypatch):
    path = tmp_path / "x.toml"
    path.write_text("a = 1\n", encoding="utf-8")
    real = type(path).read_text

    def refuse(self, *args, **kwargs):
        if self == path:
            raise PermissionError(13, "Permission denied")
        return real(self, *args, **kwargs)

    monkeypatch.setattr(type(path), "read_text", refuse)
    with pytest.raises(PermissionError):
        Store(path, None, "toml").read()
    monkeypatch.undo()
    assert _names(tmp_path) == ["x.toml"]


def test_read_json_raises_what_callers_expect(tmp_path):
    with pytest.raises(FileNotFoundError):
        read_json(tmp_path / "x.json")
    path = tmp_path / "x.json"
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(ValueError):
        read_json(path)
    path.write_bytes(b"\xff\xfe\x00")
    with pytest.raises(ValueError):
        read_json(path)
    assert path.exists()


# -- writing -----------------------------------------------------------------------------


def test_write_puts_the_version_first_and_keeps_the_text_readable(tmp_path):
    path = tmp_path / "x.json"
    Store(path, 3).write({"name": "Zoë", "format": 99, "n": [1, 2]})
    text = path.read_text(encoding="utf-8")
    assert text.startswith('{\n  "format": 3,\n  "name": "Zoë"')
    assert text.endswith("}\n")
    assert Store(path, 3).read() == {"format": 3, "name": "Zoë", "n": [1, 2]}


def test_write_without_a_version_adds_no_field(tmp_path):
    Store(tmp_path / "x.json", None).write({"a": 1})
    assert read_json(tmp_path / "x.json") == {"a": 1}


def test_write_leaves_no_temp_file(tmp_path):
    store = Store(tmp_path / "x.json", None)
    store.write({"a": 1})
    store.write({"a": 2})
    assert _names(tmp_path) == ["x.json"]
    assert store.read() == {"a": 2}


def test_a_write_that_fails_half_way_leaves_the_old_file_and_no_temp(tmp_path):
    store = Store(tmp_path / "x.json", None)
    store.write({"a": 1})
    with pytest.raises(TypeError):
        store.write({"a": 2, "b": object()})  # the serialiser fails after "a"
    assert store.read() == {"a": 1}
    assert _names(tmp_path) == ["x.json"]


def test_a_write_that_fails_first_time_leaves_nothing(tmp_path):
    with pytest.raises(TypeError):
        Store(tmp_path / "x.json", None).write({"b": object()})
    assert list(tmp_path.iterdir()) == []


def test_a_write_into_a_missing_folder_fails_and_leaves_no_temp(tmp_path):
    with pytest.raises(OSError):
        Store(tmp_path / "gone" / "x.json", None).write({"a": 1})
    assert list(tmp_path.iterdir()) == []


def test_a_toml_store_has_no_writer_for_a_dict(tmp_path):
    with pytest.raises(ValueError):
        Store(tmp_path / "x.toml", 1, "toml").write({"a": 1})
    assert list(tmp_path.iterdir()) == []


def test_write_text_replaces_the_text_whole(tmp_path):
    store = Store(tmp_path / "x.toml", None, "toml")
    store.write_text("a = 1\n")
    store.write_text("a = 2\n")
    assert (tmp_path / "x.toml").read_text(encoding="utf-8") == "a = 2\n"
    assert _names(tmp_path) == ["x.toml"]


def test_write_text_keeps_line_endings_as_given(tmp_path):
    Store(tmp_path / "x.cfg", None).write_text("a = 1\r\nb = 2\r\n")
    assert (tmp_path / "x.cfg").read_bytes() == b"a = 1\r\nb = 2\r\n"


def test_an_exclusive_write_leaves_an_existing_file_alone(tmp_path):
    store = Store(tmp_path / "x.toml", None, "toml")
    assert store.write_text("a = 1\n", exclusive=True) is True
    assert store.write_text("a = 2\n", exclusive=True) is False
    assert (tmp_path / "x.toml").read_text(encoding="utf-8") == "a = 1\n"
    assert _names(tmp_path) == ["x.toml"]


def test_an_exclusive_write_without_hard_links_still_creates_the_file(
    tmp_path, monkeypatch
):
    def no_links(src, dst):
        raise OSError("no hard links here")

    monkeypatch.setattr(os, "link", no_links)
    store = Store(tmp_path / "x.toml", None, "toml")
    assert store.write_text("a = 1\n", exclusive=True) is True
    assert store.write_text("a = 2\n", exclusive=True) is False
    assert (tmp_path / "x.toml").read_text(encoding="utf-8") == "a = 1\n"
    assert _names(tmp_path) == ["x.toml"]


def test_writing_gives_a_path_that_takes_the_files_name_when_done(tmp_path):
    store = Store(tmp_path / "x.bin", None)
    with store.writing() as part:
        part.write_bytes(b"1234")
        assert not store.path.exists()
    assert store.path.read_bytes() == b"1234"
    assert _names(tmp_path) == ["x.bin"]


def test_writing_that_fails_leaves_the_old_file_and_no_part(tmp_path):
    store = Store(tmp_path / "x.bin", None)
    store.path.write_bytes(b"old")
    with pytest.raises(RuntimeError):
        with store.writing() as part:
            part.write_bytes(b"12")
            raise RuntimeError("cut short")
    assert store.path.read_bytes() == b"old"
    assert _names(tmp_path) == ["x.bin"]


class _Only:
    """A stand-in for a module (``os``, ``time``) in ``store`` alone: ``changes`` apply on the calling thread only.

    Patching the real module's attributes would reach every thread of the process, the test runner's own among them
    (a ``time.sleep`` that returns at once makes any polling loop of theirs spin).
    """

    def __init__(self, real, **changes) -> None:
        self._real, self._changes, self._owner = real, changes, threading.get_ident()

    def __getattr__(self, name):
        if name in self._changes and threading.get_ident() == self._owner:
            return self._changes[name]
        return getattr(self._real, name)


def _flaky_replace(monkeypatch, failures):
    """Make ``os.replace`` raise PermissionError ``failures`` times, then work; return the call log."""
    real, calls, pauses = os.replace, [], []

    def replace(src, dst):
        calls.append(dst)
        if len(calls) <= failures:
            raise PermissionError(13, "in use")
        real(src, dst)

    monkeypatch.setattr(store_module, "os", _Only(os, replace=replace))
    monkeypatch.setattr(store_module, "time", _Only(time, sleep=pauses.append))
    return calls, pauses


def test_the_part_is_named_for_the_process_and_thread_so_writers_never_share_it(
    tmp_path, monkeypatch
):
    names = []
    real = os.replace

    def spy(src, dst):
        names.append(os.path.basename(src))
        real(src, dst)

    monkeypatch.setattr(os, "replace", spy)
    Store(tmp_path / "x.json", None).write({"a": 1})
    assert names == [f".x.json.{os.getpid()}.{threading.get_ident()}.tmp"]


def test_threads_writing_one_file_leave_a_whole_file_and_no_part(tmp_path):
    store = Store(tmp_path / "x.json", None)
    threads = [
        threading.Thread(
            target=lambda n=n: [store.write({"n": n, "i": i}) for i in range(20)]
        )
        for n in range(4)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert set(store.read()) == {"n", "i"}
    assert _names(tmp_path) == ["x.json"]


def test_write_tries_again_when_the_file_is_in_use(tmp_path, monkeypatch):
    store = Store(tmp_path / "x.json", None)
    calls, pauses = _flaky_replace(monkeypatch, 2)
    store.write({"a": 1})
    assert store.read() == {"a": 1}
    assert len(calls) == 3
    assert pauses == [0.05, 0.05]
    assert _names(tmp_path) == ["x.json"]


def test_write_gives_up_after_five_retries(tmp_path, monkeypatch):
    store = Store(tmp_path / "x.json", None)
    store.write({"a": 0})
    calls, pauses = _flaky_replace(monkeypatch, 99)
    with pytest.raises(PermissionError):
        store.write({"a": 1})
    assert len(calls) == 6
    assert pauses == [0.05] * 5
    assert store.read() == {"a": 0}
    assert _names(tmp_path) == ["x.json"]


# -- setting aside -----------------------------------------------------------------------


def test_set_aside_of_a_missing_file_is_none(tmp_path):
    assert Store(tmp_path / "x.json", 1).set_aside() is None
    assert list(tmp_path.iterdir()) == []


def test_set_aside_takes_a_free_name_and_never_overwrites_an_earlier_copy(tmp_path):
    path = tmp_path / "x.json"
    store = Store(path, 1)
    where = []
    for text in ("first", "second", "third"):
        path.write_text(text, encoding="utf-8")
        where.append(store.set_aside())
    assert [p.name for p in where] == [
        "x.json.damaged",
        "x.json.damaged.2",
        "x.json.damaged.3",
    ]
    assert {p.name: p.read_text(encoding="utf-8") for p in where} == {
        "x.json.damaged": "first",
        "x.json.damaged.2": "second",
        "x.json.damaged.3": "third",
    }
    assert _names(tmp_path) == sorted(p.name for p in where)


def test_set_aside_moves_a_file_whatever_it_holds(tmp_path):
    path = tmp_path / "x.toml"
    path.write_text("format = 9\n", encoding="utf-8")
    assert Store(path, 1, "toml").set_aside() == tmp_path / "x.toml.damaged"
    assert not path.exists()


def test_set_aside_that_cannot_move_the_file_says_so(tmp_path, monkeypatch):
    path = tmp_path / "x.json"
    path.write_text("{", encoding="utf-8")

    def refuse(src, dst):
        raise PermissionError(13, "in use")

    monkeypatch.setattr(os, "replace", refuse)
    with pytest.raises(OSError):
        Store(path, 1).set_aside()
    assert path.read_text(encoding="utf-8") == "{"
