"""Every door into a kept form: a value goes in only with the description it was written
under (R13, R23)."""

# ruff: noqa: F811  (the fixture imported from the keeps tests)

from dataclasses import replace
from pathlib import Path

import pytest
from core_support.copies import fresh  # noqa: F401
from core_support.envs import needs_uv
from nanoapp_core import copies, environments
from nanoapp_core.formcheck import Pick
from test_run_keeps_its_copy import app  # noqa: F401

from tests.bridges.test_bridges_form_keeps import (  # noqa: F401
    OTHER,
    REF,
    Page,
    page,
    source,
)
from tests.bridges_support import until
from tests.queue_support import QueueSet
from tests.run_support import collect_refusals

pytest_plugins = ("tests.bridges_support", "tests.run_support", "tests.queue_support")

pytestmark = [needs_uv, pytest.mark.usefixtures("fresh")]


HOOKED = """import pathlib, time
import thing
from nanoapp_sdk import File, FromFile, Heading, Param, experiment, kinds

GATE = pathlib.Path({gate!r})


def hook(form, new):
    (GATE.parent / "asked").touch()
    while not GATE.exists():
        time.sleep(0.02)
    return {{"level": FromFile(value={value!r} if new else None)}}


@experiment(name="Demo", columns={{"x": "V"}})
def demo(
    run,
    source: kinds.SourceMeter,
    table: File = Param(
        suffixes=(".csv",), heading=Heading("Table", from_file=("table", hook))
    ),
    level: float = Param(0.0, unit={unit!r}, heading="Table"),
):
    run.emit(x=level)


@experiment(name="Other", columns={{"x": "V"}})
def other(run, source: kinds.SourceMeter, gain: float = Param(1.0, unit="V")):
    run.emit(x=gain)
"""


def test_old_hook_value_never_lands_in_a_field_of_another_unit(
    page: Page, tmp_path: Path
) -> None:
    gate = tmp_path / "gate"
    text = HOOKED.format(gate=str(gate), value=500.0, unit="mV")
    page.save(text)
    until(
        lambda: any(p["name"] == "level" for p in page.run.experiment["parameters"]),
        what="form",
    )
    table = tmp_path / "t.csv"
    table.write_text("1\n")
    page.run.chooseFile("table", str(table))
    until((tmp_path / "asked").exists, timeout=60, what="the old hook asked")

    # the author changes the unit (and the hook's number with it): 500 mV is 0.5 V
    page.save(HOOKED.format(gate=str(gate), value=0.5, unit="V"))
    assert page.run.values["level"] == "0"
    gate.touch()

    until(lambda: page.run.values["level"] != "0", timeout=60, what="a hook answer")
    page.startable()
    assert page.run.values["level"] != "500", (
        "500 (typed by the old hook as mV) now reads V"
    )


def test_dropped_channel_of_a_renamed_role_does_not_stick(page: Page) -> None:
    asked = page.run.present_request()
    gone = replace(asked, roles={"source": Pick("smu9:a", {}, None)})
    assert page.run.fill_form(gone) is None
    until(lambda: page.run.problems.get("source"), what="not on the instruments")
    page.save(
        source().replace(
            "source: kinds.SourceMeter, start", "meter: kinds.SourceMeter, start"
        )
    )
    until(lambda: page.run.experiment["roles"][0]["name"] == "meter", what="renamed")
    assert "source" not in page.run.picks
    page.run.addPick("meter", "smu1:a")
    page.startable()


BARE = """import thing
from nanoapp_sdk import Param, experiment


@experiment(name="Demo", columns={"x": "V"})
def demo(run, start: float = Param(1.0, unit="V")):
    run.emit(x=1.0)


@experiment(name="Other", columns={"x": "V"})
def other(run, gain: float = Param(1.0, unit="V")):
    run.emit(x=gain)
"""


def test_gone_experiment_without_roles_across_a_reopen(page: Page) -> None:
    page.save(BARE)
    page.open(OTHER)
    page.startable()
    instruments = page.rs.base.instruments
    control = instruments.hub.control
    instruments.reload()
    until(lambda: instruments.hub.control is None, what="the instruments closing")
    page.author.entries = ["exp:demo"]
    page.author.save({"exp.py": BARE.split('@experiment(name="Other"')[0]})
    until(
        lambda: instruments.hub.control not in (None, control),
        timeout=60,
        what="a new control",
    )
    until(
        lambda: page.rs.experiments.offers and not page.rs.experiments.loading,
        timeout=60,
        what="offers",
    )
    assert page.rs.experiments.offer(OTHER) is None
    until(lambda: not page.run.experiment, timeout=60, what="the form closed")


