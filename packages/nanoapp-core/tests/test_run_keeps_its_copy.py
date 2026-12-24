"""A run keeps the copy the form showed (M10 R15, R18, R20, R23): real uv, offline, real
workers, a file source meter; every wait is for an event."""

import dataclasses
import json
import shutil
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from nanoapp_core import copies, plugins, reading
from nanoapp_core.copies import Copies, Shown
from nanoapp_core.errors import RunRefused
from nanoapp_core.formcheck import Pick
from nanoapp_core.reading import read
from nanoapp_core.runcontrol import Request, RunControl
from nanoapp_core.runner import RunSettings, SaveTo
from nanoapp_core.runqueue import RunQueue
from nanoapp_core.table import read_points

from core_support import live as support
from core_support.copies import fresh, write  # noqa: F401
from core_support.envs import make_thing, needs_uv
from core_support.runcontrol_rig import FakeAwake, Watch
from core_support.saving import USER

pytestmark = [needs_uv, pytest.mark.usefixtures("fresh")]

SDK = Path(__file__).resolve().parents[2] / "nanoapp-sdk"
METER = support.PLUGINS / "file-source-meter"
DRIVER = METER / "file_source_meter.py"
REF = "plug:exp:demo"
WAIT = 60.0


def code(offset=10, line="first", role="source", extra="", unit="V", hooks="") -> str:
    shown = "" if "layout=" in hooks else ', columns={"x": "V", "dep": "V"}'
    return f"""import thing
from nanoapp_sdk import Layout, Param, experiment, kinds


def lines(form):
    return ["{line}"]


@experiment(name="Demo {line}"{shown}, confirm=lines{hooks})
def demo(run, {role}: kinds.SourceMeter, start: float = Param(1.0, unit="{unit}"){extra}):
    run.emit(x=start + {offset}, dep=float(thing.VERSION))
"""


def project(thing: Path, entries=("exp:demo",)) -> str:
    return (
        '[project]\nname = "plug"\nversion = "0.1.0"\nrequires-python = ">=3.11"\n'
        'dependencies = ["nanoapp-sdk", "thing"]\n\n[tool.uv]\npackage = false\n\n'
        f"[tool.uv.sources]\nnanoapp-sdk = {{ path = '{SDK.as_posix()}', editable = true }}\n"
        f"thing = {{ path = '{thing.as_posix()}' }}\n\n"
        f"[tool.nanoapp]\nentries = {json.dumps(list(entries))}\n"
    )


class Author:
    """An author's plugin folder and the app that reads it."""

    def __init__(self, tmp_path, app, driver=False):
        self.app, self.tmp = app, tmp_path
        self.home = (tmp_path / "mine" / "plug").resolve()
        self.entries = ["exp:demo"]
        files = {}
        if driver:
            self.entries.append("meter:FileSourceMeter")
            files["meter.py"] = DRIVER.read_text(encoding="utf-8")
        self.thing = make_thing(tmp_path, "thing", "1.0")
        self.save({**files, "exp.py": code()})

    def save(self, files=(), thing=None) -> Shown:
        """Write, read and show, as the watcher does."""
        self.thing = thing or self.thing
        text = project(self.thing, self.entries)
        write(self.home, {"pyproject.toml": text, **dict(files)})
        shown = read(self.app, self.home, python=support.ENV["python"], offline=True)
        copies.show(self.home, shown)
        return shown


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setattr(reading, "_outcomes", {})
    made = Copies(tmp_path / "data")
    yield made
    made.close()


