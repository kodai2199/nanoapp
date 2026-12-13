"""The bridge kit: a state property that notifies by itself, a guarded action, a launch."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from nanoapp.app import _release_bridges
from nanoapp.bridges import Bridges, register
from nanoapp.bridges.base import Bridge, Domain, acts, action, one_line, state
from nanoapp.bridges.bench import Bench
from nanoapp.bridges.compare import Compare
from nanoapp.bridges.context import AppContext
from nanoapp.bridges.experiments import Experiments
from nanoapp.bridges.queue import Queue
from nanoapp.bridges.run import Run
from nanoapp.bridges.runs import Runs
from PySide6.QtCore import QCoreApplication, QMetaMethod, QObject, QUrl
from PySide6.QtQml import QQmlComponent, QQmlEngine

from tests.bridges_support import Set, enter_project, until

pytest_plugins = ("tests.bridges_support",)


class Probe(Bridge):
    busy = state(bool, False)
    title = state(str, "")
    rows = state("QVariantList", [])

    @action("boom")
    def boom(self) -> None:
        raise OSError("disk gone")

    @action("pick", str, result=str, nothing="none")
    def pick(self, text: str) -> str:
        if not text:
            raise ValueError("empty")
        return text.upper()


class Counter(Domain):
    def __init__(self, context: Any) -> None:
        super().__init__(context)
        self.count = 0
        self.publish()

    def _build(self) -> dict[str, Any]:
        return {"count": self.count, "rows": [self.count]}

    @acts("bump")
    def _bump(self, by: int) -> dict[str, int]:
        self.count += by
        return {"now": self.count}

    @acts("boom")
    def _boom(self) -> None:
        raise OSError("disk gone")


@pytest.fixture
def probe(qapp: Any) -> Probe:
    return Probe(AppContext.__new__(AppContext))


def wait_for(until: Callable[[], bool], seconds: float = 5.0) -> None:
    end = time.monotonic() + seconds
    while not until():
        assert time.monotonic() < end, "timed out"
        QCoreApplication.processEvents()
        time.sleep(0.002)


def test_one_line_joins_white_space() -> None:
    assert one_line("a \n b\t c") == "a b c"


def test_state_notifies_once_and_only_on_change(probe: Probe) -> None:
    seen: list[bool] = []
    probe.busyChanged.connect(lambda: seen.append(probe.busy))
    probe.busy = False  # the default again: nothing
    probe.busy = True
    probe.busy = True
    probe.busy = False
    assert seen == [True, False]


def test_states_start_at_their_default_and_do_not_share_it(qapp: Any) -> None:
    one, other = Probe(None), Probe(None)  # type: ignore[arg-type]
    one.rows = [1]
    assert (one.title, one.busy, one.rows, other.rows) == ("", False, [1], [])


def test_state_is_a_qml_property_that_qml_reads_and_cannot_write(
    probe: Probe, qapp: Any
) -> None:
    engine = QQmlEngine()
    engine.rootContext().setContextProperty("Probe", probe)
    component = QQmlComponent(engine)
    component.setData(
        b"import QtQml\nQtObject { property bool seen: Probe.busy\n"
        b"  function poke() { Probe.busy = true } }",
        QUrl("kit.qml"),
    )
    item: QObject = component.create()
    assert item is not None, component.errorString()
    assert item.property("seen") is False
    probe.busy = True
    assert item.property("seen") is True
    probe.busy = False
    item.metaObject().invokeMethod(item, "poke")
    assert probe.busy is False  # a state is read-only for QML


def test_an_action_that_raises_is_refused_and_returns_nothing(probe: Probe) -> None:
    told: list[tuple] = []
    probe.refusedProblem.connect(
        lambda action, problem: told.append((action, problem["code"], problem["facts"]))
    )
    assert probe.pick("ab") == "AB"
    assert probe.pick("") == "none"
    probe.boom()
    assert told == [
        ("pick", "invalid-value", {"value": ""}),
        ("boom", "os-error", {"reason": "disk gone"}),
    ]


def test_an_error_with_a_code_and_a_detail_keeps_them(probe: Probe) -> None:
    class Coded(Exception):
        code = "no-manifest"
        detail = "not\nthere"

    told: list[tuple] = []
    probe.refusedProblem.connect(
        lambda action, problem: told.append((action, problem["code"], problem["facts"]))
    )
    probe.launch(
        "k",
        lambda: 1 / 0,
        done=lambda _: None,
        failed=lambda _: (_ for _ in ()).throw(Coded()),
    )
    wait_for(lambda: bool(told))
    assert told == [("k", "no-manifest", {"detail": "not there"})]


def test_launch_runs_off_the_gui_thread_and_lands_on_it(probe: Probe) -> None:
    ran: list[int] = []
    landed: list[tuple[Any, int]] = []
    probe.launch(
        "k",
        lambda: ran.append(threading.get_ident()) or "result",
        done=lambda outcome: landed.append((outcome, threading.get_ident())),
    )
    wait_for(lambda: bool(landed))
    assert landed == [("result", threading.get_ident())]
    assert ran != [threading.get_ident()]
    assert not probe.launching()


def test_the_latest_launch_of_a_key_wins(probe: Probe) -> None:
    release = threading.Event()
    landed: list[str] = []
    probe.launch("k", lambda: release.wait(5) and "first", done=landed.append)
    probe.launch("k", lambda: "second", done=landed.append)
    wait_for(lambda: landed == ["second"])
    release.set()
    wait_for(lambda: not probe.launching())
    assert landed == ["second"]


def test_launches_of_other_keys_do_not_drop_each_other(probe: Probe) -> None:
    landed: list[str] = []
    probe.launch("a", lambda: "a", done=landed.append)
    probe.launch("b", lambda: "b", done=landed.append)
    wait_for(lambda: len(landed) == 2)
    assert sorted(landed) == ["a", "b"]


def test_dropped_launches_land_nowhere(probe: Probe) -> None:
    release = threading.Event()
    landed: list[str] = []
    probe.launch("k", lambda: release.wait(5) and "late", done=landed.append)
    probe.drop_launches()
    release.set()
    wait_for(lambda: not probe.launching())
    assert landed == []


def test_a_launch_that_raises_is_refused_under_its_key(probe: Probe) -> None:
    told: list[tuple] = []
    probe.refusedProblem.connect(
        lambda action, problem: told.append((action, problem["code"], problem["facts"]))
    )

    def work() -> None:
        raise PermissionError(13, "no way")

    probe.launch("save", work, done=lambda _: None)
    wait_for(lambda: bool(told))
    assert told == [("save", "not-writable", {"reason": "no way"})]


def test_a_launch_that_raises_goes_to_its_own_failed(probe: Probe) -> None:
    errors: list[BaseException] = []
    told: list[tuple] = []
    probe.refusedProblem.connect(
        lambda action, problem: told.append((action, problem["code"], problem["facts"]))
    )

    def work() -> None:
        raise RuntimeError("bad")

    probe.launch("k", work, done=lambda _: None, failed=errors.append)
    wait_for(lambda: bool(errors))
    assert [str(error) for error in errors] == ["bad"] and told == []


def test_a_done_that_raises_is_refused_not_lost(probe: Probe) -> None:
    told: list[tuple] = []
    probe.refusedProblem.connect(
        lambda action, problem: told.append((action, problem["code"], problem["facts"]))
    )

    def done(_: Any) -> None:
        raise RuntimeError("in  done")

    probe.launch("k", lambda: 1, done=done)
    wait_for(lambda: bool(told))
    assert told == [("k", "internal", {"detail": "in done"})]


def test_assign_notifies_after_every_value_is_in_place(probe: Probe) -> None:
    seen: list[tuple[str, bool]] = []
    probe.titleChanged.connect(lambda: seen.append((probe.title, probe.busy)))
    probe.assign(title="a", busy=True, rows=[])
    assert seen == [("a", True)]


def test_join_launches_waits_for_the_work_and_names_what_stays(probe: Probe) -> None:
    gate = threading.Event()
    probe.launch("slow", gate.wait, lambda _: None)
    assert probe.join_launches(0.05) == ["slow"]
    gate.set()
    assert probe.join_launches(5.0) == []


def test_drop_launches_of_some_keys_leaves_the_others(probe: Probe) -> None:
    landed: list[str] = []
    probe.launch("a", lambda: "a", landed.append)
    probe.launch("b", lambda: "b", landed.append)
    probe.drop_launches("a")
    wait_for(lambda: not probe.launching())
    wait_for(lambda: landed == ["b"])


def test_a_flying_launch_holds_no_qobject_for_its_thread_to_drop(probe: Probe) -> None:
    from tests.bridges.test_bridges_bench_notifier import reaches_qobject

    gate = threading.Event()
    probe.launch("slow", gate.wait, lambda _: probe.rows)
    jobs = list(probe._flying)
    assert jobs and not any(reaches_qobject(job.work) for job in jobs)
    gate.set()
    wait_for(lambda: not probe.launching())


def test_renew_notifies_even_when_the_value_is_equal(probe: Probe) -> None:
    seen: list[int] = []
    probe.rowsChanged.connect(lambda: seen.append(1))
    probe.renew("rows", [])
    assert seen == [1]


# --- behaviours every bridge shares, written once over all of them -----------------------------

RELEASED = (
    "updates",
    "doctor",
    "plugins",
    "bench",
    "runs",
    "experiments",
    "run",
    "queue",
    "analyses",
    "compare",
    "notifier",
)
SLOT_ARGUMENTS: dict[str, Any] = {
    "QString": "x",
    "int": 0,
    "double": 0.0,
    "bool": False,
    "QVariantMap": {},
    "QVariantList": [],
    "QVariant": "",
}
RE_WORDING = {
    "bench": Bench,
    "runs": Runs,
    "experiments": Experiments,
    "run": Run,
    "queue": Queue,
    "compare": Compare,
}


@pytest.fixture
def shared(qapp: Any, tmp_path: Path, context: AppContext, fake_live: Any) -> Bridges:
    """Every bridge, built and wired as the app does, with no engine and a fake live bench."""
    context.live_factory, context.app_root = fake_live, None
    (tmp_path / "i18n").mkdir()
    made = register(context, tmp_path / "i18n")
    enter_project(
        Set(
            context,
            made.shell,
            made.users,
            made.projects,
            made.settings,
            made.language,
            made.finder,
            made.bench,
        )
    )
    until(lambda: made.bench.active, what="the bench")
    return made


def methods_of(bridge: QObject, kind: QMetaMethod.MethodType) -> list[QMetaMethod]:
    meta = type(bridge).staticMetaObject
    found = [
        meta.method(index) for index in range(meta.methodOffset(), meta.methodCount())
    ]
    return [method for method in found if method.methodType() == kind]


@pytest.mark.parametrize("name", RELEASED)
def test_a_released_bridge_does_nothing(
    shared: Bridges, name: str, capfd: pytest.CaptureFixture[str]
) -> None:
    """After the app's own release order, a slot the QML still calls raises nothing, prints
    nothing and reports nothing done: the app closes bridges in a fixed order, and a queued call
    can still arrive."""
    bridge = getattr(shared, name)
    done: list[str] = []
    if hasattr(bridge, "done"):
        bridge.done.connect(lambda *args: done.append(args[0]))
    shared.close()
    _release_bridges(shared)
    capfd.readouterr()
    slots = methods_of(bridge, QMetaMethod.MethodType.Slot)
    assert slots or name == "notifier"  # the check does see the slots
    for slot in slots:
        called = bytes(slot.name()).decode()
        arguments = [SLOT_ARGUMENTS[bytes(t).decode()] for t in slot.parameterTypes()]
        getattr(bridge, called)(*arguments)
        if (
            called != "copyReport"
        ):  # copying the report to the clipboard says so, whatever the state
            assert done == [], called
    for connected in (
        shared.shell.projectChanged,
        shared.shell.userChanged,
        shared.settings.snapshotChanged,
    ):
        connected.emit()
    QCoreApplication.processEvents()
    err = capfd.readouterr().err
    assert "Traceback" not in err and "Error" not in err, err[-600:]


@pytest.mark.parametrize("name", RE_WORDING)
def test_a_bridge_re_words_when_the_language_changes(
    qapp: Any,
    tmp_path: Path,
    context: AppContext,
    fake_live: Any,
    monkeypatch: pytest.MonkeyPatch,
    name: str,
) -> None:
    """The bridges that word text themselves (author texts, plot labels, confirm lines) are told
    by the app's language, whichever way it changes; what each says is proved in its own tests."""
    told: list[str] = []
    real = RE_WORDING[name].relabel
    monkeypatch.setattr(
        RE_WORDING[name],
        "relabel",
        lambda self, *a: (told.append(name), real(self, *a))[1],
    )
    context.live_factory, context.app_root = fake_live, None
    (tmp_path / "i18n").mkdir()
    made = register(context, tmp_path / "i18n")
    made.language.languageChanged.emit()
    assert told == [name]
    made.close()
    _release_bridges(made)


