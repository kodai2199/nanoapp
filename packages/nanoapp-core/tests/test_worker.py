"""WorkerProcess against small fake workers that speak the protocol on stdin and stdout."""

import os
import queue
import shutil
import signal
import subprocess
import sys
import textwrap
import threading
import time
import uuid
from pathlib import Path

import pytest

from nanoapp_core.problems import sentence
from nanoapp_sdk.problem import Problem
from nanoapp_core.worker import (
    said,
    Hello,
    WorkerDied,
    WorkerProcess,
    WorkerRefused,
    WorkerTimeout,
    worker_command,
)
from nanoapp_sdk import wire as _protocol
from nanoapp_sdk.spec import spec_from_data
from nanoapp_sdk.wire import RemoteError

WAIT = 5.0

PRELUDE = """
import os, sys, threading, time
from nanoapp_sdk.wire import PROTOCOL, Channel

stop = threading.Event()
ch = None


def run(on_request=None, on_notice=None, protocol=PROTOCOL, hello=True):
    global ch
    ch = Channel(sys.stdin.buffer, sys.stdout.buffer, on_request=on_request, on_notice=on_notice)
    ch.start()
    if hello:
        ch.notify("hello", protocol=protocol, sdk="9.9.9", kind="driver",
                  pid=os.getpid(), entry="fake:Entry")


def park():
    while not ch.closed and not stop.is_set():
        time.sleep(0.02)
    time.sleep(0.1)  # let the last reply leave
"""

GOOD = """
def on_request(method, params):
    if method == "echo":
        return params
    if method == "ask":
        return {"asked": ch.request("question", timeout=5, n=params["n"])}
    if method == "emit":
        ch.notify("note", n=params["n"])
        return None
    if method == "boom":
        raise ValueError("bad thing")
    if method == "shutdown":
        stop.set()
        return None
    raise LookupError(method)


def on_notice(method, params):
    if method == "ping":
        ch.notify("pong", n=params["n"])


run(on_request, on_notice)
park()
"""


def dedented(text: str) -> str:
    return textwrap.dedent(text)


@pytest.fixture
def make(tmp_path):
    """Build WorkerProcess objects around fake scripts; kill them all and look for leftovers."""
    made: list[WorkerProcess] = []
    markers: list[str] = []

    def factory(body: str, prelude: bool = True, **kwargs) -> WorkerProcess:
        marker = f"fakeworker_{uuid.uuid4().hex}"
        markers.append(marker)
        script = tmp_path / f"{marker}.py"
        script.write_text((PRELUDE if prelude else "") + textwrap.dedent(body))
        worker = WorkerProcess(
            "fake", [sys.executable, str(script)], tmp_path, **kwargs
        )
        made.append(worker)
        return worker

    yield factory
    for worker in made:
        worker.kill()
    if shutil.which("pgrep") and sys.platform != "win32":
        for marker in markers:
            found = subprocess.run(
                ["pgrep", "-f", marker], capture_output=True, text=True
            )
            assert found.stdout.strip() == "", f"a worker is still running: {marker}"


def test_worker_command():
    assert worker_command(Path("/env/bin/python"), "drv:Meter") == [
        str(Path("/env/bin/python")),
        "-m",
        "nanoapp_sdk",
        "worker",
        "drv:Meter",
    ]


def test_a_good_worker(make, tmp_path):
    notices: queue.Queue = queue.Queue()
    questions: queue.Queue = queue.Queue()

    def on_request(method, params):
        questions.put((method, params))
        return params["n"] * 2

    worker = make(
        GOOD, on_notice=lambda m, p: notices.put((m, p)), on_request=on_request
    )
    assert not worker.alive and worker.pid is None and worker.hello is None
    hello = worker.start(hello_timeout=WAIT)
    assert hello == Hello(
        protocol=_protocol.PROTOCOL,
        sdk="9.9.9",
        kind="driver",
        pid=hello.pid,
        entry="fake:Entry",
    )
    # On Windows a venv's python.exe is a launcher that starts the real
    # interpreter as its child, so the worker's own pid differs there.
    if sys.platform != "win32":
        assert hello.pid == worker.pid
    assert worker.hello == hello and worker.alive and worker.exit_code is None
    assert notices.empty()  # the hello was consumed
    assert worker.request("echo", timeout=WAIT, x=[1, 2]) == {"x": [1, 2]}
    worker.request("emit", timeout=WAIT, n=7)
    assert notices.get(timeout=WAIT) == ("note", {"n": 7})
    worker.notify("ping", n=3)
    assert notices.get(timeout=WAIT) == ("pong", {"n": 3})
    assert worker.request("ask", timeout=WAIT, n=21) == {"asked": 42}
    assert questions.get(timeout=WAIT) == ("question", {"n": 21})