class Station:
    """Live instruments opened on what is shown now, and a run control over them."""

    def __init__(
        self, make_rig, tmp_path, *folders, driver="file-source-meter", meter_at=METER
    ):
        meter = support.instrument(tmp_path, "m")
        self.rig = make_rig(
            instruments=[dataclasses.replace(meter, driver=driver)],
            roles=support.project(gate=("m:a", support.FULL)),
            waits=support.Waits("real"),
            plugins_=plugins.find([meter_at, *folders]),
        ).open()
        self.rig.connected("m")
        self.ended, self.cond = [], threading.Condition()
        self.rc = RunControl(
            self.rig.live,
            list(folders),
            save=lambda request: SaveTo(
                tmp_path / "data" / "P", user=USER, project_name="P"
            ),
            exports=lambda: [],
            keep_awake=FakeAwake([]),
            sleep_watch=Watch(),
            settings=RunSettings(env=support.ENV),
        )
        self.rc.on_ended(self._note)

    def _note(self, result):
        with self.cond:
            self.ended.append(result)
            self.cond.notify_all()

    def results(self, count):
        with self.cond:
            assert self.cond.wait_for(lambda: len(self.ended) >= count, WAIT)
        return self.ended[:count]

    def run(self, request):
        self.rc.start(request)
        return self.rc.wait(WAIT)

    def offer(self, ref=REF):
        (found,) = [o for o in self.rc.offers() if o.ref == ref]
        return found


@pytest.fixture
def queued():
    """A queue over a station's run control, closed at the end."""
    made = []

    def build(station):
        made.append(RunQueue(station.rc, keep_awake=FakeAwake([])))
        return made[-1]

    yield build
    for queue in made:
        queue.close()


@pytest.fixture
def station(make_rig, tmp_path):
    made = []

    def build(*folders, **more):
        made.append(Station(make_rig, tmp_path, *folders, **more))
        return made[-1]

    yield build
    for one in made:
        one.rc.close()


def request(offer, role="source", **values) -> Request:
    return Request(offer.ref, values, roles={role: Pick("m:a")}, copy=offer.copy)


def record(result) -> dict:
    return json.loads((result.folder / "run.json").read_text(encoding="utf-8"))


def row(result) -> tuple[float, float]:
    ((x, dep),) = zip(
        *(read_points(result.folder).to_pydict()[n] for n in ("x", "dep"))
    )
    return x, dep


def test_queued_runs_use_the_old_code_and_packages(app, station, queued, tmp_path):
    author = Author(tmp_path, app)
    b = station(tmp_path / "mine")
    old = b.offer()
    queue = queued(b)
    entries = [queue.add(request(old)), queue.add(request(old, start=2))]
    assert [e.confirmation for e in entries] == [("first",), ("first",)]
    # the loop, the summary, a parameter and a dependency
    author.save(
        {"exp.py": code(20, "second", extra=', stop: float = Param(2.0, unit="V")')},
        thing=make_thing(tmp_path, "thing", "2.0"),
    )
    new = b.offer()
    assert new.copy != old.copy
    assert [p.name for p in new.parameters] == ["start", "stop"]
    queue.run()
    first, second = b.results(2)
    assert queue.view().held is None
    assert [row(first), row(second)] == [(11.0, 1.0), (12.0, 1.0)]
    assert record(first)["made_by"]["code"] == copies.copy_of(old.copy).code
    assert record(second)["made_by"]["code"] == copies.copy_of(old.copy).code
    assert row(b.run(request(new))) == (21.0, 2.0)


def test_reading_between_check_and_start(app, station, tmp_path, monkeypatch):
    author = Author(tmp_path, app)
    b = station(tmp_path / "mine")
    old = b.offer()
    channels, real = b.rig.live.channels, b.rig.live.channels.bind_scope

    def saved_now(*args):  # the check is over, nothing is lent yet
        author.save({"exp.py": code(20, "second")})
        real(*args)

    monkeypatch.setattr(channels, "bind_scope", saved_now)
    result = b.run(request(old))
    assert row(result)[0] == 11.0
    assert record(result)["made_by"]["code"] == copies.copy_of(old.copy).code