# A plugin that is not copied (git, shipped): a past run of its older version.

GATE = """import thing
from nanoapp_sdk import Param, Role, Settings, experiment, kinds


class Gate(Settings):
    level: float = Param({default}, unit={unit!r})


@experiment(name="Demo", columns={{"x": "V"}})
def demo(
    run,
    source: kinds.SourceMeter = Role(each=Gate),
    start: float = Param({default}, unit={unit!r}),
):
    run.emit(x=1.0)


@experiment(name="Other", columns={{"x": "V"}})
def other(run, source: kinds.SourceMeter, gain: float = Param(1.0, unit="V")):
    run.emit(x=gain)
"""


def plain(page: Page, text: str, reload: bool = True) -> None:
    """The plugin folder as a Git clone has it: generated, locked, not copied."""
    author = page.author
    shown = author.save({"exp.py": text})
    assert shown.problem is None, shown.problem
    copies.forget(author.home)
    for name in ("pyproject.toml", "uv.lock"):
        found = shown.copy.folder / name
        if found.is_file():
            (author.home / name).write_bytes(found.read_bytes())
    environments.ensure("plug", author.home)
    if not reload:
        return
    page.rs.experiments.reload()

    def read() -> bool:
        offer = page.rs.experiments.offer(REF)
        return (
            offer is not None
            and offer.copy is None
            and offer.problem is None
            and offer.parameters
            and offer.parameters[0].unit == ("mV" if "unit='mV'" in text else "V")
        )

    until(read, timeout=60, what="the plain plugin read")


def test_past_run_setting_of_an_older_version_is_not_read_in_another_unit(
    page: Page,
) -> None:
    plain(page, GATE.format(default=100.0, unit="mV"))
    until(
        lambda: page.run.experiment["roles"][0]["settings"], what="the role's settings"
    )
    page.run.setValue("start", "500")
    page.run.setPickSetting("source", 0, "level", "500")
    page.run.setSample("of the old run")
    page.startable()
    ran = []
    page.rs.base.instruments.hub.control.on_ended(ran.append)
    page.run.start()
    until(lambda: ran, timeout=60, what="the run")
    folder = ran[0].folder
    until(lambda: page.run.canStart, timeout=60, what="free again")

    # the plugin is updated: the same names, now in volts
    plain(page, GATE.format(default=0.1, unit="V"))
    until(
        lambda: page.run.experiment["roles"][0]["settings"][0]["unit"] == "V",
        what="the form in V",
    )
    assert page.run.values == {"start": "0.1"}
    page.run.setSample("now")
    page.rs.runs.useParameters(str(folder))
    until(lambda: page.run.sample == "of the old run", timeout=10, what="filled")
    page.startable()
    request = page.run.present_request()
    assert request.values["start"] != "500", "the parameter"
    assert str(request.roles["source"].settings["level"]) not in ("500", "500.0"), (
        "a setting recorded as 500 mV now runs as 500 V"
    )


def test_use_these_parameters_on_a_real_record(page: Page) -> None:
    page.run.setValue("start", "5")
    page.run.setSample("kept")
    page.startable()
    ran = []
    page.rs.base.instruments.hub.control.on_ended(ran.append)
    page.run.start()
    until(lambda: ran, timeout=60, what="the run")
    page.run.setValue("start", "2")
    page.run.setSample("now")
    seen = collect_refusals(page.run.refusedProblem)
    page.rs.runs.useParameters(str(ran[0].folder))
    try:
        until(lambda: page.run.values["start"] == "5", timeout=10, what="filled")
    except AssertionError:
        raise AssertionError(f"not filled: {seen} {page.run.values}") from None