def test_a_parameter_called_method_reaches_the_worker(make):
    worker = make(GOOD)
    worker.start(hello_timeout=WAIT)
    assert worker.request("echo", timeout=WAIT, method="set_voltage") == {
        "method": "set_voltage"
    }


def test_a_remote_error_passes_through(make):
    worker = make(GOOD)
    worker.start(hello_timeout=WAIT)
    with pytest.raises(RemoteError) as info:
        worker.request("boom", timeout=WAIT)
    assert info.value.type == "ValueError" and info.value.message == "bad thing"
    with pytest.raises(RemoteError) as info:
        worker.request("nothing", timeout=WAIT)
    assert info.value.type == "UnknownMethod"
    assert worker.alive


def test_the_environment_and_the_working_directory(make, tmp_path, monkeypatch):
    monkeypatch.setenv("VIRTUAL_ENV", "/somewhere/else")
    monkeypatch.delenv("PYTHONUTF8", raising=False)
    worker = make(
        """
        def on_request(method, params):
            return {
                "utf8": os.environ.get("PYTHONUTF8"),
                "unbuffered": os.environ.get("PYTHONUNBUFFERED"),
                "venv": os.environ.get("VIRTUAL_ENV"),
                "cwd": os.getcwd(),
            }

        run(on_request)
        park()
        """
    )
    worker.start(hello_timeout=WAIT)
    seen = worker.request("env", timeout=WAIT)
    assert seen["utf8"] == "1" and seen["unbuffered"] == "1" and seen["venv"] is None
    assert Path(seen["cwd"]).resolve() == tmp_path.resolve()


def test_a_garbage_line_on_stdout_stops_nothing(make):
    worker = make(
        dedented(
            """
            sys.stdout.buffer.write(b"this is not json\\n")
            sys.stdout.buffer.flush()
            """
        )
        + GOOD
    )
    worker.start(hello_timeout=WAIT)
    assert worker.request("echo", timeout=WAIT, a=1) == {"a": 1}


# starting badly


def test_an_old_protocol_is_refused_and_the_process_killed(make):
    worker = make(
        """
        run(protocol=1)
        park()
        """
    )
    with pytest.raises(WorkerRefused) as info:
        worker.start(hello_timeout=WAIT)
    problem = info.value.problem
    assert problem.code == "protocol"
    assert problem.facts["name"] == "fake" and problem.facts["sdk"] == "9.9.9"
    assert problem.facts["found"] == 1
    assert problem.facts["expected"] == _protocol.PROTOCOL
    assert not worker.alive and worker.exit_code is not None
    assert worker.hello is None


def test_exit_before_hello_is_worker_died_with_the_stderr(make):
    worker = make(
        """
        sys.stderr.write("it went wrong\\nsecond line\\n")
        sys.stderr.flush()
        sys.exit(3)
        """
    )
    with pytest.raises(WorkerDied) as info:
        worker.start(hello_timeout=WAIT)
    problem = info.value.problem
    assert problem.code == "exited-early"
    assert problem.facts["name"] == "fake" and problem.facts["exit_code"] == 3
    assert "it went wrong" in problem.facts["tail"]
    assert "second line" in problem.facts["tail"]
    assert worker.exit_code == 3 and not worker.alive


def test_a_missing_program_is_worker_died(tmp_path):
    worker = WorkerProcess("ghost", [str(tmp_path / "no-such-program")], tmp_path)
    with pytest.raises(WorkerDied, match="ghost"):
        worker.start(hello_timeout=WAIT)


