"""Compare names the plots that not every run has (M9.2 G3): one note, with the plots' titles."""

from __future__ import annotations

from pathlib import Path

from nanoapp_core import compare as core_compare
from nanoapp_core.table import open_run

from tests.harness.compare import compare_run

VG = {"x": "vg", "y": "i", "title": {"en": "V_g and i", "it": "V_g e i"}}
VG_T = {"x": "vg", "y": "ig", "title": {"en": "V_g and ig", "it": "V_g e ig"}}
IG = {"x": "vg", "y": "i"}
SHARED = {"x": "ig", "y": "i", "title": "shared"}
OTHER = {"x": "i", "y": "vg", "title": {"en": "V_ds and i", "it": "V_ds e i"}}
OTHER_T = {"x": "i", "y": "ig"}


def runs(tmp_path: Path, first, second):
    a = compare_run(tmp_path / "a", "A", plots=first)
    b = compare_run(tmp_path / "b", "B", plots=second)
    return [open_run(a), open_run(b)]


def test_plots_not_in_every_run_are_named_in_one_note(tmp_path: Path) -> None:
    found = core_compare.compare(
        runs(tmp_path, (SHARED, VG, VG_T), (SHARED, OTHER, OTHER_T))
    )
    assert [p.name for p in found.plots] == ["ig-i"]
    assert found.notes == [
        "Not in every run, left out: V_g and i; V_g and ig; V_ds and i; ig against i."
    ]
    assert [(x, y) for x, y, _ in found.left_out] == [
        ("vg", "i"),
        ("vg", "ig"),
        ("i", "vg"),
        ("i", "ig"),
    ]
    assert found.clashes == []


def test_runs_with_the_same_plots_have_no_note(tmp_path: Path) -> None:
    found = core_compare.compare(runs(tmp_path, (VG, SHARED), (VG, SHARED)))
    assert len(found.plots) == 2 and found.notes == [] and found.left_out == []