def test_a_domain_snapshot_changes_only_when_something_differs(qapp: Any) -> None:
    domain = Counter(None)  # type: ignore[arg-type]
    told: list[int] = []
    domain.snapshotChanged.connect(lambda: told.append(domain.snapshot["version"]))
    assert domain.snapshot == {"version": 1, "count": 0, "rows": [0]}
    domain.act("bump", {"by": 0})
    domain.publish()
    assert told == []
    domain.act("bump", {"by": 2})
    assert domain.snapshot == {"version": 2, "count": 2, "rows": [2]} and told == [2]


def test_an_act_tells_one_event_for_done_and_for_refused(qapp: Any) -> None:
    domain = Counter(None)  # type: ignore[arg-type]
    told: list[dict[str, Any]] = []
    domain.events.connect(told.append)
    answers = [
        domain.act("bump", {"by": 3}),
        domain.act("boom", {}),
        domain.act("nothing", {}),
        domain.act("bump", {"by": "x", "extra": 1}),
    ]
    assert answers == told
    assert told[0] == {"action": "bump", "ok": True, "detail": {"now": 3}}
    codes = [(e["action"], e["ok"], e["problem"]["code"]) for e in told[1:]]
    assert codes == [
        ("boom", False, "os-error"),
        ("nothing", False, "internal"),
        ("bump", False, "internal"),
    ]
    assert told[1]["problem"]["facts"] == {"reason": "disk gone"}