def test_a_silent_worker_times_out_and_is_killed(make):
    worker = make("time.sleep(60)\n")
    started = time.monotonic()
    with pytest.raises(WorkerTimeout) as info:
        worker.start(hello_timeout=0.3)
    assert info.value.problem.code == "no-hello"
    assert info.value.problem.facts["name"] == "fake"
    assert time.monotonic() - started < 4
    assert not worker.alive and worker.exit_code is not None


# describe


def describing(answer: str) -> str:
    return f"""
def on_request(method, params):
    if method == "describe":
        return {answer}
    raise LookupError(method)


run(on_request)
park()
"""


def _experiment_data(*roles):
    return {
        "entry": "m:x",
        "kind": "experiment",
        "format": 2,
        "name": "x",
        "roles": [{"name": r, "kind": "SourceMeter", "methods": []} for r in roles],
    }


def test_check_declared_accepts_an_answer_that_reads_as_the_same_spec(make):
    worker = make(describing(repr(_experiment_data("a"))))
    worker.start(hello_timeout=WAIT)
    worker.check_declared(spec_from_data(_experiment_data("a")), timeout=WAIT)
    assert worker.alive


def test_check_declared_refuses_a_difference_and_kills(make, tmp_path):
    worker = make(describing(repr(_experiment_data("a", "b"))))
    worker.start(hello_timeout=WAIT)
    with pytest.raises(WorkerRefused) as info:
        worker.check_declared(spec_from_data(_experiment_data("a")), timeout=WAIT)
    text = str(info.value)
    assert (
        "fake" in text
        and "roles" in text
        and "name" not in text.split("sync")[0].split("differs")[1]
    )
    assert "python -m nanoapp_sdk sync" in text and str(tmp_path) in text
    assert not worker.alive


# requests that do not come back


def test_an_unanswered_request_times_out_but_the_process_lives(make):
    worker = make(
        """
        def on_request(method, params):
            threading.Event().wait(60)

        run(on_request)
        park()
        """
    )
    worker.start(hello_timeout=WAIT)
    with pytest.raises(WorkerTimeout) as info:
        worker.request("hang", timeout=0.2)
    assert info.value.problem.facts["name"] == "fake"
    assert "hang" in str(info.value) and "0.2" in str(info.value)
    assert worker.alive


SLOW = """
def on_request(method, params):
    if method == "chatty":
        for _ in range(15):
            time.sleep(0.04)
            ch.notify("progress")
        return "done"
    threading.Event().wait(60)


run(on_request)
park()
"""


def test_quiet_lets_a_chatty_call_run_longer_than_the_silence(make):
    worker = make(SLOW)
    worker.start(hello_timeout=WAIT)
    started = time.monotonic()
    assert worker.request("chatty", timeout=WAIT, quiet=0.3) == "done"
    assert time.monotonic() - started >= 0.5


def test_quiet_times_out_a_silent_worker(make):
    worker = make(SLOW)
    worker.start(hello_timeout=WAIT)
    started = time.monotonic()
    with pytest.raises(WorkerTimeout):
        worker.request("silent", timeout=WAIT, quiet=0.2)
    assert time.monotonic() - started < 3
    assert worker.alive


def test_a_worker_killed_from_outside_during_a_request(make):
    entered = threading.Event()
    exits: queue.Queue = queue.Queue()
    worker = make(
        """
        def on_request(method, params):
            ch.notify("entered")
            threading.Event().wait(60)

        run(on_request)
        park()
        """,
        on_notice=lambda m, p: entered.set() if m == "entered" else None,
        on_exit=exits.put,
    )
    worker.start(hello_timeout=WAIT)
    errors: queue.Queue = queue.Queue()

    def call():
        try:
            worker.request("hang", timeout=WAIT)
        except Exception as exc:
            errors.put(exc)

    caller = threading.Thread(target=call)
    caller.start()
    assert entered.wait(WAIT)
    os.kill(worker.pid, getattr(signal, "SIGKILL", signal.SIGTERM))
    error = errors.get(timeout=WAIT)
    caller.join(WAIT)
    assert isinstance(error, WorkerDied) and "fake" in str(error)
    code = exits.get(timeout=WAIT)
    assert code == worker.exit_code and code != 0 and not worker.alive
    worker.kill()
    worker.stop(grace=0.1)
    with pytest.raises(WorkerDied):
        worker.request("again", timeout=WAIT)
    with pytest.raises(WorkerDied):
        worker.notify("again")
    assert exits.empty()  # on_exit ran exactly once


