"""The record of a run on disk: run.json, the point journal and the log."""

from __future__ import annotations

import json
import math
import os
import re
import shutil
import subprocess
import sys
import threading
import time

import nanoapp_core.jsonio as jsonio_module
import nanoapp_core.record as record_module
import pytest
from nanoapp_core.record import (
    JOURNAL,
    LOG,
    RECORD_FORMAT,
    RUN_FILE,
    RecordError,
    RecordWriter,
    local_offset,
    now_iso,
    read_journal,
    read_log,
)
from nanoapp_core.jsonio import read_json, write_json

BASE = {"run": "r1", "name": "S12", "columns": [{"name": "vg", "unit": "V"}]}


class FakeClock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def fsyncs(monkeypatch):
    """Count the calls to os.fsync."""
    calls = []
    real = os.fsync

    def counting(fd):
        calls.append(fd)
        real(fd)

    monkeypatch.setattr(record_module.os, "fsync", counting)
    return calls


def test_now_iso_is_utc_with_milliseconds():
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}\+00:00", now_iso())


def test_local_offset_looks_like_an_offset():
    assert re.fullmatch(r"[+-]\d\d:\d\d", local_offset())


def test_write_json_round_trip_and_format(tmp_path):
    path = tmp_path / "x.json"
    write_json(path, {"name": "Zoë", "n": [1, 2]})
    text = path.read_text(encoding="utf-8")
    assert "Zoë" in text
    assert text.startswith('{\n  "name"')
    assert read_json(path) == {"name": "Zoë", "n": [1, 2]}


def test_write_json_leaves_no_temp_file(tmp_path):
    path = tmp_path / "x.json"
    write_json(path, {"a": 1})
    write_json(path, {"a": 2})
    assert [p.name for p in tmp_path.iterdir()] == ["x.json"]
    assert read_json(path) == {"a": 2}


def test_write_json_failure_leaves_the_old_file(tmp_path):
    path = tmp_path / "x.json"
    write_json(path, {"a": 1})
    with pytest.raises(TypeError):
        write_json(path, {"a": object()})
    assert read_json(path) == {"a": 1}
    assert [p.name for p in tmp_path.iterdir()] == ["x.json"]


