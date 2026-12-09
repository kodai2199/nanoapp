"""The experiment worker's ``form`` and ``confirm`` requests.

A real worker and a test playing the app core over pipes, as ``test_worker_form.py`` does.
Waits are on events (5 s at most).
"""

import subprocess
import sys
import threading
import time

import pytest

from nanoapp_sdk.transport import protocol as _protocol
from nanoapp_sdk.transport.protocol import Channel, decode

WAIT = 5

PLUGIN = """
from nanoapp_sdk import Layout, Param, Roles, Role, Settings, experiment, kinds


class Source(Settings):
    use: str = Param("fixed", choices=("fixed", "inner"))
    value: float = Param(0.0, unit="V", min=0.0, max=5.0, when=("use", "fixed"))


def checked(form):
    if form.boom:
        raise RuntimeError("boom in check")
    found = {}
    if form.top < 1:
        found["top"] = "Too low"
    if form.wrong:
        found["nowhere"] = "No such field"
    if len(form.sources) > 1 and form.sources[0].channel == form.sources[1].channel:
        found[form.sources[1].field()] = {"en": "Same channel", "it": "Stesso canale"}
    return found


def laid(form):
    if form.badlayout:
        return {"not": "a layout"}
    return Layout({"x": "V", "y": "A"}, plots=[("x", "y")])


def confirmed(form):
    if form.boom:
        raise RuntimeError("boom in confirm")
    return [f"Sweep to {form.top} V", {"en": "Two sources", "it": "Due sorgenti"}]


@experiment(name="Rich", layout=laid, check=checked, confirm=confirmed)
def rich(
    run,
    sources: list[kinds.SourceMeter] = Roles(min=1, max=3, each=Source),
    gate: kinds.SourceMeter = Role(),
    top: float = Param(2.0, min=0.0, max=10.0),
    boom: bool = Param(False),
    wrong: bool = Param(False),
    badlayout: bool = Param(False),
):
    run.emit(x=top, y=1.0)
"""

PLAIN = """
from nanoapp_sdk import Param, experiment


@experiment(name="Plain", columns={"x": "V"})
def plain(run, top: float = Param(1.0)):
    run.emit(x=top)
"""


class Spy:
    """The worker's output, noting any line that is not a protocol frame."""

    def __init__(self, stream):
        self._stream = stream
        self.bad = []

    def readline(self):
        line = self._stream.readline()
        if line.strip():
            try:
                decode(line)
            except ValueError:
                self.bad.append(line)
        return line


class Core:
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
        self.spy = Spy(self.proc.stdout)
        self.channel = Channel(
            self.spy, self.proc.stdin, on_request=self._request, on_notice=self._notice
        )
        self.channel.start()

    def _notice(self, method, params):
        with self.cond:
            self.notices.append((method, params))
            self.cond.notify_all()

    def _request(self, method, params):
        if method == "kind.call":
            return {"value": 0.0}
        raise LookupError(method)

    def request(self, name, /, **params):
        return self.channel.request(name, timeout=WAIT, **params)

    def wait_notice(self, method, timeout=WAIT, **match):
        end = time.monotonic() + timeout
        with self.cond:
            seen = 0
            while True:
                while seen < len(self.notices):
                    name, params = self.notices[seen]
                    seen += 1
                    if name == method and all(
                        params.get(k) == v for k, v in match.items()
                    ):
                        return params
                left = end - time.monotonic()
                if left <= 0:
                    raise AssertionError(f"no {method} notice within {timeout} s")
                self.cond.wait(left)

    def kill(self):
        self.proc.kill()
        self.proc.wait()


@pytest.fixture
def start(tmp_path):
    (tmp_path / "form_plugin.py").write_text(PLUGIN, encoding="utf-8")
    (tmp_path / "p3_plain.py").write_text(PLAIN, encoding="utf-8")
    cores = []

    def make(entry):
        core = Core(tmp_path, entry)
        cores.append(core)
        core.wait_notice("hello")
        return core

    yield make
    for core in cores:
        core.kill()
    assert all(core.spy.bad == [] for core in cores)


def pick(channel, **settings):
    return {"channel": channel, "kind": "SourceMeter", "settings": settings}


GOOD = {"sources": [pick("A:1"), pick("A:2")], "gate": pick("B:1")}


def test_the_protocol_describes_form_and_confirm():
    assert "form" in _protocol.__doc__ and "confirm" in _protocol.__doc__


def test_the_hello_says_the_protocol(start):
    core = start("form_plugin:rich")
    assert core.wait_notice("hello")["protocol"] == _protocol.PROTOCOL


def test_form_returns_no_problems_and_the_layout(start):
    core = start("form_plugin:rich")
    reply = core.request("form", params={}, roles=GOOD)
    assert reply["problems"] == []
    assert [c["name"] for c in reply["layout"]["columns"]] == ["x", "y"]
    assert reply["layout"]["plots"]
    assert "error" not in reply


