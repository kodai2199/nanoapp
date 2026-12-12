"""The Bench screen is reached through declared handles only: after a Bench test module runs
in this process, `Screen.handle` has recorded no objectName fallback for `BenchScreen`."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.harness import screen as harness

MODULE = (
    Path(__file__).resolve().parents[1] / "screens" / "test_bench_screen_role_cards.py"
)


def test_a_bench_test_module_falls_back_to_no_object_name() -> None:
    harness.FALLBACKS.clear()
    code = pytest.main(["-q", "-p", "no:cacheprovider", "-p", "no:xdist", str(MODULE)])
    assert code == 0, "the Bench module the guard runs fails"
    found = sorted(path for kind, path in harness.FALLBACKS if kind == "BenchScreen")
    assert found == [], f"BenchScreen paths with no declared property: {found}"
