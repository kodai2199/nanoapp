"""A run of an author's plugin, also one replaced through Settings (M10 R18, R20): real uv, offline, real
workers, a file source meter; every wait is for an event."""

import dataclasses
import json
import shutil
import threading
from pathlib import Path

import pytest
from nanoapp_core import environments, copies, plugins, reading
from nanoapp_core.copies import Copies, Shown
from nanoapp_core.errors import RunRefused
from nanoapp_core.formcheck import Pick
from nanoapp_core.reading import read
from nanoapp_core.runcontrol import Described, Request, RunControl
from nanoapp_core.runner import RunSettings, SaveTo
from nanoapp_core.runqueue import RunQueue
from nanoapp_core.table import read_points
from nanoapp_sdk.problem import Problem

from core_support import live as support
from core_support.copies import fresh, write  # noqa: F401
from core_support.envs import make_thing, needs_uv
from core_support.queue_requests import hold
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
        """The plugin replaced, as Settings does it: written, read and shown in a new copy."""
        self.thing = thing or self.thing
        text = project(self.thing, self.entries)
        write(self.home, {"pyproject.toml": text, **dict(files)})
        shown = read(self.app, self.home, python=support.ENV["python"], offline=True)
        copies.show(self.home, shown)
        return shown


@pytest.fixture
def app(tmp_path):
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


def request(offer, **values) -> Request:
    return Request(offer.ref, values, roles={"source": Pick("m:a")})


def typed(station, offer, **values) -> Request:
    """`request` as a form filled from `offer` makes it: with what it was typed under."""
    roles = station.rc.spec(REF).roles
    described = Described(offer.name, offer.parameters, offer.in_name, roles)
    return dataclasses.replace(request(offer, **values), described=described)


def codes(station, asked) -> list[str]:
    return [p.code for p in station.rc.check(asked)[2]]


def record(result) -> dict:
    return json.loads((result.folder / "run.json").read_text(encoding="utf-8"))


def row(result) -> tuple[float, float]:
    ((x, dep),) = zip(
        *(read_points(result.folder).to_pydict()[n] for n in ("x", "dep"))
    )
    return x, dep


@pytest.mark.parametrize("unit", ["V", "mV"])
def test_a_waiting_run_of_a_replaced_plugin(app, station, queued, tmp_path, unit):
    """Its numbers typed in V run the new code only while it reads them in V."""
    author = Author(tmp_path, app)
    b = station(tmp_path / "mine")
    queue = queued(b)
    queue.add(request(b.offer(), start=2))
    author.save({"exp.py": code(20, unit=unit)})  # the same summary
    queue.run()
    if unit == "V":
        assert row(b.results(1)[0])[0] == 22.0
    else:
        assert queue.view().held == hold(problems={"": Problem("entry-changed")})
        assert b.ended == []


@pytest.mark.parametrize("broken", [False, True])
def test_waiting_runs_keep_the_code_and_packages_that_were_read(
    app, station, queued, tmp_path, broken
):
    """An edit on disk while runs wait, also one that cannot be read: nothing looks at it."""
    author = Author(tmp_path, app)
    b = station(tmp_path / "mine")
    queue = queued(b)
    old = copies.copy_of(b.offer().folder).code
    for start in (1, 2):
        queue.add(request(b.offer(), start=start))
    other = make_thing(tmp_path / "other", "thing", "2.0")
    new = code(20, "second", extra=", more: int = Param(1)")
    write(
        author.home,
        {
            "pyproject.toml": project(other),
            "exp.py": "def (" if broken else new,
        },
    )
    queue.run()
    done = b.results(2)
    assert [row(r) for r in done] == [(11.0, 1.0), (12.0, 1.0)]
    assert [record(r)["made_by"]["code"] for r in done] == [old, old]


@pytest.mark.parametrize("plain_folder", [False, True])
def test_numbers_typed_under_another_unit_do_not_start(
    app, station, tmp_path, plain_folder
):
    """Also a folder that is not copied and was changed on disk. Typing them again, from
    what the plugin says now, cures it."""
    author = Author(tmp_path, app)
    if plain_folder:
        home = plain(tmp_path, copies.shown(author.home).copy.folder)
        copies.forget(author.home)
        b = station(tmp_path / "plain")
    else:
        b = station(tmp_path / "mine")
    asked = typed(b, b.offer(), start=500)
    if plain_folder:
        edited(home, "pyproject.toml", '"V"', '"mV"')
        edited(home, "exp.py", 'unit="V"', 'unit="mV"')
    else:
        author.save({"exp.py": code(unit="mV")})
    assert codes(b, asked) == ["form-outdated"]
    with pytest.raises(RunRefused):
        b.rc.start(asked)
    assert b.ended == []
    assert codes(b, typed(b, b.offer(), start=5)) == []


def test_replaced_between_check_and_start(app, station, tmp_path, monkeypatch):
    """The start looks the plugin up once: check, lend and run have the same one."""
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
    assert record(result)["made_by"]["code"] == copies.copy_of(old.folder).code


def test_confirm_plan_and_form_ask_the_new_code_of_a_replaced_plugin(
    app, station, tmp_path
):
    author = Author(tmp_path, app)
    planned = ', plan=lambda form: {{"source": [{}]}}'
    author.save({"exp.py": code(hooks=planned.format(1.0))})
    b = station(tmp_path / "mine")
    asked = request(b.offer())
    assert b.rc.confirm(asked).lines == ("first",)
    author.save({"exp.py": code(20, "second", hooks=planned.format(2.0))})
    assert b.rc.confirm(asked).lines == ("second",)
    assert b.rc.plan(asked).levels == {"source": (2.0,)}
    assert b.rc.form(asked).ok


