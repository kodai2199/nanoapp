"""A role is played by a channel when the driver declares the kind with every method the role lists."""

import pytest
from nanoapp_core import bench, experiments
from nanoapp_core.errors import Refused
from nanoapp_sdk.problem import Problem
from nanoapp_core.live.views import (
    BenchView,
    Choice,
    InstrumentView,
    RoleView,
    SearchView,
    ZeroView,
)
from nanoapp_core.runner import Runner, RunSettings
from nanoapp_sdk import kinds as sdk_kinds
from nanoapp_sdk.tooling import manifest
from nanoapp_sdk.tooling.manifest import spec_from_data

from tests.harness.entries import entry_of

LEVEL = {
    "name": "DCSource",
    "methods": ["set_level", "level"],
    "setting": ["level", "A", "set_level"],
    "level": "level",
}
WEAK = {"name": "DCSource", "methods": ["set_level"]}


def plugin(folder, name, entry, blocks):
    folder.mkdir()
    (folder / "pyproject.toml").write_text(
        f'[project]\nname = "{name}"\nversion = "1.0"\n\n[tool.nanoapp]\n'
        f'entries = ["{entry}"]\n\n{manifest.render(blocks)}'
    )


def driver_block(kinds, channels):
    return {
        "entry": "drv:Drv",
        "kind": "driver",
        "format": 2,
        "name": "Drv",
        "kinds": kinds,
        "channels": [{"name": n, "kinds": k} for n, k in channels],
    }


def experiment_block(methods, kind="DCSource"):
    return {
        "entry": "exp:run",
        "kind": "experiment",
        "format": 2,
        "name": "Exp",
        "roles": [{"name": "src", "kind": kind, "methods": methods}],
        "columns": [],
        "plots": [],
        "parameters": [],
    }


@pytest.fixture
def start(tmp_path):
    runners = []

    def go(drv, experiment, role="m:a"):
        plugin(tmp_path / "drv", "drv", "drv:Drv", [drv])
        plugin(tmp_path / "exp", "exp", "exp:run", [experiment])
        data = {
            "instruments": {
                "m": {
                    "plugin": "drv",
                    "address": str(tmp_path / "m"),
                    "connect_timeout": 5,
                    "check_every": 0,
                    "limits": {},
                }
            },
            "roles": {"src": role},
        }
        runner = Runner(
            [tmp_path],
            bench.parse(data),
            settings=RunSettings(env={"offline": True}),
        )
        runners.append(runner)
        return runner.start("exp:exp:run", accept_no_limits=True)

    yield go
    for runner in runners:
        runner.close()


def test_a_missing_method_is_refused_with_its_name(start):
    drv = driver_block([WEAK], [("a", ["DCSource"])])
    with pytest.raises(Refused, match=r"src lacks what the experiment needs: level"):
        start(drv, experiment_block(["set_level", "level"]))


def test_a_channel_that_does_not_play_the_kind_is_refused(start):
    drv = driver_block(
        [LEVEL, sdk_kinds.SourceMeter.describe()],
        [("a", ["SourceMeter"]), ("b", ["DCSource"])],
    )
    with pytest.raises(
        Refused,
        match=r"src needs this kind of instrument: DCSource \(not SourceMeter\)",
    ):
        start(drv, experiment_block(["set_level"]))


def test_a_kind_the_driver_does_not_have_is_refused(start):
    drv = driver_block([LEVEL], [("a", ["DCSource"])])
    with pytest.raises(
        Refused, match=r"needs this kind of instrument: Gate \(not DCSource\)"
    ):
        start(drv, experiment_block([], kind="Gate"))


def test_a_channel_the_driver_does_not_have_is_refused(start):
    drv = driver_block([LEVEL], [("a", ["DCSource"]), ("b", ["DCSource"])])
    with pytest.raises(Refused, match=r"“z”.*a and b"):
        start(drv, experiment_block(["set_level"]), role="m:z")


