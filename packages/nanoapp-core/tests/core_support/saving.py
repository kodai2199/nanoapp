"""What the saving tests share: where a run is saved, and the stored run read back after a run ends."""

from nanoapp_core import table
from nanoapp_core.runner import SaveTo

USER = {"folder": "Giulio", "name": "Giulio"}


def target(tmp_path, **fields):
    return SaveTo(
        tmp_path / "data" / "Graphene FETs",
        user=USER,
        project_name="Graphene FETs",
        **fields,
    )


def saved(rig, result):
    assert result.folder is not None and rig.runner.run_folder() == result.folder
    stored = table.open_run(result.folder)
    assert not stored.interrupted_now
    assert not (result.folder / "points.jsonl").exists()  # sealed
    assert stored.record["state"] == result.state.value
    return stored
