"""M6.4 step 10: the lock-in sweep test plugin names its choices and its group in two languages."""

import tomllib
from pathlib import Path

PLUGIN = Path(__file__).with_name("plugins") / "lockin-sweep"


def lockin_block():
    data = tomllib.loads((PLUGIN / "pyproject.toml").read_text(encoding="utf-8"))
    (entry,) = data["tool"]["nanoapp"]["declared"]
    return entry


def test_the_use_choice_has_labels_in_both_languages():
    (sources,) = [r for r in lockin_block()["roles"] if r["name"] == "sources"]
    (use,) = [s for s in sources["settings"] if s["name"] == "use"]
    assert use["choices"] == ["fixed", "inner", "outer"]
    assert use["choice_labels"] == {
        "fixed": {"en": "Fixed", "it": "Fisso"},
        "inner": {"en": "Inner axis", "it": "Asse interno"},
        "outer": {"en": "Outer axis", "it": "Asse esterno"},
    }
    keys = list(use)
    assert keys.index("choice_labels") == keys.index("choices") + 1


def test_the_reference_group_has_an_italian_text():
    groups = {
        p["group"]["en"] if isinstance(p["group"], dict) else p["group"]: p["group"]
        for p in lockin_block()["parameters"]
        if "group" in p
    }
    assert groups["Reference"] == {"en": "Reference", "it": "Riferimento"}
