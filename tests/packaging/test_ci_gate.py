"""scripts/ci_gate.py: the verdict of a required check "Tests (<os>)" from its own system's shares."""

import importlib.util
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent.parent
spec = importlib.util.spec_from_file_location(
    "ci_gate", REPO / "scripts" / "ci_gate.py"
)
assert spec is not None and spec.loader is not None
ci_gate = importlib.util.module_from_spec(spec)
sys.modules["ci_gate"] = ci_gate
spec.loader.exec_module(ci_gate)

LINUX, MAC, WIN = "ubuntu-latest", "macos-latest", "windows-latest"


def job(name: str, conclusion: str | None) -> dict:
    return {"name": name, "conclusion": conclusion}


def test_own_legs_picks_only_the_systems_share_jobs() -> None:
    jobs = [
        job("Tests (ubuntu-latest, 1/6)", "success"),
        job("Tests (macos-latest, 1/2)", "cancelled"),
        job("Tests (macos-latest, 2/2)", None),
        job("Tests (macos-latest)", "failure"),  # the gate itself
        job("Plugin (Python 3.11, macos-latest)", "success"),
    ]
    assert ci_gate.own_legs(jobs, LINUX) == ["success"]
    assert ci_gate.own_legs(jobs, MAC) == ["cancelled", ""]
    assert ci_gate.own_legs(jobs, WIN) == []


def test_another_systems_cancelled_share_does_not_fail_this_one() -> None:
    # The matrix result is "cancelled" because macOS never got a runner; Windows passed.
    legs = ci_gate.own_legs(
        [job(f"Tests (windows-latest, {i}/6)", "success") for i in range(1, 7)]
        + [job("Tests (macos-latest, 1/2)", "cancelled")],
        WIN,
    )
    assert ci_gate.verdict(WIN, legs, "cancelled", "success")[0] is True


def test_a_failed_share_fails() -> None:
    passed, why = ci_gate.verdict(WIN, ["success", "failure"], "failure", "success")
    assert not passed and "1 of 2" in why and "failed" in why


def test_cancelled_shares_of_its_own_system_fail_and_say_why() -> None:
    passed, why = ci_gate.verdict(MAC, ["success", "cancelled"], "cancelled", "success")
    assert not passed and "re-run" in why


def test_a_share_without_a_conclusion_is_not_a_pass() -> None:
    assert ci_gate.verdict(MAC, ["success", ""], "success", "success")[0] is False


@pytest.mark.parametrize(
    "coverage,passed", [("success", True), ("failure", False), ("skipped", False)]
)
def test_linux_needs_coverage_too(coverage: str, passed: bool) -> None:
    assert ci_gate.verdict(LINUX, ["success"] * 6, "success", coverage)[0] is passed


def test_other_systems_ignore_coverage() -> None:
    assert ci_gate.verdict(MAC, ["success"] * 2, "success", "failure")[0] is True


@pytest.mark.parametrize(
    "shares,passed", [("success", True), ("cancelled", False), ("failure", False)]
)
def test_without_a_listing_the_matrix_result_decides(shares: str, passed: bool) -> None:
    assert ci_gate.verdict(WIN, [], shares, "success")[0] is passed
