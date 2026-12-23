"""store: the one way a file we keep is read, written whole or not at all, and set aside when damaged."""

import os
import threading
import time

import pytest

import nanoapp_core.store as store_module
from nanoapp_core.store import Store, StoreRefused, read_json, rename, resolved


def _names(folder):
    return sorted(p.name for p in folder.iterdir())


def test_resolved_gives_a_path_and_falls_back_to_the_input_when_it_cannot_resolve(
    tmp_path, monkeypatch
):
    assert resolved(str(tmp_path)) == tmp_path.resolve()
    assert resolved(tmp_path / "x" / "..") == tmp_path.resolve()

    def refuse(self, strict=False):
        raise OSError("loop")

    monkeypatch.setattr(type(tmp_path), "resolve", refuse)
    assert resolved(str(tmp_path)) == tmp_path
    assert resolved(tmp_path) == tmp_path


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


def test_a_write_that_fails_half_way_leaves_the_old_file_and_no_temp(tmp_path):
    store = Store(tmp_path / "x.json", None)
    store.write({"a": 1})
    with pytest.raises(TypeError):
        store.write({"a": 2, "b": object()})  # the serialiser fails after "a"
    assert store.read() == {"a": 1}
    assert _names(tmp_path) == ["x.json"]


@pytest.mark.parametrize("hard_links", [True, False])
def test_an_exclusive_write_leaves_an_existing_file_alone(
    tmp_path, monkeypatch, hard_links
):
    if not hard_links:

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


@pytest.mark.parametrize("kind", ["json", "toml"])
def test_a_read_refused_for_a_moment_is_tried_again(tmp_path, monkeypatch, kind):
    """Windows refuses to open a file at the moment it is replaced."""
    path = tmp_path / "x"
    path.write_text('{"a": 1}' if kind == "json" else "a = 1\n")
    real, refusals = type(path).read_text, [PermissionError(13, "in use")] * 2

    def read_text(self, *args, **kwargs):
        if refusals:
            raise refusals.pop()
        return real(self, *args, **kwargs)

    monkeypatch.setattr(type(path), "read_text", read_text)
    monkeypatch.setattr(store_module.time, "sleep", lambda seconds: None)
    assert Store(path, None, kind).read() == {"a": 1}


def _flaky_rename(monkeypatch, failures):
    """Make ``os.rename`` raise PermissionError ``failures`` times, then work; return the call log."""
    real, calls, pauses = os.rename, [], []

    def rename_(src, dst):
        calls.append(src)
        if len(calls) <= failures:
            raise PermissionError(5, "Access is denied")
        real(src, dst)

    monkeypatch.setattr(store_module, "os", _Only(os, rename=rename_))
    monkeypatch.setattr(store_module, "time", _Only(time, sleep=pauses.append))
    return calls, pauses


def test_a_rename_refused_for_a_moment_is_tried_again(tmp_path, monkeypatch):
    (tmp_path / "old").mkdir()
    calls, pauses = _flaky_rename(monkeypatch, 2)
    rename(tmp_path / "old", tmp_path / "new")
    assert _names(tmp_path) == ["new"]
    assert len(calls) == 3 and pauses == [0.05, 0.05]


def test_a_rename_refused_for_good_raises_the_refusal(tmp_path, monkeypatch):
    (tmp_path / "old").mkdir()
    calls, pauses = _flaky_rename(monkeypatch, 99)
    with pytest.raises(PermissionError):
        rename(tmp_path / "old", tmp_path / "new")
    assert len(calls) == 6 and pauses == [0.05] * 5
    assert _names(tmp_path) == ["old"]


# -- setting aside -----------------------------------------------------------------------


def test_set_aside_of_a_missing_file_is_none(tmp_path):
    assert Store(tmp_path / "x.json", 1).set_aside() is None
    assert list(tmp_path.iterdir()) == []


def test_set_aside_that_cannot_move_the_file_says_so(tmp_path, monkeypatch):
    path = tmp_path / "x.json"
    path.write_text("{", encoding="utf-8")

    def refuse(src, dst):
        raise PermissionError(13, "in use")

    monkeypatch.setattr(os, "replace", refuse)
    with pytest.raises(OSError):
        Store(path, 1).set_aside()
    assert path.read_text(encoding="utf-8") == "{"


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