def test_form_fields_belong_to_the_copy_the_request_carries(page: Page) -> None:
    gate_mv = GATE.format(default=100.0, unit="mV")
    gate_v = GATE.format(default=100.0, unit="V")
    page.save(gate_mv)
    until(lambda: page.run.experiment["roles"][0]["settings"], what="settings")
    control = page.rs.base.instruments.hub.control
    real, done = control.spec, []

    def spec(ref: str):
        if not done:  # the next save is shown between the offers and their specs
            done.append(page.author.save({"exp.py": gate_v}))
        return real(ref)

    control.spec = spec
    # an earlier save, only its body differs: the read that the race runs in
    page.author.save({"exp.py": gate_mv.replace("run.emit(x=1.0)", "run.emit(x=2.0)")})
    seen = []

    def look() -> None:
        from nanoapp.bridges.run.fields import copy_spec

        request = page.run.present_request()
        if request is None or not page.run.experiment["roles"][0]["settings"]:
            return
        shown = page.run.experiment["roles"][0]["settings"][0]["unit"]
        ran = copy_spec(request.copy, REF).roles[0].settings[0].unit
        seen.append((shown, ran))

    page.rs.experiments.offersChanged.connect(look)
    page.rs.experiments.reload()
    until(lambda: len(seen) >= 1, timeout=60, what="the offers")
    assert all(shown == ran for shown, ran in seen), seen


def test_a_typed_member_outlives_a_save_that_asks_the_hook_again(
    page: Page, tmp_path: Path
) -> None:
    gate = tmp_path / "gate"
    gate.touch()
    text = HOOKED.format(gate=str(gate), value=500.0, unit="mV")
    page.save(text)
    until(lambda: page.run.experiment["parameters"][-1]["name"] == "level", what="form")
    table = tmp_path / "t.csv"
    table.write_text("1\n")
    page.run.chooseFile("table", str(table))
    until(lambda: page.run.values["level"] == "500", timeout=60, what="the hook")
    page.startable()
    page.run.setValue("level", "7")
    (tmp_path / "asked").unlink()
    page.save(text.replace("run.emit(x=level)", "run.emit(x=2 * level)"))
    until((tmp_path / "asked").exists, timeout=60, what="asked again")
    page.startable()
    assert page.run.values["level"] == "7"


def test_the_page_of_a_going_run_is_kept_while_its_next_run_copy_is_open(
    page: Page,
) -> None:
    slow = BARE.replace("run.emit(x=1.0)", "run.emit(x=1.0)\n    run.sleep(30)")
    page.author.entries = ["exp:demo"]
    page.save(slow)
    page.startable()
    ran = []
    page.rs.base.instruments.hub.control.on_ended(ran.append)
    page.run.start()
    until(lambda: page.run.view["state"] == "running", timeout=60, what="running")
    page.run.setNext(True)
    page.author.entries = ["exp:gone"]
    page.author.save({"exp.py": slow.replace("def demo(", "def gone(")})
    page.rs.experiments.reload()
    until(lambda: page.rs.experiments.offer(REF) is None, timeout=60, what="gone")
    assert page.run.experiment, "the page of a going run keeps its Stop"
    page.run.stop()
    until(lambda: ran, timeout=60, what="the run's end")


MV = GATE.format(default=100.0, unit="mV")
V = GATE.format(default=0.1, unit="V")


def setting(page: Page) -> object:
    return page.run.present_request().roles["source"].settings["level"]


@pytest.mark.parametrize("away", [False, True])
def test_role_setting_unit_change(page: Page, away: bool) -> None:
    page.save(MV)
    until(lambda: page.run.experiment["roles"][0]["settings"], what="settings")
    page.run.setPickSetting("source", 0, "level", "500")
    page.run.setValue("start", "500")
    if away:
        page.open(OTHER)
    page.save(V)
    if away:
        page.open()
    assert float(setting(page)) == 0.1
    assert page.run.values == {"start": "0.1"}


def test_role_setting_edit_from_queue(page: Page, real_queue_set: QueueSet) -> None:
    queue = real_queue_set.queue
    page.save(MV)
    until(lambda: page.run.experiment["roles"][0]["settings"], what="settings")
    page.run.setPickSetting("source", 0, "level", "500")
    page.run.setValue("start", "500")
    page.startable()
    queue.add()
    until(lambda: queue.waiting == 1, what="waiting")
    page.save(V)
    queue.edit(queue.entries[0]["id"])
    assert float(setting(page)) == 0.1
    assert page.run.values == {"start": "0.1"}


