"""A bridge the app let go: its actions do nothing."""

from __future__ import annotations

from nanoapp.app import _delete_bridges

pytest_plugins = ("tests.bridges_support", "tests.runs_support")


def test_a_deleted_bridge_does_no_action(rig, capfd, caplog) -> None:
    project = rig()
    runs = project.runs
    runs.shutdown()
    _delete_bridges([runs])
    capfd.readouterr()
    caplog.clear()
    assert runs.exportList("csv") is None
    assert capfd.readouterr().err == "" and caplog.records == []