def test_a_run_says_a_gone_environment_needs_a_reopen(app, station, tmp_path):
    author = Author(tmp_path, app)
    b = station(tmp_path / "mine")
    offer = b.offer()
    shutil.rmtree(environments.env_path(copies.copy_of(author.home).folder))
    (problem, *_) = b.rc.check(request(offer))[2]
    assert problem.facts["cause"] == "not-prepared"


def test_not_read_yet(app, tmp_path):
    author = Author(tmp_path, app)
    copies.forget(author.home)
    copies.only_copies(lambda home: home == author.home)
    (found,) = plugins.find([tmp_path / "mine"])
    assert found.problem.code == "plugin-reading" and found.entries == ()


def test_a_plugin_made_after_the_instruments_opened(app, station, tmp_path):
    (tmp_path / "mine").mkdir()
    b = station(tmp_path / "mine")
    Author(tmp_path, app)
    assert row(b.run(request(b.offer())))[0] == 11.0


@pytest.mark.parametrize("had, has", [(True, True), (True, False), (False, True)])
def test_driver_plugin_from_another_opening_refused(
    app, station, tmp_path, monkeypatch, had, has
):
    """The open instruments hold the old driver: refused before anything is lent."""
    author = Author(tmp_path, app, driver=had)
    b = station(tmp_path / "mine", driver="plug" if had else "file-source-meter")
    old = b.offer()
    if has and not had:
        shutil.copy(DRIVER, author.home / "meter.py")
    author.entries = ["exp:demo", "meter:FileSourceMeter"][: 2 if has else 1]
    author.save({"exp.py": code(20, "second")})
    assert b.offer().folder != old.folder
    asked = request(b.offer())
    assert codes(b, asked) == ["driver-replaced"]
    monkeypatch.setattr(b.rig.live.loans, "lend", None)  # not reached
    with pytest.raises(RunRefused) as refused:
        b.rc.start(asked)
    assert [p.code for p in refused.value.blockers] == ["driver-replaced"]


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
    plain(tmp_path, b.offer().folder)
    shutil.rmtree(author.home)
    copies.forget(author.home)
    assert codes(b, request(b.offer())) == ["driver-replaced"]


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


def test_problems_name_the_authors_folder(app, tmp_path, monkeypatch):
    author = Author(tmp_path, app)
    copy = copies.shown(author.home).copy.folder
    other = plain(tmp_path, copy)
    monkeypatch.setattr(copies, "_is_author", lambda home: home == other.resolve())
    twin = plugins.find([tmp_path / "mine", tmp_path / "plain"])[1]
    assert twin.problem.code == "duplicate"
    assert twin.problem.facts["other"] == str(author.home)
    text = (copy / "pyproject.toml").read_text(encoding="utf-8")
    write(copy, {"pyproject.toml": text.partition("# >>> nanoapp")[0]})
    (found,) = plugins.find([tmp_path / "mine"])
    assert found.problem.code == "not-generated"
    assert found.problem.facts["folder"] == str(author.home)


def test_a_changed_driver_folder_that_is_not_copied_is_refused(app, station, tmp_path):
    """The open instruments hold the driver as it was declared then."""
    author = Author(tmp_path, app, driver=True)
    home = plain(tmp_path, copies.shown(author.home).copy.folder)
    copies.forget(author.home)
    b = station(tmp_path / "plain", driver="plug")
    assert codes(b, request(b.offer())) == []
    edited(home, "pyproject.toml", '"V"', '"mV"')
    edited(home, "exp.py", 'unit="V"', 'unit="mV"')
    assert codes(b, request(b.offer())) == ["driver-replaced"]


@pytest.mark.parametrize("what", ["form-outdated", "driver-replaced"])
def test_nothing_new_is_queued_that_cannot_start(app, station, queued, tmp_path, what):
    """An entry the form gave back is not new: it goes back, to be held at its turn."""
    author = Author(tmp_path, app, driver=what == "driver-replaced")
    b = station(
        tmp_path / "mine",
        driver="plug" if what == "driver-replaced" else "file-source-meter",
    )
    queue = queued(b)
    asked = typed(b, b.offer(), start=1)
    first = queue.add(asked).id
    author.save({"exp.py": code(20, unit="mV" if what == "form-outdated" else "V")})
    if what == "driver-replaced":
        asked = typed(b, b.offer(), start=1)
    for add in (
        lambda: queue.add(asked),
        lambda: queue.add_series(asked, "start", "2, 3"),
    ):
        with pytest.raises(RunRefused) as refused:
            add()
        assert [p.code for p in refused.value.blockers] == [what]
    assert [e.id for e in queue.view().entries] == [first]
    queue.add(queue.take(first), back=True)
    assert len(queue.view().entries) == 1


def test_waiting_runs_of_a_folder_moved_away(app, station, queued, tmp_path):
    """R7: the run control keeps the folders it was made with."""
    author = Author(tmp_path, app)
    b = station(tmp_path / "mine")
    queue = queued(b)
    for start in (1, 2):
        queue.add(request(b.offer(), start=start))
    author.home.rename(tmp_path / "gone")
    assert codes(b, request(b.offer())) == []
    queue.run()
    assert [row(r)[0] for r in b.results(2)] == [11.0, 12.0]


def test_a_twin_of_one_name_is_no_problem_of_the_holder(app, station, queued, tmp_path):
    """R8: Edit asks for the plugin's problem; the loser's "duplicate" is not it."""
    Author(tmp_path, app)
    b = station(tmp_path / "mine")
    twin = Author(tmp_path / "other", app)
    control = queued(b)._control
    control._folders = [*control._folders, twin.home]
    ref = b.offer().ref
    assert {p.problem.code for p in plugins.find(control._folders) if p.problem} == {
        "duplicate"
    }
    assert control.problem(ref) is None
