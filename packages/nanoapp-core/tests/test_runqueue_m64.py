"""The queue since M6.4 (F4, Q4, R14): an entry keeps the request whole and the lines the
user confirmed, a series may run over a pick's setting, and a held channel holds the queue
like any blocker. On fake control; the real settings come from the lockin-sweep manifest."""

import importlib.util
from pathlib import Path

import pytest
from nanoapp_core import plugins
from nanoapp_core.experiments import Offer
from nanoapp_core.errors import Blocker, RunRefused
from nanoapp_core.formcheck import Pick
from nanoapp_core.runcontrol import Request, RunControl
from nanoapp_core.runqueue import _hidden

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location(
    "queue_m64_base", HERE / "test_runqueue.py"
)
base = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(base)
made, fake = base.made, base.fake

REF = "lockin-sweep:lockin_sweep:lockin_sweep"
FOLDERS = [HERE / "plugins", HERE.parents[2] / "plugins"]


def _declared():
    for plugin in plugins.find(FOLDERS):
        for entry in plugin.entries:
            if entry.kind == "experiment" and f"{plugin.name}:{entry.ref}" == REF:
                return entry.declared
    raise AssertionError("lockin-sweep not found")


class Control(base.FakeControl):
    """The fake control with the sweep's real manifest and a `confirm` the test steers."""

    def __init__(self):
        super().__init__()
        self.confirmed = []
        self.lines = ("Sources go to 1 V",)
        self.confirm_raises = None

    def declared(self, ref):
        return _declared() if ref == REF else None

    def offers(self):
        block = _declared()
        return [
            Offer(
                REF,
                "Sweep",
                "lockin-sweep",
                "1",
                Path("."),
                (),
                tuple(block["parameters"]),
                {},
                (),
                (),
                (),
            )
        ]

    def check(self, request):
        if request.experiment != REF:
            return super().check(request)
        return {}, {}, tuple(self.blockers)

    def confirm(self, request):
        self.confirmed.append(request)
        if self.confirm_raises is not None:
            raise self.confirm_raises
        return type("Confirmed", (), {"lines": self.lines})()


@pytest.fixture
def control():
    return Control()


@pytest.fixture
def queue(control):
    built = base.RunQueue(control)
    yield built
    built.close()


def picks(*uses):
    """sources picked on aux1, aux2, ...: `uses` each pick's `use`."""
    return {
        "sources": tuple(
            Pick(f"lockin1:aux{i + 1}", {"use": use}) for i, use in enumerate(uses)
        )
    }


def request(*uses, **values):
    return Request(REF, values, "n", "s", "notes", picks(*uses))


def test_an_entry_keeps_the_request_whole_and_the_lines_confirmed_at_the_add(
    control, queue
):
    given = request("fixed", "fixed")
    entry = queue.add(given)
    assert entry.confirmation == ("Sources go to 1 V",)
    kept = entry.request
    assert kept.roles == given.roles and (kept.name, kept.sample) == ("n", "s")
    assert kept.confirmation == entry.confirmation and len(control.confirmed) == 1
    queue.run()
    assert control.started == [kept]  # the start carries the lines for the record


def test_a_confirm_that_fails_refuses_the_add_and_adds_nothing(control, queue):
    control.confirm_raises = RuntimeError("worker gone")
    with pytest.raises(RunRefused, match="worker gone"):
        queue.add(request("fixed"))
    assert queue.view().entries == ()


def test_a_series_confirms_each_value_and_stores_that_runs_own_request(control, queue):
    entries = queue.add_series(request("fixed", "fixed"), "sources[0].value", "0:1:0.5")
    assert len(entries) == 3 and len(control.confirmed) == 3
    asked = [r.roles["sources"][0].settings["value"] for r in control.confirmed]
    assert asked == [0.0, 0.5, 1.0]
    assert {e.confirmation for e in entries} == {("Sources go to 1 V",)}


class ValueControl(Control):
    """The author's check refuses a source above 0.75; the lines name the value."""

    @staticmethod
    def _value(request):
        return request.roles["sources"][0].settings.get("value")

    def check(self, request):
        converted, problems, blockers = super().check(request)
        if self._value(request) is not None and self._value(request) > 0.75:
            problems = {"sources[0].value": ("above-max", (0.75,))}
        return converted, problems, blockers

    def confirm(self, request):
        self.confirmed.append(request)
        return type("Confirmed", (), {"lines": (f"value {self._value(request)}",)})()


def test_a_series_whose_last_value_is_refused_adds_nothing_and_names_it():
    control = ValueControl()
    queue = base.RunQueue(control)
    try:
        with pytest.raises(RunRefused, match=r"= 1\.0") as refused:
            queue.add_series(request("fixed"), "sources[0].value", "0:1:0.5")
        assert refused.value.problems == {"sources[0].value": ("above-max", (0.75,))}
        assert queue.view().entries == () and control.confirmed == []
    finally:
        queue.close()


def test_a_series_stores_each_runs_own_confirmation_lines():
    control = ValueControl()
    queue = base.RunQueue(control)
    try:
        entries = queue.add_series(request("fixed"), "sources[0].value", "0:0.5:0.25")
        assert [e.confirmation for e in entries] == [
            ("value 0.0",),
            ("value 0.25",),
            ("value 0.5",),
        ]
        assert [e.request.confirmation for e in entries] == [
            e.confirmation for e in entries
        ]
    finally:
        queue.close()