def test_no_look_in_the_folders_once_requested(
    app, station, queued, tmp_path, monkeypatch
):
    author = Author(tmp_path, app)
    b = station(tmp_path / "mine")
    asked = request(b.offer())
    author.save({"exp.py": code(20, "second")})

    def forbidden(*args, **kwargs):
        raise AssertionError("looked the plugin up in the folders")

    monkeypatch.setattr(plugins, "find", forbidden)
    assert b.rc.check(asked)[1:] == ({}, ())
    kept = {"source": Pick("m:a", at_end="keep")}  # its driver is asked too
    assert b.rc.check(dataclasses.replace(asked, roles=kept))[1:] == ({}, ())
    assert b.rc.form(asked).ok
    assert b.rc.confirm(asked).lines == ("first",)
    assert b.rc.plan(asked).error is None
    assert b.rc.spec(REF, asked.copy).name == "Demo first"
    assert "demo-first" in b.rc.folder_name(asked)
    queue = queued(b)
    entry = queue.add(asked)
    assert entry.title == "Demo first"
    assert queue.view().entries[0].title == "Demo first"
    queue.run()
    assert row(b.results(1)[0])[0] == 11.0


def test_confirm_and_plan_ask_the_pinned_copy(app, station, tmp_path):
    author = Author(tmp_path, app)
    planned = ', plan=lambda form: {{"source": [{}]}}'
    author.save({"exp.py": code(hooks=planned.format(1.0))})
    b = station(tmp_path / "mine")
    old = b.offer()
    assert b.rc.confirm(request(old)).lines == ("first",)
    author.save({"exp.py": code(20, "second", hooks=planned.format(2.0))})
    new = b.offer()
    for offer, line in ((new, "second"), (old, "first"), (new, "second")):
        assert b.rc.confirm(request(offer)).lines == (line,)
        level = 1.0 if offer is old else 2.0
        assert b.rc.plan(request(offer)).levels == {"source": (level,)}
        assert b.rc.form(request(offer)).ok
    # the queue asks about the old copy while a form asks about the new one
    with ThreadPoolExecutor(4) as pool:
        asked = pool.map(lambda o: b.rc.confirm(request(o)).lines, [old, new] * 4)
        assert list(asked) == [("first",), ("second",)] * 4


def test_queue_runs_while_the_newest_save_is_broken(app, station, queued, tmp_path):
    author = Author(tmp_path, app)
    b = station(tmp_path / "mine")
    old = b.offer()
    queue = queued(b)
    queue.add(request(old))
    shown = author.save({"exp.py": "def ("})
    broken = b.offer()
    assert shown.problem is not None and shown.problem in broken.blockers
    assert broken.copy == old.copy and broken.parameters == old.parameters
    (found,) = plugins.find([tmp_path / "mine"])
    assert found.newer == shown.problem and found.problem is None
    # the manifest file itself broken: the plugin stays listed
    write(author.home, {"pyproject.toml": "[tool"})
    assert b.offer().copy == old.copy
    queue.run()
    assert row(b.results(1)[0])[0] == 11.0


def test_not_read_yet(app, tmp_path):
    author = Author(tmp_path, app)
    copies.forget(author.home)
    copies.only_copies(lambda home: home == author.home)
    (found,) = plugins.find([tmp_path / "mine"])
    assert found.problem.code == "plugin-reading" and found.entries == ()


def test_renamed_role_runs_from_the_old_copy(app, station, queued, tmp_path):
    author = Author(tmp_path, app)
    b = station(tmp_path / "mine")
    queue = queued(b)
    queue.add(request(b.offer()))
    author.save({"exp.py": code(20, "second", role="smu")})
    new = b.offer()
    decls = b.rc.spec(REF, new.copy).roles
    b.rig.live.channels.bind_scope(REF, {"smu": "m:a"}, decls)  # the new form's page
    queue.add(request(new, role="smu"))
    queue.run()
    assert [row(result)[0] for result in b.results(2)] == [11.0, 21.0]
    assert queue.view().held is None


def test_close_finds_the_worker_another_copy_waits_for(app, station, tmp_path):
    author = Author(tmp_path, app)
    b = station(tmp_path / "mine")
    old = b.offer()
    b.rc.confirm(request(old))
    forms = b.rc._forms
    ((pid,), (slot,)) = forms.pids(), forms._slots.values()
    author.save({"exp.py": code(20, "second")})
    new, lock, reached = b.offer(), slot.held.lock, threading.Event()

    class Watched:
        def __enter__(self):
            reached.set()
            lock.acquire()

        def __exit__(self, *exc):
            lock.release()

    with lock:  # a call on the old copy is in flight
        slot.held.lock = Watched()
        asking = threading.Thread(target=b.rc.confirm, args=(request(new),))
        asking.start()
        assert reached.wait(WAIT)
        assert forms.pids() == [pid]
        forms.close()
    asking.join(WAIT)
    assert not asking.is_alive() and forms.pids() == []