def test_a_request_before_start_raises_worker_died(make):
    worker = make(GOOD)
    with pytest.raises(WorkerDied):
        worker.request("echo", timeout=WAIT)


# stderr


def test_stderr_lines_reach_the_callback_and_the_tail_even_when_not_utf8(make):
    lines: queue.Queue = queue.Queue()
    worker = make(
        dedented(
            """
            sys.stderr.buffer.write(b"plain\\n" + b"caf\\xe9 \\xff\\xfe bad\\r\\n")
            sys.stderr.buffer.flush()
            """
        )
        + GOOD,
        on_stderr=lines.put,
    )
    worker.start(hello_timeout=WAIT)
    assert lines.get(timeout=WAIT) == "plain"
    assert lines.get(timeout=WAIT) == "caf� �� bad"
    assert worker.stderr_tail()[-2:] == ["plain", "caf� �� bad"]
    assert worker.request("echo", timeout=WAIT) == {}


def test_the_tail_keeps_only_the_last_twenty_lines(make):
    worker = make(
        """
        for i in range(50):
            print(i, file=sys.stderr)
        sys.stderr.flush()
        sys.exit(1)
        """
    )
    with pytest.raises(WorkerDied) as info:
        worker.start(hello_timeout=WAIT)
    assert worker.stderr_tail() == [str(i) for i in range(30, 50)]
    assert "49" in str(info.value) and "29" not in str(info.value).split()


def test_a_failing_callback_does_not_stop_the_watchers(make):
    exits: queue.Queue = queue.Queue()

    def bad_exit(code):
        exits.put(code)
        raise RuntimeError("callback bug")

    def bad_line(line):
        raise RuntimeError("callback bug")

    worker = make(
        dedented(
            """
            print("one", file=sys.stderr, flush=True)
            print("two", file=sys.stderr, flush=True)
            """
        )
        + GOOD,
        on_exit=bad_exit,
        on_stderr=bad_line,
    )
    worker.start(hello_timeout=WAIT)
    assert worker.stop(grace=WAIT) == 0
    assert exits.get(timeout=WAIT) == 0
    assert worker.stderr_tail() == ["one", "two"]


# ending


def test_stop_a_worker_that_honours_shutdown(make):
    exits: queue.Queue = queue.Queue()
    worker = make(GOOD, on_exit=exits.put)
    worker.start(hello_timeout=WAIT)
    assert worker.stop(grace=WAIT) == 0
    assert exits.get(timeout=WAIT) == 0
    assert worker.exit_code == 0 and not worker.alive
    assert worker.stop() == 0  # stopping again changes nothing
    assert exits.empty()


def test_stop_kills_a_worker_that_ignores_shutdown_and_stdin(make):
    exits: queue.Queue = queue.Queue()
    worker = make(
        """
        run(lambda method, params: None)
        time.sleep(60)
        """,
        on_exit=exits.put,
    )
    worker.start(hello_timeout=WAIT)
    started = time.monotonic()
    code = worker.stop(grace=0.3)
    assert time.monotonic() - started < 4
    assert code is not None and code != 0
    assert not worker.alive
    assert exits.get(timeout=WAIT) == code


def test_kill_twice_and_kill_before_start(make):
    exits: queue.Queue = queue.Queue()
    worker = make(GOOD, on_exit=exits.put)
    worker.kill()  # never started
    assert worker.stop() is None
    worker.start(hello_timeout=WAIT)
    worker.kill()
    assert not worker.alive and worker.exit_code is not None
    worker.kill()
    assert exits.get(timeout=WAIT) == worker.exit_code
    assert exits.empty()


def test_a_worker_that_exits_by_itself_calls_on_exit(make):
    exits: queue.Queue = queue.Queue()
    worker = make(
        """
        def on_request(method, params):
            if method == "leave":
                threading.Timer(0.05, lambda: os._exit(5)).start()
            return None

        run(on_request)
        park()
        """,
        on_exit=exits.put,
    )
    worker.start(hello_timeout=WAIT)
    worker.request("leave", timeout=WAIT)
    assert exits.get(timeout=WAIT) == 5
    assert not worker.alive and worker.exit_code == 5


