"""The live instruments with list and optional roles, and the kind each role's driver declares."""

from core_support.rolespec import Role, RoleChannel, Roles
import copy

from nanoapp_core import instrument_files
from nanoapp_sdk.tooling import manifest

from core_support.roles import (
    LIMITS,
    REAL_PLUGINS,
    REF_LIMITS,
    TEST_PLUGINS,
    found,
    lockin,
)


def test_a_list_role_is_one_view_per_channel_and_an_optional_one_is_not_missing(
    make_rig,
):
    roles = Roles(
        {
            "lockin": Role("lockin1:ref", REF_LIMITS),
            "sources": Role(
                channels=(
                    RoleChannel("lockin1:aux1", LIMITS),
                    RoleChannel("lockin1:aux2", LIMITS),
                )
            ),
        }
    )
    rig = make_rig(
        instruments=[lockin()],
        roles=roles,
        simulated=True,
        plugins_=found(
            TEST_PLUGINS, REAL_PLUGINS, only=("lockin-sweep", "sim-lock-in")
        ),
    ).open()
    views = {r.name: r for r in rig.view().roles}
    assert set(views) == {"lockin1:ref", "lockin1:aux1", "lockin1:aux2"}
    assert views["lockin1:aux2"].uses == (("", "sources", 1),)
    assert views["lockin1:aux2"].channel == "lockin1:aux2"
    assert views["lockin1:ref"].uses == (("", "lockin", None),)
    rig.connected("lockin1")
    view = rig.view()
    (offer,) = [o for o in _offers(view) if o.plugin == "lockin-sweep"]
    assert offer.blockers == ()


def _offers(view):
    from nanoapp_core.experiments import offers

    return offers([TEST_PLUGINS, REAL_PLUGINS], view, prepared=lambda _: True)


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
    instrument = instrument_files.Instrument(
        "x", "drv-b", "SIM830::1", {}, {}, check_every=0.0, connect_timeout=1.0
    )
    rig = make_rig(
        instruments=[instrument],
        roles=Roles({"sources": Role(channels=(RoleChannel("x:aux1"),))}),
        simulated=True,
        plugins_=found(root, TEST_PLUGINS, only=("drv-a", "drv-b", "lockin-sweep")),
    ).open()
    (view,) = [r for r in rig.view().roles if r.name == "x:aux1"]
    assert view.setting.unit == "mV"
