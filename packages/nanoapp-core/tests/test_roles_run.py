"""The live bench with list and optional roles, and the kind each role's driver declares."""

import copy
import importlib.util
import sys
from pathlib import Path

from nanoapp_core import bench, plugins
from nanoapp_sdk.tooling import manifest

HERE = Path(__file__).resolve().parent
REAL_PLUGINS = HERE.parents[2] / "plugins"


def _load():
    if "live_support" not in sys.modules:
        spec = importlib.util.spec_from_file_location(
            "live_support", HERE / "live_support.py"
        )
        module = importlib.util.module_from_spec(spec)
        sys.modules["live_support"] = module
        spec.loader.exec_module(module)
    return sys.modules["live_support"]


support = _load()
make_rig = support.make_rig
token = support.token

LIMITS = {"max_level": 5.0, "max_step": 0.5, "step_delay": 0.0}


def lockin(**keys):
    keys = {"check_every": 0.0, "connect_timeout": 30.0, **keys}
    return bench.Instrument("lockin1", "sim-lock-in", "SIM830::1", {}, {}, **keys)


def found(*folders, only=None):
    return [p for p in plugins.find(list(folders)) if only is None or p.name in only]


def test_a_list_role_is_one_view_per_channel_and_an_optional_one_is_not_missing(
    make_rig,
):
    roles = bench.ProjectBench(
        {
            "lockin": bench.ProjectRole("lockin1:ref", {"max_frequency": 1000.0}),
            "sources": bench.ProjectRole(
                channels=(
                    bench.ProjectChannel("lockin1:aux1", LIMITS),
                    bench.ProjectChannel("lockin1:aux2", LIMITS),
                )
            ),
        }
    )
    rig = make_rig(
        instruments=[lockin()],
        roles=roles,
        simulated=True,
        plugins_=found(
            HERE / "plugins", REAL_PLUGINS, only=("lockin-sweep", "sim-lock-in")
        ),
    ).open()
    views = {r.name: r for r in rig.view().roles}
    assert set(views) == {"lockin", "sources[0]", "sources[1]", "meter"}
    assert (views["sources[1]"].role, views["sources[1]"].index) == ("sources", 1)
    assert views["sources[1]"].channel == "lockin1:aux2"
    assert (views["lockin"].role, views["lockin"].index) == ("lockin", None)
    assert views["meter"].channel is None and views["meter"].missing is None
    rig.connected("lockin1")
    view = rig.view()
    (offer,) = [o for o in _offers(view) if o.plugin == "lockin-sweep"]
    assert offer.blockers == ()


def _offers(view):
    from nanoapp_core.experiments import offers

    return offers([HERE / "plugins", REAL_PLUGINS], view, prepared=lambda _: True)


def two_drivers(tmp_path):
    """Two driver plugins declaring DCSource differently, and a tiny experiment."""
    (base,) = [p for p in found(REAL_PLUGINS) if p.name == "sim-lock-in"]
    block = next(e.spec for e in base.entries if e.kind == "driver").to_data()
    for name, unit in (("drv-a", "V"), ("drv-b", "mV")):
        other = copy.deepcopy(block)
        other["entry"] = f"{name.replace('-', '_')}:Drv"
        for kind in other["kinds"]:
            if kind["name"] == "DCSource":
                kind["setting"] = ["level", unit, "set_level"]
        folder = tmp_path / "plugins" / name
        folder.mkdir(parents=True)
        (folder / "pyproject.toml").write_text(
            f'[project]\nname = "{name}"\nversion = "1.0"\n\n'
            f'[tool.nanoapp]\nentries = ["{other["entry"]}"]\n\n'
            + manifest.render([other]),
            encoding="utf-8",
        )
    return tmp_path / "plugins"


def test_the_kind_of_a_role_comes_from_the_driver_it_is_bound_to(make_rig, tmp_path):
    root = two_drivers(tmp_path)
    instrument = bench.Instrument(
        "x", "drv-b", "SIM830::1", {}, {}, check_every=0.0, connect_timeout=1.0
    )
    rig = make_rig(
        instruments=[instrument],
        roles=bench.ProjectBench(
            {"sources": bench.ProjectRole(channels=(bench.ProjectChannel("x:aux1"),))}
        ),
        simulated=True,
        plugins_=found(root, HERE / "plugins", only=("drv-a", "drv-b", "lockin-sweep")),
    ).open()
    (view,) = [r for r in rig.view().roles if r.name == "sources[0]"]
    assert view.setting.unit == "mV"
