"""The pulse file's form hook through a real SDK worker process, on a real CSV (B2's lead requirement)."""

import base64
import subprocess
import sys
import threading
from pathlib import Path

import pytest
from nanoapp_sdk.wire import Channel

PLUGIN = Path(__file__).resolve().parents[1]
WAIT = 10

CSV = b"V_g;ids\n0,5;1\n-5;2\n10;3\n"


class Core:
    """The app core as far as this needs it: one worker and a channel to it."""

    def __init__(self):
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "nanoapp_sdk", "worker", "pulses.form:pulses"],
            cwd=PLUGIN,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
        self.hello = threading.Event()
        try:
            self.channel = Channel(
                self.proc.stdout,
                self.proc.stdin,
                on_request=self._request,
                on_notice=lambda method, _: (
                    self.hello.set() if method == "hello" else None
                ),
            )
            self.channel.start()
        except BaseException:
            self.stop()
            raise

    @staticmethod
    def _request(method, params):
        raise LookupError(method)

    def ask(self, **params):
        return self.channel.request("file_fields", timeout=WAIT, **params)

    def stop(self):
        self.proc.kill()
        self.proc.wait()


@pytest.fixture
def core():
    one = Core()
    try:
        assert one.hello.wait(WAIT)
        yield one
    finally:
        one.stop()


def request(data=CSV, name="pulses.csv", **params):
    file = {"name": name, "data": base64.b64encode(data).decode()}
    roles = {
        r: {"channel": c, "kind": "SourceMeter", "settings": {}}
        for r, c in (("gate", "k:a"), ("drain", "k:b"))
    }
    return {"params": {"file": file, **params}, "roles": roles, "file": "file"}


def test_the_hook_reads_a_real_csv_in_the_worker(core):
    got = core.ask(new=True, **request())
    assert got["fields"]["column"] == {
        "choices": ["V_g", "ids"],
        "value": "V_g",
        "shown": True,
    }
    assert got["fields"]["delimiter"]["value"] == "semicolon"
    assert got["fields"]["decimal"]["value"] == ","
    again = core.ask(
        new=False, **request(column="ids", delimiter="semicolon", decimal=",")
    )
    assert again["fields"]["column"]["value"] is None


def test_a_refused_file_is_a_problem_on_the_file_field(core):
    got = core.ask(new=True, **request(b"abc\n", "pulses.csv"))
    assert got["fields"] == {}
    assert "no column of numbers" in got["problems"][0]["message"]
    assert got["problems"][0]["field"] == "file"


def test_the_hook_reads_a_real_parquet_file_in_the_worker(core):
    import io

    pa = pytest.importorskip("pyarrow")
    import pyarrow.parquet as parquet

    out = io.BytesIO()
    parquet.write_table(pa.table({"vg": [0.5, -5.0, 10.0]}), out)
    got = core.ask(new=True, **request(out.getvalue(), "pulses.parquet"))
    assert got["fields"]["column"]["choices"] == ["vg"]
    assert got["fields"]["delimiter"]["shown"] is False