def test_a_plugin_made_after_the_instruments_opened(app, station, tmp_path):
    (tmp_path / "mine").mkdir()
    b = station(tmp_path / "mine")
    Author(tmp_path, app)
    assert row(b.run(request(b.offer())))[0] == 11.0


@pytest.mark.parametrize("had, has", [(True, True), (True, False), (False, True)])
def test_driver_plugin_from_another_opening_refused(app, station, tmp_path, had, has):
    author = Author(tmp_path, app, driver=had)
    b = station(tmp_path / "mine", driver="plug" if had else "file-source-meter")
    old = b.offer()
    if has and not had:
        shutil.copy(DRIVER, author.home / "meter.py")
    author.entries = ["exp:demo", "meter:FileSourceMeter"][: 2 if has else 1]
    author.save({"exp.py": code(20, "second")})
    new = b.offer()
    assert new.copy != old.copy
    assert "plugin-reading" in [p.code for p in b.rc.check(request(new))[2]]
    if had:  # what the instruments were opened with still runs
        assert row(b.run(request(old)))[0] == 11.0


def test_record_names_code_and_drivers(app, station, tmp_path):
    author = Author(tmp_path, app, driver=True)
    b = station(tmp_path / "mine", driver="plug")
    first = record(b.run(request(b.offer())))
    author.save({"exp.py": code(20, "second")})
    b.rc.close()
    b.rig.close()
    again = station(tmp_path / "mine", driver="plug")
    second = record(again.run(request(again.offer())))
    codes = []
    for found in (first, second):
        (meter,) = found["source"]["bench"]["instruments"]
        assert meter["code"] == found["made_by"]["code"]
        assert meter["version"] == found["made_by"]["version"] == "0.1.0"
        codes.append(meter["code"])
    assert codes[0] != codes[1]


def plain(tmp_path, copy) -> Path:
    """The plugin of `copy` as one that is not copied: installed, or from Git."""
    other = tmp_path / "plain" / "plug"
    shutil.copytree(copy, other)
    reading.environments.ensure("plug", other, offline=True)
    return other


def edited(folder, file, old, new):
    text = (folder / file).read_text(encoding="utf-8")
    assert old in text
    (folder / file).write_text(text.replace(old, new), encoding="utf-8")


def test_plugins_without_copies_unchanged(app, station, tmp_path):
    author = Author(tmp_path, app)
    plain(tmp_path, copies.shown(author.home).copy.folder)
    copies.forget(author.home)
    b = station(tmp_path / "plain")
    offer = b.offer()
    assert offer.copy is None
    result = record(b.run(request(offer)))
    assert "code" not in result["made_by"]
    (meter,) = result["source"]["bench"]["instruments"]
    assert "code" not in meter


def test_record_names_an_updated_driver_that_is_not_copied(app, station, tmp_path):
    Author(tmp_path, app)
    skip = shutil.ignore_patterns(".venv", "__pycache__")
    meter = Path(shutil.copytree(METER, tmp_path / "git" / "meter", ignore=skip))
    for file in ("pyproject.toml", "uv.lock"):
        edited(meter, file, "../../../../nanoapp-sdk", SDK.as_posix())
    reading.environments.ensure("file-source-meter", meter, offline=True)
    b = station(tmp_path / "mine", meter_at=meter)
    # not connected, it is not in use: its plugin can be updated
    b.rig.live.connections.disconnect("m")
    b.rig.wait_until(lambda v: v.instruments[0].state == "not connected")
    for file in ("pyproject.toml", "uv.lock"):
        edited(meter, file, 'version = "0.1.0"', 'version = "0.2.0"')
    edited(meter, DRIVER.name, 'f"File source meter', 'f"New source meter')
    b.rig.live.connections.connect("m")
    b.rig.connected("m")
    (row,) = record(b.run(request(b.offer())))["source"]["bench"]["instruments"]
    assert row["identity"].startswith("New source meter")
    assert row["version"] == "0.2.0"


