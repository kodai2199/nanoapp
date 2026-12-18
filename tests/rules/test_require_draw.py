"""`require_exposed`: skip when a window cannot be drawn, fail when drawing is required (CI)."""

import pytest

from tests.conftest import require_exposed, require_pyarrow


def test_a_drawn_window_passes_either_way(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("NANOAPP_REQUIRE_DRAW", raising=False)
    require_exposed(True)
    monkeypatch.setenv("NANOAPP_REQUIRE_DRAW", "1")
    require_exposed(True)


def test_without_the_variable_a_window_that_is_not_drawn_skips(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("NANOAPP_REQUIRE_DRAW", raising=False)
    with pytest.raises(pytest.skip.Exception, match="cannot draw"):
        require_exposed(False)


def test_with_the_variable_a_window_that_is_not_drawn_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("NANOAPP_REQUIRE_DRAW", "1")
    with pytest.raises(pytest.fail.Exception, match="NANOAPP_REQUIRE_DRAW"):
        require_exposed(False)


def test_pyarrow_skips_without_the_variable_and_fails_with_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    require_pyarrow(True)
    monkeypatch.delenv("NANOAPP_REQUIRE_PYARROW", raising=False)
    with pytest.raises(pytest.skip.Exception, match="pyarrow"):
        require_pyarrow(False)
    monkeypatch.setenv("NANOAPP_REQUIRE_PYARROW", "1")
    with pytest.raises(pytest.fail.Exception, match="NANOAPP_REQUIRE_PYARROW"):
        require_pyarrow(False)
