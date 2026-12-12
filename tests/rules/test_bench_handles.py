"""The Bench screen reached through declared handles only: the Bench test module listed is
checked at run time (autouse fixture `no_object_name_fallback`, `tests/conftest.py`) for an
objectName fallback of `Screen.handle`."""

from __future__ import annotations

from tests.harness.converted import BENCH, CHECKED


def test_the_bench_modules_are_checked_for_object_name_fallbacks() -> None:
    assert BENCH and all(name in CHECKED for name in BENCH)
