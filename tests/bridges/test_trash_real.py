"""The real trash, once: `trash.move_to_trash` really moves a folder (Linux only).

Every other test replaces `trash.move_to_trash`. On Linux Qt puts the trash in
`$XDG_DATA_HOME/Trash`, and the repository's root conftest points that variable at a temporary home,
so nothing of the user's is touched; the test still proves it before it moves anything. On Windows
and macOS the trash is the user's own and no test goes near it.
"""

import os
import sys
from pathlib import Path

import pytest
from nanoapp.bridges import trash

pytestmark = pytest.mark.skipif(
    not sys.platform.startswith("linux"), reason="the real trash is only used on Linux"
)


def inside(path: Path, parent: Path) -> bool:
    return path.resolve().is_relative_to(parent.resolve())


def test_a_folder_really_goes_to_the_trash_of_the_fake_home(tmp_path: Path) -> None:
    from PySide6.QtCore import QStandardPaths

    data = Path(
        QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.GenericDataLocation
        )
    )
    trash_dir = data / "Trash"
    fake_home = Path(os.environ["HOME"])
    real_home = os.environ.get("NANOAPP_TEST_REAL_HOME")
    if not (inside(trash_dir, fake_home) or inside(trash_dir, tmp_path)):
        pytest.skip(
            f"the trash Qt would use ({trash_dir}) is not under the fake home or tmp"
        )
    if (
        real_home
        and inside(trash_dir, Path(real_home))
        and not inside(trash_dir, fake_home)
    ):
        pytest.skip("the trash Qt would use is under the real home")
    victim = tmp_path / "Anna Rossi"
    (victim / "Transfer curves").mkdir(parents=True)
    (victim / "Transfer curves" / "run.json").write_text("{}", encoding="utf-8")
    trash_dir.mkdir(parents=True, exist_ok=True)
    if victim.stat().st_dev != trash_dir.stat().st_dev:
        pytest.skip("the folder is on another filesystem than the fake home's trash")

    moved, reason = trash.move_to_trash(victim)

    assert moved, reason
    assert not victim.exists()
    kept = [
        p for p in (trash_dir / "files").iterdir() if p.name.startswith("Anna Rossi")
    ]
    assert len(kept) == 1
    assert (kept[0] / "Transfer curves" / "run.json").read_text(
        encoding="utf-8"
    ) == "{}"
    assert (trash_dir / "info" / f"{kept[0].name}.trashinfo").is_file()


def test_a_missing_folder_is_refused_with_a_reason(tmp_path: Path) -> None:
    moved, reason = trash.move_to_trash(tmp_path / "not there")
    assert moved is False and reason != ""