class _Only:
    """A stand-in for a module (``os``, ``time``) in ``record`` alone: ``changes`` apply on the calling thread only.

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

    monkeypatch.setattr(jsonio_module, "os", _Only(os, replace=replace))
    monkeypatch.setattr(jsonio_module, "time", _Only(time, sleep=pauses.append))
    return calls, pauses


def test_write_json_tries_again_when_the_file_is_in_use(tmp_path, monkeypatch):
    path = tmp_path / "x.json"
    calls, pauses = _flaky_replace(monkeypatch, 2)
    write_json(path, {"a": 1})
    assert read_json(path) == {"a": 1}
    assert len(calls) == 3
    assert pauses == [0.05, 0.05]
    assert [p.name for p in tmp_path.iterdir()] == ["x.json"]


def test_write_json_gives_up_after_five_retries(tmp_path, monkeypatch):
    path = tmp_path / "x.json"
    write_json(path, {"a": 0})
    calls, pauses = _flaky_replace(monkeypatch, 99)
    with pytest.raises(PermissionError):
        write_json(path, {"a": 1})
    assert len(calls) == 6
    assert pauses == [0.05] * 5
    assert read_json(path) == {"a": 0}
    assert [p.name for p in tmp_path.iterdir()] == ["x.json"]


def test_writer_writes_run_json_at_once(tmp_path):
    w = RecordWriter(tmp_path, BASE)
    data = read_json(tmp_path / RUN_FILE)
    assert data == {**BASE, "format": RECORD_FORMAT, "state": "running", "points": 0}
    assert w.record == data
    w.close()


def test_writer_keeps_a_given_state(tmp_path):
    w = RecordWriter(tmp_path, {**BASE, "state": "starting"})
    assert read_json(tmp_path / RUN_FILE)["state"] == "starting"
    w.close()


def test_record_is_a_copy(tmp_path):
    w = RecordWriter(tmp_path, BASE)
    w.record["name"] = "other"
    assert w.record["name"] == "S12"
    w.close()


def test_update_merges_and_rewrites(tmp_path):
    w = RecordWriter(tmp_path, BASE)
    w.update(notes="hello", sample="G1")
    data = read_json(tmp_path / RUN_FILE)
    assert data["notes"] == "hello" and data["sample"] == "G1" and data["name"] == "S12"
    w.close()


def test_close_merges_ending_and_counts_points(tmp_path):
    w = RecordWriter(tmp_path, BASE)
    w.points([{"vg": 1.0}, {"vg": 2.0}])
    w.points([{"vg": 3.0}])
    assert w.points_written == 3
    rec = w.close(state="done", safe=True)
    assert rec["state"] == "done" and rec["safe"] is True and rec["points"] == 3
    assert re.fullmatch(r".*\+00:00", rec["ended"])
    assert read_json(tmp_path / RUN_FILE) == rec
    assert w.failed is None


def test_close_keeps_a_given_ended(tmp_path):
    w = RecordWriter(tmp_path, BASE)
    rec = w.close(state="aborted", ended="2026-01-01T00:00:00.000+00:00")
    assert rec["ended"] == "2026-01-01T00:00:00.000+00:00"


def test_close_is_idempotent(tmp_path):
    w = RecordWriter(tmp_path, BASE)
    first = w.close(state="done")
    second = w.close(state="failed")
    assert second == first
    assert read_json(tmp_path / RUN_FILE)["state"] == "done"


def test_points_round_trip(tmp_path):
    w = RecordWriter(tmp_path, BASE)
    sent = [
        {"vg": -20.0, "n": 3, "label": "höhe", "ok": True, "bad": False, "x": 1.2e-07},
        {"vg": math.nan, "n": 0, "label": "", "ok": False, "bad": True, "x": math.inf},
        {"vg": -math.inf, "n": -1, "label": "a\nb", "ok": True, "bad": False, "x": 0.0},
    ]
    w.points(sent[:1])
    w.points(sent[1:])
    w.close()
    points, torn = read_journal(tmp_path / JOURNAL)
    assert torn is False and len(points) == 3
    assert points[0] == sent[0]
    assert math.isnan(points[1]["vg"]) and points[1]["x"] == math.inf
    assert points[1]["ok"] is False and points[1]["bad"] is True
    assert points[2]["vg"] == -math.inf and points[2]["label"] == "a\nb"
    assert type(points[0]["n"]) is int and type(points[0]["ok"]) is bool
    assert (tmp_path / JOURNAL).read_text(encoding="utf-8").count("\n") == 3


def test_points_are_visible_before_close(tmp_path):
    w = RecordWriter(tmp_path, BASE)
    w.points([{"vg": 1.0}])
    assert read_journal(tmp_path / JOURNAL) == ([{"vg": 1.0}], False)
    w.close()


def test_log_lines(tmp_path):
    w = RecordWriter(tmp_path, BASE)
    w.log("info", "experiment", "hello", where="transfer_curve.py:24")
    w.log("error", "core", "boom", time="2026-11-28T13:02:13.530+00:00")
    w.close()
    lines = read_log(tmp_path / LOG)
    assert lines[0].keys() == {"time", "level", "source", "message", "where"}
    assert lines[0]["where"] == "transfer_curve.py:24" and lines[0]["level"] == "info"
    assert re.fullmatch(r".*\+00:00", lines[0]["time"])
    assert lines[1] == {
        "time": "2026-11-28T13:02:13.530+00:00",
        "level": "error",
        "source": "core",
        "message": "boom",
    }


def test_log_rejects_a_bad_level(tmp_path):
    w = RecordWriter(tmp_path, BASE)
    with pytest.raises(ValueError):
        w.log("fatal", "core", "x")
    assert w.failed is None
    assert read_log(tmp_path / LOG) == []
    w.close()


def test_fsync_follows_the_clock(tmp_path, fsyncs):
    clock = FakeClock()
    w = RecordWriter(tmp_path, BASE, flush_every=0.5, clock=clock)
    fsyncs.clear()
    w.points([{"vg": 1.0}])
    w.points([{"vg": 2.0}])
    assert fsyncs == []
    clock.now += 0.5
    w.points([{"vg": 3.0}])
    assert len(fsyncs) == 1
    w.points([{"vg": 4.0}])
    assert len(fsyncs) == 1
    clock.now += 0.6
    w.points([{"vg": 5.0}])
    assert len(fsyncs) == 2
    # the journal was flushed every time, fsync or not
    assert len(read_journal(tmp_path / JOURNAL)[0]) == 5
    w.close()


def test_log_fsync_follows_the_clock(tmp_path, fsyncs):
    clock = FakeClock()
    w = RecordWriter(tmp_path, BASE, flush_every=0.5, clock=clock)
    fsyncs.clear()
    w.log("info", "core", "a")
    assert fsyncs == []
    clock.now += 1.0
    w.log("info", "core", "b")
    assert len(fsyncs) == 1
    assert len(read_log(tmp_path / LOG)) == 2
    w.close()


def test_close_syncs_both_files(tmp_path, fsyncs):
    w = RecordWriter(tmp_path, BASE, clock=FakeClock())
    w.points([{"vg": 1.0}])
    fsyncs.clear()
    w.close()
    assert len(fsyncs) >= 2


# Windows refuses to remove a folder whose files are open, so this failure cannot happen there.
open_folder_removable = pytest.mark.skipif(
    sys.platform == "win32", reason="Windows cannot remove a folder with open files"
)


@open_folder_removable
def test_failure_is_raised_once_then_silent(tmp_path):
    folder = tmp_path / "run"
    folder.mkdir()
    w = RecordWriter(folder, BASE)
    shutil.rmtree(folder)
    with pytest.raises(RecordError) as info:
        w.points([{"vg": 1.0}])
    assert info.value.path == folder / JOURNAL
    assert isinstance(info.value.cause, OSError)
    assert str(folder / JOURNAL) in str(info.value)
    assert w.failed is info.value
    w.points([{"vg": 2.0}])
    w.log("info", "core", "x")
    w.update(notes="x")
    assert w.failed is info.value
    rec = w.close(state="failed")
    assert rec["state"] == "failed"
    assert w.failed is info.value
    assert w.close() == rec


@open_folder_removable
def test_failure_in_update_names_run_json(tmp_path):
    folder = tmp_path / "run"
    folder.mkdir()
    w = RecordWriter(folder, BASE)
    shutil.rmtree(folder)
    with pytest.raises(RecordError) as info:
        w.update(notes="x")
    assert info.value.path == folder / RUN_FILE
    w.close()


@open_folder_removable
def test_close_with_the_folder_back_still_writes(tmp_path):
    folder = tmp_path / "run"
    folder.mkdir()
    w = RecordWriter(folder, BASE)
    shutil.rmtree(folder)
    with pytest.raises(RecordError) as info:
        w.points([{"vg": 1.0}])
    folder.mkdir()
    rec = w.close(state="failed", error="disk")
    assert w.failed is info.value
    assert read_json(folder / RUN_FILE) == rec


def test_constructor_raises_record_error(tmp_path):
    with pytest.raises(RecordError) as info:
        RecordWriter(tmp_path / "missing", BASE)
    assert info.value.path == tmp_path / "missing" / RUN_FILE


def test_record_error_message(tmp_path):
    err = RecordError(tmp_path / "f", OSError(28, "No space left on device"))
    assert str(err) == f"Could not write {tmp_path / 'f'}: No space left on device"
    assert err.path == tmp_path / "f"


KILLED_WRITER = """
import sys
from pathlib import Path
from nanoapp_core.record import RecordWriter

