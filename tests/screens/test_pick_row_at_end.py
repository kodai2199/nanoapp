"""How a pick ends, asked on its row (M9.1 B2, Q1): "At the end" is a choice on the row of a pick whose
channel allows two ways ("zero" and "keep"), and says which one is taken; a channel that only keeps
asks nothing. Drawn on lock-in sweep's form (`lockin-form`), by mouse."""

from __future__ import annotations

from tests.harness.experiments import Make
from tests.screens.test_experiment_page_roles import channels, lockin, rows, segment

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.instruments",
    "tests.harness.experiments",
)


def test_at_end_only_with_two_choices(experiments_screen: Make) -> None:
    screen, page = lockin(experiments_screen)
    (lock,) = rows(screen, "lockin")  # the lock-in only keeps
    assert not lock.part("atEndChoice").shown()
    both = rows(screen, "sources")  # an AUX OUT goes to zero or is left on
    assert len(both) == 2 and all(r.part("atEndChoice").shown() for r in both)
    choice = both[0].part("atEndChoice")
    assert choice.property("label") == "At the end"
    assert [m["text"] for m in choice.property("model")] == ["Zero", "Keep on"]
    assert choice.property("currentValue") == "zero"  # the default, until one is picked


def test_at_end_reaches_the_record(experiments_screen: Make) -> None:
    screen, page = lockin(experiments_screen)
    first, second = rows(screen, "sources")
    segment(screen, second.part("atEndChoice"), 0.9)  # "Keep on"
    screen.shown.wait_until(
        lambda: page.run.picks["sources"][1]["atEnd"] == "keep", "kept on"
    )
    assert page.run.picks["sources"][0]["atEnd"] is None
    assert channels(page, "sources") == ["lockin1:aux1", "lockin1:aux2"]
    screen.shown.wait_until(
        lambda: (
            [c for c in page.calls if c[0] == "form"][-1][1].roles["sources"][1].at_end
            == "keep"
        ),
        "the request",
    )
    assert second.part("atEndChoice").property("currentValue") == "keep"
    assert first.part("atEndChoice").property("currentValue") == "zero"
    segment(screen, second.part("atEndChoice"), 0.1)  # and back
    screen.shown.wait_until(
        lambda: page.run.picks["sources"][1]["atEnd"] == "zero", "zero"
    )