# the codes: the English sentence stays, the app words `code` and `facts` itself


def test_an_old_protocol_carries_its_code_and_facts(make):
    worker = make("run(protocol=1)\npark()\n")
    with pytest.raises(WorkerRefused) as info:
        worker.start(hello_timeout=WAIT)
    told = said(info.value)
    assert told.code == "protocol"
    assert dict(told.facts) == {
        "name": "fake",
        "found": 1,
        "sdk": "9.9.9",
        "expected": _protocol.PROTOCOL,
    }
    assert sentence(told) == str(info.value)


def test_an_exit_before_hello_carries_the_code_and_the_stderr(make):
    worker = make(
        'sys.stderr.write("it went wrong\\n")\nsys.stderr.flush()\nsys.exit(3)\n'
    )
    with pytest.raises(WorkerDied) as info:
        worker.start(hello_timeout=WAIT)
    told = said(info.value)
    assert told.code == "exited-early"
    assert told.facts["exit_code"] == 3 and told.facts["tail"] == ["it went wrong"]


def test_a_silent_worker_carries_the_wait(make):
    worker = make("time.sleep(60)\n")
    with pytest.raises(WorkerTimeout) as info:
        worker.start(hello_timeout=0.3)
    told = said(info.value)
    assert (told.code, told.facts["seconds"]) == ("no-hello", 0.3)


def test_a_missing_program_carries_what_the_system_said(tmp_path):
    worker = WorkerProcess("ghost", [str(tmp_path / "no-such-program")], tmp_path)
    with pytest.raises(WorkerDied) as info:
        worker.start(hello_timeout=WAIT)
    told = said(info.value)
    assert told.code == "cannot-start" and told.facts["name"] == "ghost"
    assert told.facts["detail"]


def test_a_difference_in_the_manifest_carries_the_fields_and_the_folder(make, tmp_path):
    worker = make(describing(repr(_experiment_data("a", "b"))))
    worker.start(hello_timeout=WAIT)
    with pytest.raises(WorkerRefused) as info:
        worker.check_declared(spec_from_data(_experiment_data("a")), timeout=WAIT)
    told = said(info.value)
    assert told.code == "manifest-differs"
    assert told.facts["fields"] == ["roles"]
    assert told.facts["folder"] == str(tmp_path) and told.facts["name"] == "fake"


def test_a_worker_that_is_gone_carries_its_exit_code(make):
    worker = make(GOOD)
    worker.start(hello_timeout=WAIT)
    worker.kill()
    with pytest.raises(WorkerDied) as info:
        worker.request("echo", timeout=WAIT)
    assert said(info.value).code == "not-running"
    with pytest.raises(WorkerDied) as info:
        worker.notify("ping")
    assert said(info.value).code == "not-running"


def test_a_call_that_gets_no_answer_carries_the_method_and_the_wait(make):
    worker = make(
        """
def on_request(method, params):
    time.sleep(30)


run(on_request)
park()
"""
    )
    worker.start(hello_timeout=WAIT)
    with pytest.raises(WorkerTimeout) as info:
        worker.request("slow", timeout=0.3)
    told = said(info.value)
    assert told.code == "call-timeout"
    assert (told.facts["method"], told.facts["seconds"]) == ("slow", 0.3)
    with pytest.raises(WorkerTimeout) as info:
        worker.request("slow", timeout=None, quiet=0.3)
    told = said(info.value)
    assert told.code == "call-quiet" and told.facts["seconds"] == 0.3


def test_an_error_that_is_not_a_worker_error_is_said_as_unexpected():
    told = said(RuntimeError("it went"))
    assert told == Problem("unexpected", {"type": "RuntimeError", "detail": "it went"})
    assert sentence(told) == "RuntimeError: it went"


def test_a_closed_form_check_is_said_with_its_code(tmp_path):
    from nanoapp_core.formcheck import FormCheck

    check = FormCheck([tmp_path])
    check.close()
    with pytest.raises(WorkerDied) as info:
        check._worker("k", None, None)
    told = said(info.value)
    assert told == Problem("form-check-closed")
    assert sentence(told) == str(info.value)
