"""The export switches in `Settings` reach the run control (M6 step 8a)."""

from tests.run_support import RunSet, open_project
from tests.bridges_support import act

pytest_plugins = ("tests.bridges_support", "tests.run_support")


def test_the_run_control_reads_the_switches_when_a_run_ends(run_set: RunSet) -> None:
    control = open_project(run_set)
    assert tuple(control.kwargs["exports"]()) == ("csv", "png")
    act(run_set.base.settings, "setExport", kind="csv", value=False)
    assert tuple(control.kwargs["exports"]()) == ("png",)
