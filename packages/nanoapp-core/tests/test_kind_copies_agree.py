"""A kind is declared by every driver that plays it and copied by name by every
experiment that asks for it. The copies must say the same thing."""

from pathlib import Path

from nanoapp_sdk.manifest import read_table

TESTS = Path(__file__).resolve().parent
FIRST_PARTY = TESTS.parents[2] / "plugins"
LOCKIN_SWEEP = (
    TESTS / "plugins" / "lockin-sweep"
)  # the one test plugin that copies kinds


def _blocks():
    for folder in sorted([*FIRST_PARTY.iterdir(), LOCKIN_SWEEP]):
        if (folder / "pyproject.toml").is_file():
            for block in read_table(folder)["declared"]:
                yield folder.name, block


def test_kind_copies_agree():
    declared = {}  # kind name -> {(methods, limits, at_end): plugins}
    asked = []  # (plugin, role)
    for plugin, block in _blocks():
        for kind in block.get("kinds", []):
            key = (
                tuple(kind["methods"]),
                tuple(kind.get("limits", ())),
                tuple(kind.get("at_end", ())),
            )
            declared.setdefault(kind["name"], {}).setdefault(key, []).append(plugin)
        asked += [(plugin, role) for role in block.get("roles", [])]
    disagree = {name: found for name, found in declared.items() if len(found) > 1}
    assert not disagree, f"kinds that differ between drivers: {disagree}"
    for plugin, role in asked:
        found = declared.get(role["kind"])
        if found is None:
            continue  # a kind only experiments name, or one of the SDK's own
        ((methods, _, at_end),) = found
        wrong = [m for m in role["methods"] if m not in methods]
        assert not wrong, (
            f"{plugin}: role {role['name']} asks {wrong} of {role['kind']}"
        )
        assert set(role.get("at_end", at_end)) <= set(at_end), (plugin, role["name"])
    assert {"LockIn", "DCSource", "Multimeter"} <= set(declared)
