"""`python -m tools.shots` draws named views off-screen to PNG files (M4 spec, F11)."""

import os
import subprocess
import sys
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


def test_an_unknown_view_is_refused(tmp_path: Path) -> None:
    done = run(str(tmp_path / "out"), "--only", "nothing", tmp_path=tmp_path)
    assert done.returncode == 2
    assert "nothing" in done.stderr
    assert not (tmp_path / "out").exists()


def test_a_flat_picture_is_detected(qapp: object) -> None:
    from PySide6.QtGui import QColor, QImage

    from tools.shots import _is_flat

    flat = QImage(20, 20, QImage.Format.Format_ARGB32)
    flat.fill(QColor("#123456"))
    assert _is_flat(flat)
    flat.setPixelColor(10, 10, QColor("#ffffff"))
    assert not _is_flat(flat)
    assert _is_flat(QImage())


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


def test_a_click_on_an_item_below_a_small_window_scrolls_to_it(
    qapp: object, tmp_path: Path
) -> None:
    """`bench-warning` clicks a button the 960x600 window shows only once the page has scrolled."""
    from PySide6.QtGui import QImage

    out = tmp_path / "pictures"
    done = run(
        str(out), "--only", "bench-warning", "--size", "960x600", tmp_path=tmp_path
    )
    assert done.returncode == 0, done.stderr
    assert sorted(p.name for p in out.iterdir()) == sorted(
        f"bench-warning-{scheme}-{language}.png"
        for scheme in ("light", "dark")
        for language in ("en", "it")
    )
    image = QImage(str(out / "bench-warning-light-en.png"))
    assert (image.width(), image.height()) == (960, 600)


def test_a_step_that_finds_nothing_fails_naming_the_step() -> None:
    """A click or a focus on an item that is not there was silent; now it stops the picture."""
    from tools import shots

    class Empty:
        def contentItem(self) -> object:  # noqa: N802
            from PySide6.QtQuick import QQuickItem

            return QQuickItem()

    for step in ("click:noSuchItem", "focus:noSuchItem"):
        with pytest.raises(shots.ShotTimeout, match=step):
            shots._step(Empty(), step)


def test_a_steady_sample_folder_has_the_same_path_every_time(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tools import shots

    monkeypatch.setattr(shots.tempfile, "gettempdir", lambda: str(tmp_path))
    with shots._sample_folder(True) as first:
        assert first == tmp_path / "nanoapp-sample" and first.is_dir()
        monkeypatch.setattr(shots, "_STEADY_WAIT", 0.3)
        with pytest.raises(shots.ShotTimeout, match="held by another"):
            with shots._sample_folder(True):
                pass  # the folder is the lock: a second tool waits, then says so
    assert not first.exists()
    with shots._sample_folder(True) as second:
        assert second == first
    with shots._sample_folder(False) as loose:
        assert loose != first and loose.name.startswith("nanoapp-sample-")


def test_the_picture_tool_has_every_curve_draw_its_points_before_the_grab(
    qapp: object,
) -> None:
    """A feed draws on a timer: with the points in, a family may still hold its earlier lines and marks."""
    from types import SimpleNamespace

    from tools import shots
    from nanoapp.plot import CurvesFeed

    family = CurvesFeed("vds", ["ids"], by="vg")
    family.append_rows(
        [
            {"vds": 0.1 * n, "vg": gate, "ids": gate * n * 1e-6}
            for gate in (1.0, 2.0, 3.0)
            for n in range(1, 21)
        ]
    )
    feeds = [s["feed"] for s in family.series()]
    assert len(feeds) == 3
    assert all(feed._timer.isActive() for feed in feeds)
    shots._draw_plots(
        SimpleNamespace(plots=[{"feed": family.feed, "series": family.series()}])
    )
    assert not any(feed._timer.isActive() for feed in feeds)
    assert [(feed.count, feed.drawn, feed.pending) for feed in feeds] == [
        (20, 20, 0)
    ] * 3


APP_VIEWS = (
    "start start-empty start-noprojects start-filter-none project finder card-menu user-menu "
    "settings new-project remove-project warning new-user remove-user finder-query settings-message "
    "settings-data settings-plugins settings-plugin-menu settings-health"
).split()


BENCH_VIEWS = (
    "bench bench-attention bench-empty bench-nodriver bench-opening bench-add bench-menu bench- "
    "warning bench-accepted bench-walking bench-missing bench-zeroing bench-zeroing-long bench-stuck "
    "bench-away bench-problem bench-incomplete bench-preparing bench-notsafe bench-back bench-needs "
    "bench-sim-off bench-lists bench-lists-empty bench-lockin-form bench-zero-kind bench-inrun "
    "settings"
).split()


RUNS_VIEWS = (
    "runs runs-empty runs-loading runs-filter-none runs-menu runs-trash runs-refused runs-all runs- "
    "selected runs-selected-menu runs-edit runs-move runs-move-refused run-open run-open-failed run- "
    "open-notsafe run-open-interrupted sections"
).split()


RUN_VIEWS = (
    "experiments experiments-none experiments-preparing run-form run-form-wrong run-form-blocked "
    "run-form-away run-lockin-form run-confirm-form run-starting run-running run-running-noprogress "
    "run-paused run-stopping run-making-safe run-done run-stopped run-failed run-notsafe run-lost "
    "run-awake run-nosave queue queue-holds queue-idle queue-held-stopped queue-held-failed queue- "
    "held-refused queue-held-notsafe queue-held-point series series-wait leaving-run leaving-queue "
    "leaving-stopping leaving-stuck run-done-kept queue-confirm leaving-kept run-family run-curves "
    "run-map run-map-symmetric"
).split()


# (views, window size or None for the tool's own, timeout): the pictures are slow, a shared runner more so
VIEW_SETS = {
    "app": (APP_VIEWS, "960x600", 600),
    "bench": (BENCH_VIEWS, "1280x800", 900),
    "runs": (RUNS_VIEWS, None, 2400),
    "run": (RUN_VIEWS, None, 3000),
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