def test_queue_row_keeps_the_runs_words(page: Page, real_queue_set: QueueSet) -> None:
    queue = real_queue_set.queue
    page.save(source('start: float = Param(1.0, unit="V", label="Old start")'))
    page.startable()
    page.run.setValue("start", "5")
    page.startable()
    queue.add()
    until(lambda: queue.waiting == 1, what="waiting")
    page.run.setValue("start", "6")
    page.startable()
    queue.add()
    until(lambda: queue.waiting == 2, what="waiting")
    before = queue.entries[1]
    assert before["edited"] is False
    page.save(source('begin: float = Param(1.0, unit="mV", label="New begin")'))
    until(lambda: queue.entries[1]["edited"], what="edited")
    after = queue.entries[1]
    assert before["differs"] and before["differs"] == after["differs"]
    assert queue.sharedTargets([e["id"] for e in queue.entries]) == [
        {"target": "start", "label": "Old start", "unit": "V"}
    ]


def test_broken_save_add_series_and_the_waiting_run(
    page: Page, real_queue_set: QueueSet
) -> None:
    queue = real_queue_set.queue
    page.save(source())
    page.startable()
    queue.add()
    until(lambda: queue.waiting == 1, what="waiting")
    page.save(source() + "(\n")
    until(lambda: not page.run.canStart, what="off")
    seen = collect_refusals(queue.refusedProblem)
    queue.add()
    queue.addSeries("start", "1,2", False, None)
    assert [code for _, code, _ in seen] == ["plugin-mistake"] * 2, seen
    assert queue.waiting == 1
    ran = []
    page.rs.base.instruments.hub.control.on_ended(ran.append)
    queue.run()
    until(lambda: ran, timeout=60, what="the waiting run")
    assert ran[0].points == 1 and ran[0].error is None
    page.save(source())
    page.startable()
    queue.add()
    until(lambda: queue.waiting == 1, what="added again")


def test_the_copy_goes_back_whole_and_the_notes_of_the_run_stay(page: Page) -> None:
    slow = BARE.replace("run.emit(x=1.0)", "run.emit(x=1.0)\n    run.sleep(30)")
    page.save(slow)
    page.run.setValue("start", "5")
    page.startable()
    ran = []
    page.rs.base.instruments.hub.control.on_ended(ran.append)
    page.run.start()
    until(lambda: page.run.view["state"] == "running", timeout=60, what="running")
    page.run.setNext(True)
    assert page.run.nextWas == {"start": "5"}
    page.run.setValue("start", "8")
    page.run.setNext(True)  # the sheet over the page's copy keeps the first
    page.run.setNotes("seen while it ran")
    page.run.setNext(False)
    assert page.run.values == {"start": "5"} and page.run.nextWas == {}
    assert page.run.notes == "seen while it ran"
    page.run.stop()
    until(lambda: ran, timeout=60, what="the run's end")


def test_a_queued_run_of_a_plain_plugin_keeps_its_units(
    page: Page, real_queue_set: QueueSet
) -> None:
    """No copy (a Git clone, changed by hand): the row, its series and Edit read the numbers
    under what they were typed under."""

    def shown(unit: str) -> None:
        roles = lambda: page.run.experiment["roles"][0]["settings"]  # noqa: E731
        until(lambda: roles() and roles()[0]["unit"] == unit, timeout=60, what=unit)

    queue = real_queue_set.queue
    plain(page, MV)
    shown("mV")
    page.run.setValue("start", "500")
    page.run.setPickSetting("source", 0, "level", "500")
    page.startable()
    queue.add()
    until(lambda: queue.waiting == 1, what="waiting")
    assert page.run.present_request().copy is None
    plain(page, V)
    shown("V")
    entry = queue.entries[0]["id"]
    assert [(t["target"], t["unit"]) for t in queue.sharedTargets([entry])] == [
        ("start", "mV")
    ]
    queue.edit(entry)
    assert (page.run.values, float(setting(page))) == ({"start": "0.1"}, 0.1)


