"""`python -m tools.shots` draws named views off-screen to PNG files (M4 spec, F11)."""

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent.parent


def run(
    *args: str, tmp_path: Path, timeout: int = 180
) -> subprocess.CompletedProcess[str]:
    # `tools` is a folder of the repo, not an installed package: the child runs in tmp_path.
    env = {
        **os.environ,
        "QT_QPA_PLATFORM": "offscreen",
        "PYTHONPATH": os.pathsep.join([str(REPO), os.environ.get("PYTHONPATH", "")]),
    }
    return subprocess.run(
        [sys.executable, "-m", "tools.shots", *args],
        env=env,
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


def test_the_pictures_are_drawn_with_the_shipped_inter(
    qapp: object, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from PySide6.QtGui import QFont, QFontDatabase, QFontInfo

    from tools import shots

    seen: list[str] = []

    def draw(*_: object, **__: object) -> None:
        seen.append(QFontInfo(QFont("Inter")).family())
        seen.append(str("Inter" in QFontDatabase.families()))

    monkeypatch.setattr(shots, "_draw_app", draw)
    shots.main([str(tmp_path), "--only", "start"])
    assert seen[:2] == ["Inter", "True"]


APP_VIEWS = (
    "start start-empty start-noprojects start-filter-none project finder card-menu user-menu "
    "settings new-project remove-project warning new-user remove-user finder-query settings-message "
    "settings-data settings-plugins settings-plugin-menu settings-health"
).split()


INSTRUMENTS_VIEWS = (
    "instruments instruments-attention instruments-empty instruments-nodriver instruments-opening instruments-add instruments-menu "
    "instruments-zeroing instruments-zeroing-long instruments-stuck "
    "instruments-problem instruments-incomplete instruments-preparing instruments-notsafe instruments-back instruments-needs "
    "instruments-lists instruments-lists-empty instruments-lockin-form instruments-lockin instruments-inrun "
    "settings"
).split()


RUNS_VIEWS = (
    "runs runs-empty runs-loading runs-filter-none runs-menu runs-trash runs-refused runs-all runs-"
    "selected runs-selected-menu runs-edit runs-move runs-move-refused run-open run-open-failed run-"
    "open-notsafe run-open-interrupted sections"
).split()


RUN_FORM_VIEWS = (
    "experiments experiments-none experiments-preparing run-form run-form-wrong run-form-blocked "
    "run-form-away run-lockin-form run-lockin-wires run-lockin-sweep run-confirm-form run-starting "
    "run-running run-running-noprogress"
).split()


RUN_VIEWS = (
    "run-paused run-stopping run-making-safe run-done run-stopped run-failed run-notsafe run-lost "
    "run-awake run-nosave run-done-kept run-family run-curves run-map run-map-symmetric"
).split()


QUEUE_VIEWS = (
    "queue queue-holds queue-idle queue-held-stopped queue-held-failed queue-held-refused "
    "queue-held-notsafe queue-held-point queue-confirm series series-wait leaving-run leaving-queue "
    "leaving-stopping leaving-stuck leaving-kept"
).split()


# (views, window size or None for the tool's own, timeout): the pictures are slow, a shared runner more so
VIEW_SETS = {
    "app": (APP_VIEWS, "1024x768", 600),
    "instruments": (INSTRUMENTS_VIEWS, "1280x800", 900),
    "runs": (RUNS_VIEWS, None, 2400),
    "run-form": (RUN_FORM_VIEWS, None, 2400),
    "run": (RUN_VIEWS, None, 2400),
    "queue": (QUEUE_VIEWS, None, 2400),
}


@pytest.mark.parametrize("kind", VIEW_SETS)
def test_every_view_is_drawn_in_each_scheme_and_language(
    qapp: object, tmp_path: Path, kind: str
) -> None:
    from PySide6.QtGui import QImage

    from tools import shots

    views, size, timeout = VIEW_SETS[kind]
    out = tmp_path / "pictures"
    extra = ("--size", size) if size else ()
    done = run(str(out), "--only", *views, *extra, tmp_path=tmp_path, timeout=timeout)
    assert done.returncode == 0, done.stderr
    assert sorted(p.name for p in out.iterdir()) == sorted(
        f"{view}-{scheme}-{language}.png"
        for view in views
        for scheme in ("light", "dark")
        for language in ("en", "it")
    )
    images = {}
    for view in views:
        for scheme in ("light", "dark"):
            image = QImage(str(out / f"{view}-{scheme}-en.png"))
            assert not shots._is_flat(image), f"{view}-{scheme}: blank picture"
            if size:
                assert f"{image.width()}x{image.height()}" == size
            images[view, scheme] = image
            assert image != QImage(str(out / f"{view}-{scheme}-it.png")), (
                f"{view} not translated"
            )
        assert images[view, "light"] != images[view, "dark"]
    for scheme in ("light", "dark"):  # every view shows something of its own
        shown = [images[view, scheme] for view in views]
        assert all(a != b for i, a in enumerate(shown) for b in shown[i + 1 :])


@pytest.fixture
def steady_tmp(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A temp folder of its own, and a short wait, for the steady sample folder's lock."""
    from tools import shots

    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    monkeypatch.setattr(shots, "_STEADY_WAIT", 0.6)
    return tmp_path / "nanoapp-sample"


def _leave_lock(work: Path, owner: str | None) -> None:
    work.mkdir()
    (work / "left-over.txt").write_text("sample data")
    (work / "sub").mkdir()
    (work / "sub" / "deep.txt").write_text("more")
    if owner is not None:
        (work / ".owner").write_text(owner)


def _dead_pid() -> int:
    child = subprocess.Popen([sys.executable, "-c", "pass"])
    child.wait()
    return child.pid


def test_a_steady_folder_left_by_a_dead_tool_is_taken_over(steady_tmp: Path) -> None:
    from tools import shots

    _leave_lock(steady_tmp, f"{_dead_pid()} 12345")
    with shots._sample_folder(True) as work:
        assert work == steady_tmp
        assert sorted(p.name for p in work.iterdir()) == [".owner"]
    assert not steady_tmp.exists()


def test_a_steady_folder_whose_pid_was_reused_is_taken_over(steady_tmp: Path) -> None:
    from tools import shots

    _leave_lock(steady_tmp, f"{os.getppid()} not-its-start")
    with shots._sample_folder(True) as work:
        assert not (work / "left-over.txt").exists()


def test_a_steady_folder_of_a_live_tool_makes_the_next_one_wait(
    steady_tmp: Path,
) -> None:
    from tools import shots

    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        for pid in (os.getppid(), child.pid):
            _leave_lock(steady_tmp, f"{pid} {shots._process_start(pid)}")
            with pytest.raises(shots.ShotTimeout, match="held by another picture tool"):
                shots._sample_folder(True).__enter__()
            assert (steady_tmp / "left-over.txt").exists()
            shutil.rmtree(steady_tmp)
    finally:
        child.kill()
        child.wait()


def test_a_steady_folder_with_no_owner_is_taken_over_once_older_than_the_wait(
    steady_tmp: Path,
) -> None:
    from tools import shots

    _leave_lock(steady_tmp, None)
    assert not shots._lock_is_stale(steady_tmp)  # young: its tool may still be starting
    old = time.time() - 10
    os.utime(steady_tmp, (old, old))
    with shots._sample_folder(True) as work:
        assert not (work / "left-over.txt").exists()