w = RecordWriter(Path(sys.argv[1]), {"run": "r"}, flush_every=1000)
i = 0
while True:
    w.points([{"i": i, "text": "x" * 200, "v": i / 7}])
    i += 1
"""


def test_killed_writer_leaves_a_readable_journal(tmp_path):
    proc = subprocess.Popen([sys.executable, "-c", KILLED_WRITER, str(tmp_path)])
    journal = tmp_path / JOURNAL
    try:
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            if journal.exists() and journal.stat().st_size > 20_000:
                break
            time.sleep(0.01)
        else:
            pytest.fail("the writer did not start")
    finally:
        proc.kill()
        proc.wait()
    points, torn = read_journal(journal)
    assert len(points) > 10
    assert [p["i"] for p in points] == list(range(len(points)))
    raw = journal.read_bytes()
    assert torn == (not raw.endswith(b"\n"))


def test_read_journal_missing_file(tmp_path):
    assert read_journal(tmp_path / "nope.jsonl") == ([], False)


def test_read_journal_drops_a_torn_last_line(tmp_path):
    path = tmp_path / JOURNAL
    path.write_text('{"a":1}\n{"a":2}\n{"a":3,"b"', encoding="utf-8")
    assert read_journal(path) == ([{"a": 1}, {"a": 2}], True)


def test_read_journal_drops_a_garbled_last_line_with_newline(tmp_path):
    path = tmp_path / JOURNAL
    path.write_text('{"a":1}\nnot json\n', encoding="utf-8")
    assert read_journal(path) == ([{"a": 1}], True)


def test_read_journal_drops_a_cut_multibyte_character(tmp_path):
    path = tmp_path / JOURNAL
    path.write_bytes('{"a":1}\n{"t":"é"}'.encode()[:-3])
    assert read_journal(path) == ([{"a": 1}], True)


def test_read_journal_whole_file_is_not_torn(tmp_path):
    path = tmp_path / JOURNAL
    path.write_text('{"a":1}\n{"a":2}\n', encoding="utf-8")
    assert read_journal(path) == ([{"a": 1}, {"a": 2}], False)


def test_read_journal_bad_middle_line_names_the_line(tmp_path):
    path = tmp_path / JOURNAL
    path.write_text('{"a":1}\n{"a":2}\nbroken\n{"a":4}\n', encoding="utf-8")
    with pytest.raises(ValueError, match="line 3"):
        read_journal(path)


def test_read_log_tolerates_a_torn_last_line(tmp_path):
    path = tmp_path / LOG
    path.write_text('{"message":"a"}\n{"message":', encoding="utf-8")
    assert read_log(path) == [{"message": "a"}]
    assert read_log(tmp_path / "nope.jsonl") == []


def test_read_log_bad_middle_line_raises(tmp_path):
    path = tmp_path / LOG
    path.write_text('{"message":"a"}\nxx\n{"message":"b"}\n', encoding="utf-8")
    with pytest.raises(ValueError, match="line 2"):
        read_log(path)


def test_threads_write_whole_lines(tmp_path):
    w = RecordWriter(tmp_path, BASE)
    per_thread = 200

    def work(n: int) -> None:
        for i in range(per_thread):
            w.points([{"t": n, "i": i, "pad": "y" * 300}])
            w.log("info", "core", f"{n}-{i}")

    threads = [threading.Thread(target=work, args=(n,)) for n in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    rec = w.close(state="done")
    points, torn = read_journal(tmp_path / JOURNAL)
    assert torn is False and len(points) == 8 * per_thread == rec["points"]
    for n in range(8):
        assert [p["i"] for p in points if p["t"] == n] == list(range(per_thread))
    assert len(read_log(tmp_path / LOG)) == 8 * per_thread
    assert (
        json.loads((tmp_path / RUN_FILE).read_text(encoding="utf-8"))["points"]
        == 8 * per_thread
    )