def test_a_copy_closed_after_its_experiment_left_keeps_the_units(
    page: Page, real_queue_set: QueueSet
) -> None:
    slow = MV.replace("run.emit(x=1.0)", "run.emit(x=1.0)\n    run.sleep(30)")
    volt = slow.replace("unit='mV'", "unit='V'").replace("100.0", "0.1")
    page.save(slow)
    until(lambda: page.run.experiment["roles"][0]["settings"], what="settings")
    page.run.setValue("start", "500")
    page.startable()
    ran = []
    page.rs.base.instruments.hub.control.on_ended(ran.append)
    page.run.start()
    until(lambda: page.run.view["state"] == "running", timeout=60, what="running")
    page.run.setNext(True)
    page.save(volt)
    page.author.entries = ["exp:gone"]
    page.author.save({"exp.py": volt.replace("def demo(", "def gone(")})
    page.rs.experiments.reload()
    until(lambda: page.rs.experiments.offer(REF) is None, timeout=60, what="gone")
    page.run.setNext(False)
    assert page.run.values == {"start": "0.1"}
    seen = collect_refusals(real_queue_set.queue.refusedProblem)
    real_queue_set.queue.add()
    assert [code for _, code, _ in seen] == ["experiment-gone"]
    page.run.stop()
    until(lambda: ran, timeout=60, what="the run's end")


def test_a_role_of_another_kind_starts_its_picks_again(page: Page) -> None:
    page.run.setPickAtEnd("source", 0, "keep")
    page.save(source(role="kinds.TemperatureController"))
    assert page.run.picks["source"][0]["atEnd"] is None


def test_choices_of_the_old_code_go_until_the_new_hook_answers(
    page: Page, tmp_path: Path
) -> None:
    def text(gate: Path) -> str:
        hooked = HOOKED.format(gate=str(gate), value=1.0, unit="V")
        return hooked.replace("value=1.0 if new else None", "choices=[1.0, 2.0]")

    def level() -> str:
        return next(
            p["kind"] for p in page.run.experiment["parameters"] if p["name"] == "level"
        )

    (tmp_path / "old").touch()
    page.save(text(tmp_path / "old"))
    (tmp_path / "t.csv").write_text("1\n")
    page.run.chooseFile("table", str(tmp_path / "t.csv"))
    until(lambda: level() == "choice", timeout=60, what="the file's choices")
    page.save(text(tmp_path / "new"))  # its hook waits for the gate
    assert level() == "number"
    (tmp_path / "new").touch()
    until(lambda: level() == "choice", timeout=60, what="the new choices")


@pytest.mark.parametrize("how", ["start", "add"])
def test_a_plain_plugin_edited_behind_an_open_form_is_read_before_a_run(
    page: Page, real_queue_set: QueueSet, how: str
) -> None:
    """Nobody watches that folder: the form still shows mV when Start or Add is pressed."""
    plain(page, GATE.format(default=100.0, unit="mV"))
    until(lambda: page.run.experiment["parameters"][0]["unit"] == "mV", what="mV")
    page.run.setValue("start", "500")
    page.startable()
    plain(page, GATE.format(default=0.1, unit="V"), reload=False)
    queue, refused = real_queue_set.queue, collect_refusals(page.run.refusedProblem)
    if how == "start":
        page.run.start()
        until(lambda: refused, timeout=60, what="the refusal")
        assert refused[0][:2] == ("start", "plugin-reading")
    else:
        queue.add()
        until(lambda: queue.waiting == 1, what="waiting")
        queue.run()
        until(lambda: queue.held, timeout=60, what="the queue held")
        assert queue.waiting == 1 and "entry-changed" in str(queue.held), queue.held
        page.run.setValue("start", "501")  # any check of the form finds out
    until(lambda: page.run.values["start"] == "0.1", timeout=60, what="the form in V")
    page.startable()


def test_a_list_read_while_the_plugin_was_half_written_does_not_stick(
    page: Page,
) -> None:
    plain(page, GATE.format(default=100.0, unit="mV"))
    until(lambda: page.run.experiment["parameters"][0]["unit"] == "mV", what="mV")
    page.startable()
    file = page.author.home / "pyproject.toml"
    file.write_text(file.read_text().partition("# >>> nanoapp")[0])  # half an edit
    page.rs.experiments.reload()
    until(lambda: page.run.blocker.get("code") == "not-generated", timeout=60)
    plain(page, GATE.format(default=0.1, unit="V"), reload=False)  # the other half
    page.run.setValue("start", "501")  # any check of the form finds out
    until(lambda: page.run.values["start"] == "0.1", timeout=60, what="the form in V")
    page.startable()