def test_another_plugin_of_the_drivers_name_refused(app, station, tmp_path):
    author = Author(tmp_path, app, driver=True)
    b = station(tmp_path / "mine", tmp_path / "plain", driver="plug")
    plain(tmp_path, b.offer().copy)
    shutil.rmtree(author.home)
    copies.forget(author.home)
    offer = b.offer()
    assert offer.copy is None
    assert "plugin-reading" in [p.code for p in b.rc.check(request(offer))[2]]


def test_driver_row_of_another_plugin_has_no_code(app, station, tmp_path):
    Author(tmp_path, app)
    b = station(tmp_path / "mine")
    found = record(b.run(request(b.offer())))
    (meter,) = found["source"]["bench"]["instruments"]
    assert "code" in found["made_by"] and "code" not in meter


def test_no_series_over_a_field_of_two_units(app, station, queued, tmp_path):
    author = Author(tmp_path, app)
    b = station(tmp_path / "mine")
    queue = queued(b)
    volts = queue.add(request(b.offer(), start=1)).id
    author.save({"exp.py": code(20, "second", unit="mV")})
    ids = [volts, queue.add(request(b.offer(), start=1)).id]
    assert queue.shared_targets(ids[:1]) == ("start",)
    assert queue.shared_targets(ids) == ()
    with pytest.raises(RunRefused) as refused:
        queue.repeat_series(ids, "start", "5")
    assert refused.value.problems["start"].code == "series-invalid"
    assert [e.id for e in queue.view().entries] == ids


def test_a_call_whose_worker_another_copy_took(app, station, tmp_path, monkeypatch):
    author = Author(tmp_path, app)
    b = station(tmp_path / "mine")
    old = b.offer()
    author.save({"exp.py": code(20, "second")})
    new, forms, taken = b.offer(), b.rc._forms, []
    real = forms._worker

    def worker(key, plugin, entry):
        held = real(key, plugin, entry)
        if plugin.folder == old.copy and not taken:  # before this call's turn
            taken.append(b.rc.confirm(request(new)).lines)
        return held

    monkeypatch.setattr(forms, "_worker", worker)
    result = b.rc.confirm(request(old))
    assert (result.lines, result.error) == (("first",), None)
    assert taken == [("second",)]


def test_the_layout_kept_for_a_problem_is_of_its_copy(app, station, tmp_path):
    author = Author(tmp_path, app)
    drawn = ', layout=lambda form: Layout({{"{}": "V"}})'
    author.save({"exp.py": code(hooks=drawn.format("old"))})
    b = station(tmp_path / "mine")
    old = b.offer()
    assert "old" in str(b.rc.form(request(old)).layout)
    author.save({"exp.py": code(20, "second", hooks=drawn.format("new"))})
    wrong = b.rc.form(request(b.offer(), start="x"))
    assert not wrong.ok and "old" not in str(wrong.layout)


def test_a_newer_save_does_not_block_a_driver_plugin(app, station, tmp_path):
    author = Author(tmp_path, app, driver=True)
    b = station(tmp_path / "mine", driver="plug")
    author.save({"exp.py": "def ("})
    (found,) = plugins.find([tmp_path / "mine"])
    assert found.newer is not None and found.newer not in b.offer().blockers


def test_problems_name_the_authors_folder(app, tmp_path):
    author = Author(tmp_path, app)
    copy = copies.shown(author.home).copy.folder
    plain(tmp_path, copy)
    twin = plugins.find([tmp_path / "mine", tmp_path / "plain"])[1]
    assert twin.problem.code == "duplicate"
    assert twin.problem.facts["other"] == str(author.home)
    text = (copy / "pyproject.toml").read_text(encoding="utf-8")
    write(copy, {"pyproject.toml": text.partition("# >>> nanoapp")[0]})
    (found,) = plugins.find([tmp_path / "mine"])
    assert found.problem.code == "not-generated"
    assert found.problem.facts["folder"] == str(author.home)
