"""M6.4 review fixes: time limits on the author's check, layout and confirm; start refused
by them; the field a problem is blamed on; ``confirm`` problems; ``form`` during a run.

Real workers and a test playing the app core over pipes, as ``test_worker_form.py`` does.
Waits are on events; a hanging plugin dies with its worker (the fixture kills it).
"""

import subprocess
import sys
import threading
import time

import pytest

from nanoapp_sdk.transport.protocol import Channel, ChannelClosed, RemoteError

WAIT = 5

PLUGIN = """
import threading

from nanoapp_sdk import File, Layout, Param, Role, experiment, kinds

from nanoapp_sdk.transport import run_dispatch

run_dispatch.CHECK_LIMIT = {limit}
NEVER = threading.Event()


def hang(form):
    open("started", "w").close()
    NEVER.wait(3600)


@experiment(name="Hang", columns={{"n": ""}}, check=hang)
def hanging(run, out: kinds.SourceMeter):
    run.emit(n=1)


def hang_layout(form):
    NEVER.wait(3600)


@experiment(name="HangLay", layout=hang_layout)
def hanging_layout(run, out: kinds.SourceMeter):
    run.emit(n=1)


def hang_confirm(form):
    NEVER.wait(3600)


@experiment(name="HangConf", columns={{"n": ""}}, confirm=hang_confirm)
def hanging_confirm(run, out: kinds.SourceMeter):
    run.emit(n=1)


@experiment(name="Tbl", columns={{"n": ""}})
def tbl(
    run,
    x: float = Param(1.0, max=5),
    f: File = Param(suffixes=(".csv",), max_kb=5),
):
    run.emit(n=1)


def explode(form):
    raise RuntimeError("check must not run")


@experiment(name="Boom", columns={{"n": ""}}, check=explode, confirm=explode)
def boom(run, out: kinds.SourceMeter, top: float = Param(1.0, max=10)):
    run.emit(n=1)


def checked(form):
    return {{"top": "too high"}} if form.top > 5 else None


def laid(form):
    return Layout({{"n": ""}})


def confirmed(form):
    picks = [form.out] if form.other is None else [form.out, form.other]
    return [f"{{p.field()}} {{p.channel}} ends {{p.at_end}}" for p in picks]


@experiment(name="Top", layout=laid, check=checked, confirm=confirmed)
def top(
    run,
    out: kinds.SourceMeter = Role(at_end=("zero", "keep")),
    other: kinds.SourceMeter | None = None,
    top: float = Param(1.0, max=10),
):
    run.emit(n=1)


def odd(form):
    return [(["a"], "message")]


@experiment(name="Odd", columns={{"n": ""}}, check=odd)
def oddly(run, out: kinds.SourceMeter):
    run.emit(n=1)


@experiment(name="Ends", columns={{"n": ""}})
def ends(run, out: kinds.SourceMeter = Role(at_end=("zero", "keep"))):
    run.log(f"ends {{out.at_end}}")
    run.emit(n=1)


@experiment(name="Slow", columns={{"n": ""}})
def slow(run, out: kinds.SourceMeter):
    out.set_voltage(1.0)
    run.emit(n=1)
"""


class Core:
    """The app core, as far as these tests need it: a worker process and a Channel to it."""

    def __init__(self, folder, entry):
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "nanoapp_sdk", "worker", entry],
            cwd=folder,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
        self.notices = []
        self.cond = threading.Condition()
        self.on_call = lambda params: {"value": 0.0}
        self.channel = Channel(
            self.proc.stdout,
            self.proc.stdin,
            on_request=self._request,
            on_notice=self._notice,
        )
        self.channel.start()

    def _notice(self, method, params):
        with self.cond:
            self.notices.append((method, params))
            self.cond.notify_all()

    def _request(self, method, params):
        if method == "kind.call":
            return self.on_call(params)
        raise LookupError(method)

    def request(self, name, /, **params):
        return self.channel.request(name, timeout=WAIT, **params)

    def wait_notice(self, method):
        end = time.monotonic() + WAIT
        with self.cond:
            seen = 0
            while True:
                while seen < len(self.notices):
                    name, params = self.notices[seen]
                    seen += 1
                    if name == method:
                        return params
                left = end - time.monotonic()
                assert left > 0, f"no {method} notice within {WAIT} s"
                self.cond.wait(left)

    def count(self, method):
        with self.cond:
            return sum(1 for name, _ in self.notices if name == method)

    def kill(self):
        self.proc.kill()
        self.proc.wait()


def pick(channel, **settings):
    return {"channel": channel, "kind": "SourceMeter", "settings": settings}