def test_a_launch_failure_of_a_domain_is_an_event_and_release_ends_ties(
    qapp: Any,
) -> None:
    class Owner:
        hook = "kept"

    owner = Owner()
    domain = Counter(None)  # type: ignore[arg-type]
    domain.tie(owner, "hook", "mine", "released")
    assert owner.hook == "mine"
    told: list[dict[str, Any]] = []
    domain.events.connect(told.append)
    domain.launch("k", lambda: 1 / 0, done=lambda _: None)
    wait_for(lambda: bool(told))
    assert told[0]["action"] == "k" and not told[0]["ok"]
    domain.release()
    assert owner.hook == "released" and not domain.launching()


def test_qml_reads_the_snapshot_and_acts(qapp: Any) -> None:
    domain = Counter(None)  # type: ignore[arg-type]
    engine = QQmlEngine()
    engine.rootContext().setContextProperty("Domain", domain)
    component = QQmlComponent(engine)
    component.setData(
        b"import QtQml\nQtObject { property int seen: Domain.snapshot.count\n"
        b"  function poke() { return Domain.act('bump', {by: 4}).detail.now } }",
        QUrl("kit.qml"),
    )
    item: QObject = component.create()
    assert item is not None, component.errorString()
    assert item.property("seen") == 0
    item.metaObject().invokeMethod(item, "poke")
    assert item.property("seen") == 4