def test_blockers_name_the_missing_methods():
    entry = entry_of(spec_from_data(experiment_block(["set_level", "level"])), "exp")
    bound = role(name="src", kind="DCSource", kind_methods=("set_level",))
    found = experiments.blockers(entry, view(roles=[bound]), prepared=lambda _: True)
    assert found == (
        Problem(
            "wrong-kind",
            {
                "role": "src",
                "kind": "DCSource",
                "bound": "DCSource",
                "lacking": ("level",),
            },
        ),
    )
    bound = role(name="src", kind="DCSource", kind_methods=("set_level", "level"))
    assert (
        experiments.blockers(entry, view(roles=[bound]), prepared=lambda _: True) == ()
    )
    # A bench that cannot say which methods the bound driver has asks nothing of them.
    unknown = role(name="src", kind="DCSource")
    assert (
        experiments.blockers(entry, view(roles=[unknown]), prepared=lambda _: True)
        == ()
    )


def role(name, kind, **kwargs):
    fields = dict(
        name=name,
        kind=kind,
        needed_by=("Exp",),
        channel="m:a",
        choices=(Choice("m:a", "m", "a", name),),
        missing=None,
        limits=(),
        limits_state="set",
        accepted=False,
        warning_remaining=None,
        readings=(),
        setting=None,
        can_set=True,
        cannot_set_why=None,
        walk=None,
        output=None,
    )
    fields.update(kwargs)
    return RoleView(**fields)


def view(roles):
    return BenchView(
        instruments=(
            InstrumentView(
                "m",
                "drv",
                "Drv",
                "addr",
                False,
                "connected",
                None,
                None,
                ("a",),
                True,
                None,
            ),
        ),
        roles=tuple(roles),
        ready=True,
        next="",
        waiting=(),
        search=SearchView(False),
        drivers=(),
        zero=ZeroView("idle"),
        problems=(),
    )


class _Say:
    """Stands for a runner: `_log_zero` only needs `_core_line`."""

    def __init__(self):
        self.lines = []

    def _core_line(self, run, level, text, **keyed):
        self.lines.append((level, text))


def _run_of(decls, roles, begun, kept):
    from nanoapp_core.runner import _Run
    from nanoapp_sdk.tooling.manifest import KindSpec

    run = _Run("r", roles, list(begun))
    run.begun = list(begun)
    run.live = True  # a run whose experiment started
    run.kind_decls = {
        arg: (KindSpec(**data) if isinstance(data, dict) else data, at_end)
        for arg, (data, at_end) in decls.items()
    }
    run.kept_channels = dict(kept or {})
    return run


def _zeroed(decls, roles, begun, kept=None):
    from nanoapp_core.runner import Runner

    run = _run_of(decls, roles, begun, kept)
    say = _Say()
    Runner._log_zero(say, run)
    return say.lines


def test_log_zero_says_the_zero_and_unit_of_each_setting():
    sm = sdk_kinds.SourceMeter.describe()
    decls = {
        "gate": (
            dict(
                name="SourceMeter",
                setting=("voltage", "V", "set_voltage"),
                at_end=("zero",),
            ),
            "zero",
        ),
        "lock": (
            dict(
                name="LockIn", setting=("frequency", "Hz", "set_frequency"), zero=1000.0
            ),
            "zero",
        ),
        "kept": (
            dict(name="SourceMeter", setting=("voltage", "V", "set_voltage")),
            "hold",
        ),
        "plain": (dict(name="Probe"), "zero"),
    }
    roles = {k: ("m", None) for k in decls}
    assert sm["name"] == "SourceMeter"
    assert _zeroed(decls, roles, ["m"]) == [
        ("info", "Outputs brought to zero: gate 0.000 V, lock 1000.000 Hz")
    ]
    assert _zeroed(decls, roles, []) == []


def test_log_zero_says_a_keep_on_channel_that_the_run_did_not_keep():
    """A failed run's safe state brings a `keep` channel to zero too: the log says so; one it
    did keep is left to `_log_kept`."""
    keep = dict(name="SourceMeter", setting=("voltage", "V", "set_voltage"))
    decls = {"gate": (keep, "keep"), "drain": (keep, "zero")}
    roles = {k: ("m", None) for k in decls}
    assert _zeroed(decls, roles, ["m"]) == [
        ("info", "Outputs brought to zero: gate 0.000 V, drain 0.000 V")
    ]
    kept = {"gate": {"value": 0.5, "unit": "V"}}
    assert _zeroed(decls, roles, ["m"], kept) == [
        ("info", "Outputs brought to zero: drain 0.000 V")
    ]