@pytest.fixture
def plugin(tmp_path):
    cores = []

    def make(entry, limit=0.3):
        (tmp_path / "rv_plugin.py").write_text(
            PLUGIN.format(limit=limit), encoding="utf-8"
        )
        core = Core(tmp_path, f"rv_plugin:{entry}")
        cores.append(core)
        core.wait_notice("hello")
        return core

    yield make
    for core in cores:
        core.kill()


def line_of(tmp_path, text):
    source = (tmp_path / "rv_plugin.py").read_text(encoding="utf-8")
    for number, line in enumerate(source.splitlines(), 1):
        if line.startswith(text):
            return number
    raise AssertionError(text)


def wait_for(path):
    end = time.monotonic() + WAIT
    while not path.exists():
        assert time.monotonic() < end, f"{path} never appeared"
        time.sleep(0.01)


GOOD = {"out": pick("A:1")}


# -- A: the time limit ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("entry", "what", "func"),
    [
        ("hanging", "check", "def hang(form)"),
        ("hanging_layout", "layout", "def hang_layout(form)"),
    ],
)
def test_a_hanging_form_is_the_plugins_error_at_the_limit(
    plugin, tmp_path, entry, what, func
):
    core = plugin(entry)
    began = time.monotonic()
    reply = core.request("form", params={}, roles=GOOD)
    assert time.monotonic() - began < WAIT
    assert reply["problems"] == [] and reply["layout"] is None
    error = reply["error"]
    assert error["message"] == f"{what} took longer than 0.3 s"
    assert error["file"].endswith("rv_plugin.py")
    assert error["line"] == line_of(tmp_path, func)


def test_a_hanging_confirm_is_the_plugins_error_at_the_limit(plugin, tmp_path):
    core = plugin("hanging_confirm")
    reply = core.request("confirm", params={}, roles=GOOD)
    assert reply["lines"] == []
    assert "confirm took longer" in reply["error"]["message"]
    assert reply["error"]["line"] == line_of(tmp_path, "def hang_confirm(form)")


def test_while_a_check_hangs_a_new_form_or_confirm_is_refused_at_once(plugin):
    core = plugin("hanging", limit=2)
    assert "error" in core.request("form", params={}, roles=GOOD)
    for name in ("form", "confirm"):
        began = time.monotonic()
        reply = core.request(name, params={}, roles=GOOD)
        # a refusal that waited for the check would take the whole limit (2 s)
        assert time.monotonic() - began < 1.5
        assert reply["error"]["message"] == "the previous check is still running"


def test_describe_and_shutdown_answer_while_a_check_hangs(plugin, tmp_path):
    core = plugin("hanging", limit=60)
    answers = []

    def ask():
        try:
            answers.append(core.request("form", params={}, roles=GOOD))
        except ChannelClosed as error:  # the worker left without answering it
            answers.append(error)

    asking = threading.Thread(target=ask, daemon=True)
    asking.start()
    wait_for(tmp_path / "started")  # the check has begun
    assert core.request("describe")["name"] == "Hang"
    assert core.request("shutdown") == {}
    assert core.proc.wait(WAIT) == 0
    asking.join(WAIT)
    assert len(answers) == 1 and isinstance(answers[0], ChannelClosed)


def test_start_refuses_while_a_check_hangs_and_touches_no_instrument(plugin):
    core = plugin("hanging")
    calls = []
    core.on_call = lambda params: calls.append(params)
    with pytest.raises(RemoteError) as caught:
        core.request("start", run=1, params={}, roles=GOOD)
    assert "check took longer" in caught.value.message
    assert calls == []
    assert core.count("run.state") == 0


# -- B: start runs check and layout --------------------------------------------------


def test_start_is_refused_with_the_problems_of_check(plugin):
    core = plugin("top")
    calls = []
    core.on_call = lambda params: calls.append(params)
    with pytest.raises(RemoteError) as caught:
        core.request("start", run=1, params={"top": 7}, roles=GOOD)
    assert caught.value.data["problems"] == [{"field": "top", "message": "too high"}]
    assert "top" in caught.value.message
    assert calls == [] and core.count("run.state") == 0
    # nothing was started: a good start goes through
    core.on_call = lambda params: {"value": 0.0}
    assert core.request("start", run=2, params={"top": 2}, roles=GOOD) == {
        "started": True
    }
    assert core.wait_notice("run.state")["state"] == "done"


def test_start_is_refused_when_check_raises(plugin):
    core = plugin("oddly")
    with pytest.raises(RemoteError) as caught:
        core.request("start", run=1, params={}, roles=GOOD)
    assert "unknown field" in caught.value.message
    assert caught.value.data["error"]["message"] == caught.value.message