def test_a_series_whose_confirm_refuses_one_value_adds_nothing():
    class Picky(ValueControl):
        def confirm(self, request):
            if self._value(request) == 0.5:
                raise RuntimeError("worker gone")
            return super().confirm(request)

    queue = base.RunQueue(Picky())
    try:
        with pytest.raises(RunRefused, match="worker gone"):
            queue.add_series(request("fixed"), "sources[0].value", "0:0.5:0.25")
        assert queue.view().entries == ()
    finally:
        queue.close()


def test_a_taken_entry_comes_back_without_the_lines(queue):
    entry = queue.add(request("fixed"))
    assert queue.take(entry.id).confirmation == ()


def test_a_series_over_a_setting_changes_that_pick_only_and_keeps_the_rest(queue):
    given = request("fixed", "fixed", tau=0.01)
    entries = queue.add_series(given, "sources[0].value", "0.1;0.2;0.3")
    assert [e.request.roles["sources"][0].settings["value"] for e in entries] == [
        0.1,
        0.2,
        0.3,
    ]
    for entry in entries:
        sent = entry.request
        assert sent.roles["sources"][1] == given.roles["sources"][1]
        assert sent.roles["sources"][0].channel == "lockin1:aux1"
        assert sent.roles["sources"][0].settings["use"] == "fixed"
        assert (sent.values, sent.name, sent.notes) == (given.values, "n", "notes")
    assert given.roles["sources"][0].settings == {
        "use": "fixed"
    }  # the request itself is not touched


def test_a_series_over_a_setting_checks_its_bounds_like_a_parameter(queue):
    values, problem = queue.series_values(request("inner"), "sources[0].points", "1,5")
    assert problem is not None and problem[0] == "below-min"
    values, problem = queue.series_values(request("inner"), "sources[0].points", "3,5")
    assert values == (3, 5) and problem is None


@pytest.mark.parametrize(
    "uses, target, code",
    [
        (
            ("fixed",),
            "sources[0].start",
            "hidden",
        ),  # start shows for inner and outer only
        (("inner",), "sources[0].value", "hidden"),
        (("fixed",), "sources[0].nothing", "unknown-setting"),
        (("fixed",), "nothing[0].value", "unknown-setting"),
        (("fixed",), "sources.value", "unknown-setting"),  # a list role needs its index
        (("fixed",), "sources[3].value", "not-picked"),
        (("fixed",), "sources[0].use", "not-numeric"),
    ],
)
def test_a_target_that_is_hidden_unknown_or_not_a_number_is_refused_with_its_reason(
    queue, uses, target, code
):
    with pytest.raises(RunRefused) as caught:
        queue.add_series(request(*uses), target, "0:1:0.5")
    assert caught.value.problems[target][0] == code
    assert queue.view().entries == ()


def test_a_role_nobody_picked_is_not_a_target(queue):
    given = Request(REF, {})
    with pytest.raises(RunRefused) as caught:
        queue.add_series(given, "sources[0].value", "0,1")
    assert caught.value.problems["sources[0].value"][0] == "not-picked"


def test_a_parameter_its_when_hides_is_refused_and_a_shown_one_is_not():
    parameters = (
        {"name": "use", "type": "str", "default": "fixed"},
        {
            "name": "v",
            "type": "float",
            "default": 1.0,
            "when": {"name": "use", "values": ["fixed"]},
        },
    )
    assert _hidden(parameters, {"use": "inner"}, "v") is True
    assert _hidden(parameters, {"use": "fixed"}, "v") is False
    assert _hidden(parameters, {}, "v") is False


def test_the_series_over_a_parameter_still_works_as_before(fake, made):
    queue = made()
    entries = queue.add_series(base.sweep(), "vds", "0.1; 0.2")
    assert [e.request.values["vds"] for e in entries] == [0.1, 0.2]
    assert all(e.confirmation == () for e in entries)  # this control cannot confirm


def test_a_held_channel_holds_the_queue_with_its_blocker(control, queue):
    held = Blocker("held", ("gate", "m:a", 0.5, "V"))
    control.blockers = (held,)
    queue.add(request("fixed"))
    queue.run()
    assert control.started == []
    reason, (blockers, problems) = queue.view().held
    assert reason == "refused" and blockers == (held,) and problems == {}
    assert len(queue.view().entries) == 1  # nothing dropped
    control.blockers = ()
    queue.proceed()
    assert len(control.started) == 1


def test_the_control_gives_the_manifest_the_queue_reads_roles_from():
    control = RunControl(object(), FOLDERS, save=None, exports=lambda: [])
    try:
        block = control.declared(REF)
        assert [r["name"] for r in block["roles"]][:2] == ["lockin", "sources"]
        assert control.declared("nothing:nothing:nothing") is None
    finally:
        control.close()


def test_a_series_rescans_the_offers_not_once_per_value(control, queue):
    scans = []
    offers = control.offers
    control.offers = lambda: scans.append(1) or offers()
    queue.add_series(request("fixed", "fixed"), "sources[0].value", "0:1:0.25")
    assert len(scans) <= 2  # reading the values, and the first value's fresh look
