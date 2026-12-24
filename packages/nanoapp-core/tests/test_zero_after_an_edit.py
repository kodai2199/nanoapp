"""A lost output is brought to zero with the code the instruments opened with (M10 R16):
whatever was saved since, the instrument connects from that copy and nothing is built."""

import pytest
from core_support import live as support
from core_support.copies import fresh  # noqa: F401
from core_support.envs import needs_uv
from core_support.lend import connected, until
from nanoapp_core import copies, create, environments, plugins, reading

pytestmark = [needs_uv, pytest.mark.usefixtures("fresh")]


def new_channel(plugin):
    edit(plugin, 'channels=("main",)', 'channels=("main", "second")')


def new_dependency(plugin):
    path = plugin / "pyproject.toml"
    text = path.read_text(encoding="utf-8")
    assert "dependencies = [" in text
    path.write_text(
        text.replace("dependencies = [", 'dependencies = ["nothing-like-this",', 1),
        encoding="utf-8",
    )


def broken_file(plugin):
    edit(plugin, "class PretendMeter", "class PretendMeter((")


def edit(plugin, old, new):
    path = plugin / "pretend_meter.py"
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


@pytest.fixture
def opened(tmp_path, make_rig, monkeypatch):
    """A pretend meter opened from a copy."""
    monkeypatch.setattr(reading, "_outcomes", {})
    (tmp_path / "plugins").mkdir()
    plugin = create.create("pretend-meter", "Mine", tmp_path / "plugins")
    made = copies.Copies(tmp_path / "authors")
    shown = reading.read(made, plugin, **support.ENV)
    assert shown.problem is None, shown.problem
    meter = support.instrument(tmp_path, "m")
    meter = type(meter)("m", "mine", "PRETEND::1", {}, {}, **{"check_every": 0.0})
    rig = make_rig(
        instruments=[meter],
        roles=support.project(gate=("m:main", support.FULL)),
        plugins_=[
            *support.all_plugins(),
            plugins.at(shown.copy.folder),
        ],  # for the roles
        simulated=True,
        waits=support.Waits("real"),
    ).open()
    connected(rig, "m")
    yield plugin, rig
    rig.close(timeout=30.0)
    made.close()


@pytest.mark.parametrize("in_a_run", [False, True], ids=["idle", "run"])
@pytest.mark.parametrize("save", [new_channel, new_dependency, broken_file])
def test_lost_instrument_is_zeroed(opened, monkeypatch, save, in_a_run) -> None:
    plugin, rig = opened
    built = []
    for name in ("lock", "prepare"):
        monkeypatch.setattr(environments, name, lambda *a, **k: built.append(a))
    loan = None
    if in_a_run:  # the run is what leaves the level
        loan = rig.live.loans.lend(["gate"])
    else:
        rig.live.walks.set("m:main", "1")
        until(lambda: rig.live.channels.out_of("gate") == 1.0, "1 V")
    save(plugin)

    support.kill(rig.live.pids()[0])
    if loan is not None:
        loan.give_back(not_safe_unknown=["m"])
    rig.wait_until(
        lambda v: v.instruments[0].state not in ("connected", "connecting"),
        what="the loss",
    )
    assert rig.live.channels.away("gate")

    rig.live.connections.connect("m")
    connected(rig, "m")
    rig.live.zeroing.zero()
    rig.wait_until(lambda v: v.zero.state != "running", what="the zero")

    assert rig.view().zero.not_safe == ()
    assert not rig.live.channels.away("gate")
    assert built == []