def test_the_result_names_the_keep_channels_the_safe_state_zeroed():
    from nanoapp_core.runner import _brought_to_zero

    keep = dict(name="SourceMeter", setting=("voltage", "V", "set_voltage"))
    plain = dict(name="SourceMeter", setting=("voltage", "V", "set_voltage"))
    decls = {"gate": (keep, "keep"), "drain": (plain, "zero")}
    roles = {k: ("m", None) for k in decls}
    run = _run_of(decls, roles, ["m"], None)
    assert [(a, e) for a, _d, e in _brought_to_zero(run)] == [
        ("gate", "keep"),
        ("drain", "zero"),
    ]
    run = _run_of(decls, roles, ["m"], {"gate": {"value": 0.5, "unit": "V"}})
    assert [a for a, _d, _e in _brought_to_zero(run)] == ["drain"]


def test_a_live_kind_comes_from_the_drivers_declaration():
    from nanoapp_core.live import limits
    from nanoapp_sdk.tooling.manifest import spec_from_data

    block = {
        "entry": "drv:Drv",
        "kind": "driver",
        "format": 2,
        "name": "Drv",
        "kinds": [
            {
                "name": "Gen",
                "label": {"en": "Generator"},
                "methods": ["set_frequency", "frequency"],
                "limits": ["max_frequency", "max_step"],
                "limit_units": {"max_frequency": "Hz"},
                "setting": ["frequency", "Hz", "set_frequency"],
                "level": "frequency",
                "bound": "max_frequency",
                "zero": 10.0,
                "at_end": ["keep", "zero"],
            }
        ],
        "channels": [{"name": "a", "kinds": ["Gen"]}],
    }
    kind = spec_from_data(block).kind_named("Gen")
    assert kind.limit_pairs == (("max_frequency", "Hz"), ("max_step", ""))
    assert kind.setting == ("frequency", "Hz", "set_frequency")
    assert (kind.bound, kind.zero, kind.at_end) == (
        "max_frequency",
        10.0,
        ("keep", "zero"),
    )
    assert kind.label == {"en": "Generator"}
    # The hand-set check uses the kind's own bound, not a voltage's.
    assert (
        limits._beyond(kind, {"max_frequency": 100.0, "max_voltage": 1.0}, -150.0)
        == 100.0
    )
    assert limits._beyond(kind, {"max_frequency": 100.0}, 99.0) is None
    assert limits._beyond(kind, {"max_voltage": 1.0}, 5.0) is None
    assert limits._below_output(kind, "max_frequency", 50.0, 60.0)
    assert not limits._below_output(kind, "max_voltage", 5.0, 60.0)
    # A kind with no bound is never bounded; one with no setting cannot be set by hand.
    bare = spec_from_data(
        dict(block, kinds=[{"name": "Gen", "methods": []}])
    ).kind_named("Gen")
    assert limits._beyond(bare, {"max_voltage": 1.0}, 5.0) is None
    assert bare.setting is None


def test_a_missing_method_refusal_has_the_blockers_facts(start):
    drv = driver_block([WEAK], [("a", ["DCSource"])])
    with pytest.raises(Refused) as caught:
        start(drv, experiment_block(["set_level", "level"]))
    assert caught.value.problem == Problem(
        "wrong-kind",
        {"role": "src", "kind": "DCSource", "bound": "DCSource", "lacking": ["level"]},
    )


def test_a_kind_not_played_refusal_lists_the_kinds_the_channel_plays(start):
    drv = driver_block(
        [LEVEL, sdk_kinds.SourceMeter.describe()], [("a", ["SourceMeter"])]
    )
    with pytest.raises(Refused) as caught:
        start(drv, experiment_block(["set_level"]))
    assert caught.value.problem == Problem(
        "wrong-kind", {"role": "src", "kind": "DCSource", "bound": ["SourceMeter"]}
    )
