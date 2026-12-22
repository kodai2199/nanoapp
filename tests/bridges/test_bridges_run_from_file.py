"""A form hook on the file (M9.2 B2): the file's other fields hide until it is read, Start waits while
it is, the hook's values go in only for a new file, its choices follow it, a refusal keeps the fields
and only the latest answer is applied. Fake control with a `file_hook`; files under tmp_path only."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

from nanoapp_core.formcheck import FileFieldsResult
from nanoapp_sdk.problem import Problem
from tests.bridges.test_bridges_run_file import REF, write
from tests.bridges_support import until
from tests.queue_support import QueueSet
from tests.run_support import RunSet, collect_codes, open_project
from tools.fakes.run import make_offer

pytest_plugins = ("tests.bridges_support", "tests.run_support", "tests.queue_support")

FROM = {"from_file": "table", "heading": "Table"}
PARAMETERS = (
    {"name": "table", "type": "file", "suffixes": [".csv"], "max_kb": 1, **FROM},
    {"name": "mode", "type": "str", "default": "a", **FROM},
    {"name": "skip", "type": "int", "default": 0, **FROM},
    {"name": "other", "type": "int", "default": 0},
)


def answer(request: Any, **fields: Any) -> FileFieldsResult:
    return FileFieldsResult(
        {
            k: {"choices": None, "value": None, "shown": True, **v}
            for k, v in fields.items()
        },
        request=request,
    )


def opened(rs: RunSet, hook: Any) -> Any:
    offer = make_offer(parameters=PARAMETERS)

    def setup(control: Any) -> None:
        control.offer_list = [offer]
        control.file_hook = hook

    rs.controls.setup = setup
    control = open_project(rs)
    rs.experiments.open(REF)
    until(lambda: rs.run.experiment.get("parameters"), what="the form")
    until(lambda: not rs.run.launching(), what="the last read")
    return control


def field(rs: RunSet, name: str) -> dict[str, Any]:
    return next(p for p in rs.run.experiment["parameters"] if p["name"] == name)


def pick(rs: RunSet, tmp_path: Path, text: str = "a\n", name: str = "t.csv") -> None:
    rs.run.chooseFile("table", str(write(tmp_path / name, text)))


def test_fields_hidden_before_a_file(run_set: RunSet) -> None:
    opened(run_set, None)
    assert {"mode", "skip"} <= set(run_set.run.hidden)
    assert "table" not in run_set.run.hidden
    assert field(run_set, "table")["fromFile"] and field(run_set, "mode")["fromFile"]
    assert "shown" not in field(run_set, "mode")


def test_reading_state_blocks_start(run_set: RunSet, tmp_path: Path) -> None:
    gate = threading.Event()
    opened(
        run_set,
        lambda request, file, new: (gate.wait(5), answer(request, mode={}, skip={}))[1],
    )
    pick(run_set, tmp_path)
    until(lambda: run_set.run.reading == "table", what="reading")
    assert not run_set.run.canStart and "mode" in run_set.run.hidden
    assert run_set.run.ownBlocker.get("code")  # so Add to runs queue waits too
    gate.set()
    until(lambda: run_set.run.canStart, what="Start on")
    assert run_set.run.reading == "" and not run_set.run.hidden


def test_reading_a_second_file_holds_the_queue_at_once(
    run_set: RunSet, tmp_path: Path
) -> None:
    gate = threading.Event()
    gate.set()
    opened(
        run_set,
        lambda request, file, new: (gate.wait(5), answer(request, mode={}, skip={}))[1],
    )
    pick(run_set, tmp_path)
    until(lambda: run_set.run.canStart, what="Start on")
    assert not run_set.run.ownBlocker.get("code")
    seen: list[str | None] = []  # the queue's blocker at the moment the reading is said
    run_set.run.readingChanged.connect(
        lambda: run_set.run.reading and seen.append(run_set.run.ownBlocker.get("code"))
    )
    gate.clear()
    pick(run_set, tmp_path, "b\n", "u.csv")
    until(lambda: seen, what="reading")
    gate.set()
    assert seen[0] is not None


def test_detected_values_applied_on_new(run_set: RunSet, tmp_path: Path) -> None:
    control = opened(
        run_set, lambda r, f, new: answer(r, mode={"value": "b"}, skip={"value": 2})
    )
    pick(run_set, tmp_path)
    until(lambda: run_set.run.values["skip"] == "2", what="the values")
    assert run_set.run.values["mode"] == "b"
    assert control.called("file_fields")[-1][1:] == ("table", True)


def test_own_choice_kept(run_set: RunSet, tmp_path: Path) -> None:
    control = opened(
        run_set, lambda r, f, new: answer(r, mode={"value": "b"}, skip={"value": 2})
    )
    pick(run_set, tmp_path)
    until(lambda: run_set.run.values.get("mode") == "b", what="detected")
    run_set.run.setValue("mode", "c")
    until(lambda: control.called("file_fields")[-1][2] is False, what="asked again")
    until(lambda: run_set.run.canStart, what="answered")
    assert run_set.run.values["mode"] == "c" and run_set.run.values["skip"] == "2"


def test_choices_follow_the_answer(run_set: RunSet, tmp_path: Path) -> None:
    def hook(request: Any, file: str, new: bool) -> FileFieldsResult:
        return answer(request, mode={"choices": ["u", "v"] if new else ["w"]}, skip={})

    opened(run_set, hook)
    pick(run_set, tmp_path)
    until(lambda: field(run_set, "mode")["choices"] == ["u", "v"], what="choices")
    assert field(run_set, "mode")["kind"] == "choice"
    run_set.run.setValue("skip", "1")
    until(lambda: field(run_set, "mode")["choices"] == ["w"], what="new choices")


def test_refusal_keeps_fields(run_set: RunSet, tmp_path: Path) -> None:
    def hook(request: Any, file: str, new: bool) -> FileFieldsResult:
        if new:
            return answer(request, mode={"choices": ["u"]}, skip={})
        return FileFieldsResult(
            problems=({"field": "table", "message": "no such column"},), request=request
        )

    opened(run_set, hook)
    pick(run_set, tmp_path)
    until(lambda: run_set.run.canStart and not run_set.run.hidden, what="read")
    run_set.run.setValue("skip", "9")
    until(lambda: run_set.run.problems.get("table"), what="the refusal")
    assert not run_set.run.canStart and not run_set.run.hidden
    assert field(run_set, "mode")["choices"] == ["u"]


def test_stale_answer_dropped(run_set: RunSet, tmp_path: Path) -> None:
    first = threading.Event()

    def hook(request: Any, file: str, new: bool) -> FileFieldsResult:
        old = request.values[file]["name"] == "one.csv"
        if old:
            first.wait(5)
        return answer(request, mode={"choices": ["old" if old else "new"]}, skip={})

    opened(run_set, hook)
    pick(run_set, tmp_path, name="one.csv")
    until(lambda: run_set.run.reading == "table", what="reading")
    pick(run_set, tmp_path, "b\n", "two.csv")
    until(lambda: field(run_set, "mode")["choices"] == ["new"], what="the latest")
    first.set()
    until(
        lambda: not run_set.run.launching("fields:" + REF + ":table"),
        what="the old one over",
    )
    assert field(run_set, "mode")["choices"] == ["new"]


def test_edit_after_a_refusal_keeps_the_users_values(
    run_set: RunSet, tmp_path: Path
) -> None:
    def hook(request: Any, file: str, new: bool) -> FileFieldsResult:
        if request.values[file]["name"] == "b.csv":
            return FileFieldsResult(
                problems=({"field": file, "message": "no"},), request=request
            )
        return answer(request, mode={"value": "d"}, skip={"value": 5})

    control = opened(run_set, hook)
    pick(run_set, tmp_path, name="a.csv")
    until(lambda: run_set.run.values.get("mode") == "d", what="read")
    run_set.run.setValue("mode", "mine")
    pick(run_set, tmp_path, "b\n", "b.csv")
    until(lambda: run_set.run.problems.get("table"), what="the refusal")
    run_set.run.setValue("skip", "7")
    until(
        lambda: control.called("file_fields")[-1][1:] == ("table", False), what="asked"
    )
    until(lambda: not run_set.run.launching(), what="over")
    assert run_set.run.values["mode"] == "mine" and run_set.run.values["skip"] == "7"


def test_problem_off_the_file_is_asked_again(run_set: RunSet, tmp_path: Path) -> None:
    def hook(request: Any, file: str, new: bool) -> FileFieldsResult:
        if request.values.get("other") in (
            None,
            0,
            "0",
        ):  # a problem of a field that is not the file's
            return FileFieldsResult(
                problems=({"field": "other", "message": "x"},), request=request
            )
        return answer(request, mode={"value": "b"}, skip={})

    control = opened(run_set, hook)
    pick(run_set, tmp_path)
    until(lambda: control.called("file_fields"), what="the first ask")
    until(lambda: not run_set.run.launching(), what="its answer")
    assert "mode" in run_set.run.hidden
    run_set.run.setValue("other", "3")
    until(lambda: run_set.run.values.get("mode") == "b", what="asked again, new")
    assert control.called("file_fields")[-1][1:] == ("table", True)
    assert not run_set.run.hidden


def test_start_and_add_wait_for_the_hook(queue_set: QueueSet, tmp_path: Path) -> None:
    gate = threading.Event()
    rs = queue_set.rs
    opened(
        rs,
        lambda request, file, new: (gate.wait(5), answer(request, mode={}, skip={}))[1],
    )
    until(lambda: queue_set.queue._hub.queue is not None, what="the queue")
    seen = collect_codes(queue_set.queue.refusedProblem)
    pick(rs, tmp_path)
    until(lambda: rs.run.files.get("table"), what="the file")  # no check yet
    assert rs.run.owed()
    said = collect_codes(rs.run.refusedProblem)
    rs.run.start()
    assert said == [("start", "checks-running")]
    queue_set.queue.add()
    assert seen == [("add", "checks-running")] and not queue_set.fake.calls
    gate.set()
    until(lambda: rs.run.canStart, what="Start on")
    assert not rs.run.owed()


def test_typing_does_not_multiply_the_ask(run_set: RunSet, tmp_path: Path) -> None:
    gate = threading.Event()
    control = opened(
        run_set,
        lambda request, file, new: (gate.wait(5), answer(request, mode={}, skip={}))[1],
    )
    pick(run_set, tmp_path)
    until(lambda: control.called("file_fields"), what="the ask")
    for text in "abc":
        run_set.run.setName(text)
        until(lambda: not run_set.run.launching("check"), what="the check")
    gate.set()
    until(lambda: run_set.run.canStart, what="answered")
    assert len(control.called("file_fields")) == 1


def test_first_good_answer_after_a_refusal_applies_the_detected_values(
    run_set: RunSet, tmp_path: Path
) -> None:
    def hook(request: Any, file: str, new: bool) -> FileFieldsResult:
        if request.values.get("other") in (None, 0, "0"):
            return FileFieldsResult(
                problems=({"field": file, "message": "no"},), request=request
            )
        return answer(request, mode={"value": "b"}, skip={})

    control = opened(run_set, hook)
    pick(run_set, tmp_path)
    until(lambda: run_set.run.problems.get("table"), what="the refusal")
    run_set.run.setValue("other", "3")
    until(lambda: run_set.run.values.get("mode") == "b", what="the detected value")
    assert control.called("file_fields")[-1][1:] == ("table", True)


def test_an_answer_to_an_older_request_is_not_taken(
    run_set: RunSet, tmp_path: Path
) -> None:
    opened(run_set, lambda request, file, new: answer(request, mode={}, skip={}))
    pick(run_set, tmp_path)
    until(lambda: run_set.run.files.get("table"), what="the file")
    until(lambda: not run_set.run.launching(), what="read")
    files = run_set.run._edit.files
    form, ref = run_set.run._edit.form, run_set.run._offer.ref
    form.answers.clear()
    form.keys["table"] = ("", "")
    old = (files._key(form, "table")[0], "an older request")
    files._hooked(ref, "table", old, True, answer(None, mode={}, skip={}))
    assert "table" not in form.answers and form.keys["table"] == ("", "")


def test_an_unread_file_holds_the_queue_while_a_run_goes(
    run_set: RunSet, tmp_path: Path
) -> None:
    gate = threading.Event()
    control = opened(
        run_set,
        lambda request, file, new: (gate.wait(5), answer(request, mode={}, skip={}))[1],
    )
    control.blockers = (Problem("run-active", {"experiment": ""}),)
    pick(run_set, tmp_path)
    until(lambda: run_set.run.blocker.get("code") == "run-active", what="the check")
    own = run_set.run.ownBlocker.get("code")
    gate.set()
    assert own == "checks-running"


def test_an_answer_dropped_under_a_run_does_not_leave_the_next_run_shut_off(
    run_set: RunSet, tmp_path: Path
) -> None:
    gate, answered = threading.Event(), threading.Event()

    def hook(request: Any, file: str, new: bool) -> FileFieldsResult:
        gate.wait(5)
        answered.set()
        return answer(request, mode={}, skip={})

    control = opened(run_set, hook)
    pick(run_set, tmp_path)
    until(
        lambda: run_set.run.ownBlocker.get("code") == "checks-running",
        what="the file unread",
    )
    control.show(busy=True, state="running", title="T", started=1.0, run="r1")
    until(lambda: run_set.run.locked, what="the form locked")
    gate.set()
    assert answered.wait(5)
    until(lambda: not run_set.run.ownBlocker, what="the queue button free")
    assert run_set.run.owed()  # still unread: nothing is queued from it
    run_set.run.setNext(True)  # the copy for the next run asks again
    until(lambda: not run_set.run.owed(), what="the file read")


def test_a_check_after_the_dropped_answer_does_not_shut_the_button_again(
    run_set: RunSet, tmp_path: Path
) -> None:
    gate = threading.Event()
    control = opened(
        run_set,
        lambda request, file, new: (gate.wait(5), answer(request, mode={}, skip={}))[1],
    )
    pick(run_set, tmp_path)
    until(lambda: not run_set.run.ownBlocker == {}, what="the file unread")
    control.show(busy=True, state="running", title="T", started=1.0, run="r1")
    until(lambda: run_set.run.locked, what="the form locked")
    gate.set()
    until(lambda: not run_set.run.ownBlocker, what="the answer dropped")
    real, checked = control.check, threading.Event()

    def check(request: Any) -> Any:
        checked.set()
        return real(request)

    control.check = check
    run_set.run._check.recheck()
    assert checked.wait(5)
    until(lambda: not run_set.run.launching(), what="its answer")
    assert run_set.run.ownBlocker.get("code") != "checks-running"
