"""A worker started in a copy: it runs the copy's code and names the author's files (R9, R10)."""

import io
import sys
from pathlib import Path, PureWindowsPath
from urllib.parse import quote

import pytest
from nanoapp_core.copies import Copies, Copy, author_text, worker_env
from nanoapp_core.worker import WorkerDied, WorkerProcess, WorkerRefused, _AuthorLines
from nanoapp_sdk.wire import RemoteError

from core_support.copies import fresh, write  # noqa: F401

pytestmark = pytest.mark.usefixtures("fresh")


@pytest.fixture
def app(tmp_path):
    made = Copies(tmp_path / "data")
    yield made
    made.close()


SPEAKS = """
import sys
from nanoapp_sdk.wire import PROTOCOL, Channel
import here

def on_request(method, params):
    if method == "where":
        return {"file": here.__file__, "list": [here.__file__], here.__file__: 1}
    if method == "fail":
        raise ValueError(f"bad table {here.__file__!r}")
    return {}

ch = Channel(sys.stdin.buffer, sys.stdout.buffer, on_request=on_request)
ch.start()
ch.notify("hello", protocol=PROTOCOL, sdk="9", kind="driver", pid=1, entry="a:b")
ch.notify("log", text="at " + here.__file__)
import threading
while not ch.closed:
    threading.Event().wait(0.02)
"""


def test_what_the_worker_sends_names_the_author_file(app, tmp_path):
    home = write(
        tmp_path / 'my "plugìn"' if sys.platform != "win32" else tmp_path / "my plugìn",
        {"here.py": "", "w.py": SPEAKS},
    )
    copy = app.take(home)
    notices = []
    worker = WorkerProcess(
        "w",
        [sys.executable, "w.py"],
        copy.folder,
        on_notice=lambda method, params: notices.append(params),
    )
    worker.start()
    try:
        here = str(copy.home / "here.py")
        assert worker.request("where") == {"file": here, "list": [here], here: 1}
        assert notices == [{"text": "at " + here}]
        with pytest.raises(RemoteError) as failed:
            worker.request("fail")
        assert repr(here) in failed.value.message
    finally:
        worker.stop()


def test_traceback_names_the_author_file(app, tmp_path):
    home = write(tmp_path / "Université a b" / "plug", {"boom.py": "1 / 0\n"})
    copy = app.take(home)
    lines = []
    worker = WorkerProcess(
        "w", [sys.executable, "-c", "import boom"], copy.folder, on_stderr=lines.append
    )
    with pytest.raises(WorkerDied) as died:
        worker.start()
    for said in ("\n".join(lines), "\n".join(died.value.problem.facts["tail"])):
        assert str(copy.home / "boom.py") in said
        assert str(copy.folder) not in said


def test_manifest_differs_names_the_author_folder(app, tmp_path):
    copy = app.take(write(tmp_path / "plug", {"here.py": "", "w.py": SPEAKS}))
    worker = WorkerProcess("w", [sys.executable, "w.py"], copy.folder)
    worker.start()
    try:
        expected = object()  # nothing the worker answers is equal to it
        with pytest.raises(WorkerRefused) as refused:
            worker.check_declared(expected)
        assert refused.value.problem.facts["folder"] == str(copy.home)
    finally:
        worker.stop()


def test_src_layout_runs_from_the_copy(app, tmp_path):
    home = write(tmp_path / "plug", {"src/pkg/__init__.py": "V = 'old'\n"})
    copy = app.take(home)
    (home / "src/pkg/__init__.py").write_text("V = 'new'\n")
    worker = WorkerProcess(
        "w", [sys.executable, "-c", "import pkg; raise SystemExit(pkg.V)"], copy.folder
    )
    with pytest.raises(WorkerDied) as died:
        worker.start()
    assert died.value.problem.facts["tail"] == ["old"]


def test_src_goes_before_an_existing_pythonpath(tmp_path, monkeypatch):
    monkeypatch.delenv("PYTHONPATH", raising=False)
    copy = Copy(tmp_path, tmp_path / "home", "0" * 12)
    assert worker_env(copy) == {}
    (tmp_path / "src").mkdir()
    assert worker_env(copy) == {"PYTHONPATH": str(tmp_path / "src")}
    monkeypatch.setenv("PYTHONPATH", "x")
    assert worker_env(copy)["PYTHONPATH"].split(
        ";" if sys.platform == "win32" else ":"
    ) == [
        str(tmp_path / "src"),
        "x",
    ]


FOLDER = "C:\\Users\\Zoë B\\AppData\\Local\\NanoApp\\copies\\0a1b2c3d\\abcabcabcabc\\iv"
HOME = "D:\\lab é\\my plugins\\iv"


@pytest.mark.parametrize(
    "shape",
    [
        lambda p: p,
        lambda p: p.replace("\\", "\\\\"),  # repr, JSON
        lambda p: (
            p.replace("é", "\\u00e9").replace("ë", "\\u00eb").replace("\\U", "\\\\U")
        ),
        lambda p: p.replace("\\", "/"),
    ],
)
def test_windows_path_replaced_in_json(shape):
    import json

    copy = Copy(PureWindowsPath(FOLDER), PureWindowsPath(HOME), "abcabcabcabc")
    forms = [shape(FOLDER), json.dumps(FOLDER)[1:-1], FOLDER.lower()]
    wanted = [shape(HOME), json.dumps(HOME)[1:-1], HOME]
    if shape(FOLDER).count("\\u00"):
        forms, wanted = forms[1:], wanted[1:]
    for form, expected in zip(forms, wanted):
        assert author_text(f'File "{form}\\x.py", line 1', copy) == (
            f'File "{expected}\\x.py", line 1'
        )


@pytest.mark.parametrize(
    "shape",
    [
        lambda p: p,
        lambda p: p + "-out",
        lambda p: p + ".log",
        lambda p: p.rsplit("/", 1)[0] + "/other",  # the hash folder, as in sys.path
        lambda p: Path(p).as_uri(),
        lambda p: quote(p),
        lambda p: ascii(p),
    ],
)
def test_every_way_of_writing_the_copy_is_replaced(shape):
    folder, home = "/data dir é/copies/1a2b/abcabcabcabc/my plug", "/lab ü/my plug"
    copy = Copy(Path(folder), Path(home), "abcabcabcabc")
    wanted = shape(home)
    if wanted.startswith("/lab") and wanted.endswith("/other"):
        wanted = "/lab ü/other"
    assert author_text(shape(folder), copy) == wanted


@pytest.mark.parametrize("depth", [1000, 100_000])
def test_a_frame_too_deep_to_rewrite_is_passed_on(depth):
    copy = Copy(Path("/c/abc/iv"), Path("/h/iv"), "abcabcabcabc")
    frame = b'{"a":' * depth + b'"abcabcabcabc"' + b"}" * depth + b"\n"
    assert _AuthorLines(io.BytesIO(frame), copy).readline() == frame