def test_start_refuses_two_bindings_with_one_name(plugin):
    core = plugin("top")
    roles = {
        "out": dict(pick("A:1"), binding="x"),
        "other": dict(pick("A:2"), binding="x"),
    }
    with pytest.raises(RemoteError) as caught:
        core.request("start", run=1, params={}, roles=roles)
    assert caught.value.type == "ParameterError" and "'x'" in caught.value.message
    clash = {"out": pick("A:1"), "other": dict(pick("A:2"), binding="out")}
    with pytest.raises(RemoteError) as caught:
        core.request("start", run=1, params={}, roles=clash)
    assert "'out'" in caught.value.message


# -- form: the field at fault, every problem, the layout -----------------------------

FILE = {"name": "a.csv", "data": "MQ==", "sha256": "x"}


def fields(reply):
    return [p["field"] for p in reply["problems"]]


def test_the_field_blamed_is_the_one_at_fault_not_the_first_key(plugin):
    core = plugin("tbl")
    reply = core.request("form", params={"x": 2}, roles={})
    assert fields(reply) == ["f"]


def test_form_lists_every_parameter_and_role_problem(plugin):
    core = plugin("tbl")
    reply = core.request("form", params={"x": 9}, roles={})
    assert fields(reply) == ["x", "f"]
    core = plugin("boom")
    reply = core.request("form", params={"top": 99}, roles={})
    assert fields(reply) == ["top", "out"]
    assert "error" not in reply and reply["layout"] is None


def test_check_is_not_run_while_there_are_problems_but_the_layout_still_is(plugin):
    core = plugin("top")
    reply = core.request("form", params={"top": 7}, roles={})
    assert fields(reply) == ["out"]  # check would have said "top"
    assert [c["name"] for c in reply["layout"]["columns"]] == ["n"]
    reply = core.request("form", params={"top": 7}, roles=GOOD)
    assert fields(reply) == ["top"]


def test_a_pick_of_another_kind_is_a_problem_on_that_pick(plugin):
    core = plugin("top")
    other = dict(pick("A:1"), kind="Voltmeter")
    reply = core.request("form", params={}, roles={"out": pick("A:1"), "other": other})
    assert fields(reply) == ["other"]
    assert "Voltmeter" in reply["problems"][0]["message"]
    assert "SourceMeter" in reply["problems"][0]["message"]


# -- confirm -------------------------------------------------------------------------


def test_confirm_with_bad_parameters_returns_problems_not_an_error(plugin):
    core = plugin("boom")
    reply = core.request("confirm", params={"top": 99}, roles=GOOD)
    assert reply["lines"] == [] and "error" not in reply
    assert fields(reply) == ["top"]
    reply = core.request("confirm", params={}, roles={})
    assert fields(reply) == ["out"]


def test_confirm_says_what_each_channel_ends_as(plugin):
    core = plugin("top")
    roles = {
        "out": dict(pick("A:1"), at_end="keep"),
        "other": pick("A:2"),
    }
    reply = core.request("confirm", params={}, roles=roles)
    assert reply == {"lines": ["out A:1 ends keep", "other A:2 ends zero"]}


def test_a_field_that_is_not_text_is_the_unknown_field_error(plugin, tmp_path):
    core = plugin("oddly")
    reply = core.request("form", params={}, roles=GOOD)
    assert reply["error"]["message"] == "check returned an unknown field ['a']"
    assert reply["error"]["line"] == line_of(tmp_path, "def odd(form)")


# -- form and confirm during a run ---------------------------------------------------


def test_form_and_confirm_are_answered_while_a_run_is_in_progress(plugin):
    core = plugin("slow", limit=5)
    release, inside = threading.Event(), threading.Event()

    def call(params):
        inside.set()
        assert release.wait(WAIT)
        return {"value": 0.0}

    core.on_call = call
    core.request("start", run=1, params={}, roles=GOOD)
    try:
        assert inside.wait(WAIT)
        assert core.request("form", params={}, roles=GOOD) == {
            "problems": [],
            "layout": None,
        }
        assert core.request("confirm", params={}, roles=GOOD) == {"lines": []}
        assert core.count("run.state") == 0  # the run is still in progress
    finally:
        release.set()
    assert core.wait_notice("run.state")["state"] == "done"


# -- the port knows its ending, the last state says the function started -------------


def test_a_port_carries_the_chosen_ending_and_the_state_says_it_started(plugin):
    core = plugin("ends")
    roles = {"out": dict(pick("A:1"), at_end="keep")}
    core.request("start", run=1, params={}, roles=roles)
    state = core.wait_notice("run.state")
    assert state["state"] == "done" and state["started"] is True
    texts = [p["text"] for m, p in core.notices if m == "run.log"]
    assert texts == ["ends keep"]
    core = plugin("ends")
    core.request("start", run=1, params={}, roles=GOOD)
    core.wait_notice("run.state")
    assert [p["text"] for m, p in core.notices if m == "run.log"] == ["ends zero"]