def test_form_returns_the_check_problems_in_order_with_language_dicts(start):
    core = start("form_plugin:rich")
    roles = {"sources": [pick("A:1"), pick("A:1")], "gate": pick("B:1")}
    reply = core.request("form", params={"top": 0.5}, roles=roles)
    assert reply["problems"] == [
        {"field": "top", "message": "Too low"},
        {
            "field": "sources[1]",
            "message": {"en": "Same channel", "it": "Stesso canale"},
        },
    ]
    assert reply["layout"] is not None


def test_form_answers_before_during_and_without_a_start(start):
    core = start("form_plugin:rich")
    assert core.request("form", params={}, roles=GOOD)["problems"] == []
    core.request("start", run=1, params={}, roles=GOOD)
    core.wait_notice("run.state", state="done")
    assert core.request("form", params={}, roles=GOOD)["problems"] == []
    assert core.request("confirm", params={}, roles=GOOD)["lines"]


def test_form_without_check_or_layout_is_empty(start):
    core = start("p3_plain:plain")
    assert core.request("form", params={}, roles={}) == {"problems": [], "layout": None}


def test_a_parameter_out_of_range_is_a_problem_on_its_field(start):
    core = start("form_plugin:rich")
    reply = core.request("form", params={"top": 99}, roles=GOOD)
    assert reply["layout"] is None and "error" not in reply
    assert [p["field"] for p in reply["problems"]] == ["top"]
    assert "top" in reply["problems"][0]["message"]


def test_an_unknown_parameter_is_a_problem_on_that_name(start):
    core = start("form_plugin:rich")
    reply = core.request("form", params={"nope": 1}, roles=GOOD)
    assert [p["field"] for p in reply["problems"]] == ["nope"]


def test_a_missing_required_role_is_a_problem_on_the_role(start):
    core = start("form_plugin:rich")
    reply = core.request("form", params={}, roles={"sources": [pick("A:1")]})
    assert [p["field"] for p in reply["problems"]] == ["gate"]


def test_a_list_role_over_its_maximum_is_a_problem_on_the_role(start):
    core = start("form_plugin:rich")
    roles = {**GOOD, "sources": [pick(f"A:{i}") for i in range(4)]}
    reply = core.request("form", params={}, roles=roles)
    assert [p["field"] for p in reply["problems"]] == ["sources"]


def test_a_setting_out_of_range_is_a_problem_on_the_setting(start):
    core = start("form_plugin:rich")
    roles = {**GOOD, "sources": [pick("A:1"), pick("A:2", value=99)]}
    reply = core.request("form", params={}, roles=roles)
    assert [p["field"] for p in reply["problems"]] == ["sources[1].value"]


def test_an_unknown_setting_is_a_problem_on_the_pick(start):
    core = start("form_plugin:rich")
    roles = {**GOOD, "sources": [pick("A:1", nope=1)]}
    reply = core.request("form", params={}, roles=roles)
    assert [p["field"] for p in reply["problems"]] == ["sources[0]"]


def test_a_malformed_pick_is_a_problem_on_the_role(start):
    core = start("form_plugin:rich")
    reply = core.request("form", params={}, roles={**GOOD, "gate": "B:1"})
    assert [p["field"] for p in reply["problems"]] == ["gate"]


def test_an_unknown_field_from_check_is_the_plugins_error(start):
    core = start("form_plugin:rich")
    reply = core.request("form", params={"wrong": True}, roles=GOOD)
    assert reply["problems"] == [] and reply["layout"] is None
    assert "unknown field 'nowhere'" in reply["error"]["message"]


def test_an_exception_in_check_comes_back_with_the_authors_file_and_line(start):
    core = start("form_plugin:rich")
    reply = core.request("form", params={"boom": True}, roles=GOOD)
    assert reply["problems"] == [] and reply["layout"] is None
    error = reply["error"]
    assert error["type"] == "RuntimeError" and "boom in check" in error["message"]
    assert error["file"].endswith("form_plugin.py") and error["line"] > 0


def test_a_layout_that_is_not_a_layout_is_the_plugins_error(start):
    core = start("form_plugin:rich")
    reply = core.request("form", params={"badlayout": True}, roles=GOOD)
    assert "layout must return Layout" in reply["error"]["message"]


def test_confirm_returns_the_lines(start):
    core = start("form_plugin:rich")
    reply = core.request("confirm", params={"top": 3}, roles=GOOD)
    assert reply == {
        "lines": ["Sweep to 3.0 V", {"en": "Two sources", "it": "Due sorgenti"}]
    }


def test_confirm_without_a_function_has_no_lines(start):
    core = start("p3_plain:plain")
    assert core.request("confirm", params={}, roles={}) == {"lines": []}


def test_an_exception_in_confirm_comes_back_as_an_error(start):
    core = start("form_plugin:rich")
    reply = core.request("confirm", params={"boom": True}, roles=GOOD)
    assert reply["lines"] == []
    assert reply["error"]["type"] == "RuntimeError"
    assert reply["error"]["file"].endswith("form_plugin.py")


def test_confirm_with_a_bad_parameter_returns_problems_on_fields(start):
    # was an error reply (ParameterError); now the shape ``form`` uses
    core = start("form_plugin:rich")
    reply = core.request("confirm", params={"top": 99}, roles=GOOD)
    assert reply["lines"] == [] and "error" not in reply
    assert [p["field"] for p in reply["problems"]] == ["top"]
