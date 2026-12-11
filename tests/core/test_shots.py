"""`python -m tools.shots` draws named views off-screen to PNG files (M4 spec, F11)."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

SIZE = "640x480"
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


def test_the_gallery_is_drawn_light_and_dark(qapp: object, tmp_path: Path) -> None:
    from PySide6.QtGui import QImage

    out = tmp_path / "pictures"
    done = run(str(out), "--only", "gallery", "--size", SIZE, tmp_path=tmp_path)
    assert done.returncode == 0, done.stderr
    images = {}
    for scheme in ("light", "dark"):
        path = out / f"gallery-{scheme}-en.png"
        assert path.is_file()
        image = QImage(str(path))
        assert not image.isNull()
        assert (image.width(), image.height()) == (640, 480)
        images[scheme] = image
    assert images["light"] != images["dark"]
    assert sorted(p.name for p in out.iterdir()) == [
        "gallery-dark-en.png",
        "gallery-dark-it.png",
        "gallery-light-en.png",
        "gallery-light-it.png",
    ]
    # the same view in the other language is another picture
    assert QImage(str(out / "gallery-light-it.png")) != images["light"]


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


def test_the_dialogs_view_shows_both_dialogs_over_the_gallery(
    qapp: object, tmp_path: Path
) -> None:
    from PySide6.QtGui import QImage

    out = tmp_path / "pictures"
    done = run(
        str(out), "--only", "dialogs", "gallery", "--size", SIZE, tmp_path=tmp_path
    )
    assert done.returncode == 0, done.stderr
    names = sorted(p.name for p in out.iterdir())
    assert names == [
        "dialogs-dark-en.png",
        "dialogs-dark-it.png",
        "dialogs-light-en.png",
        "dialogs-light-it.png",
        "gallery-dark-en.png",
        "gallery-dark-it.png",
        "gallery-light-en.png",
        "gallery-light-it.png",
    ]
    for scheme in ("light", "dark"):
        with_dialogs = QImage(str(out / f"dialogs-{scheme}-en.png"))
        plain = QImage(str(out / f"gallery-{scheme}-en.png"))
        assert with_dialogs.size() == plain.size()
        assert with_dialogs != plain
        # The scrim darkens the page: the corner of the picture is not the page colour any more.
        assert with_dialogs.pixelColor(2, 2) != plain.pixelColor(2, 2)


APP_VIEWS = (
    "start",
    "start-empty",
    "start-noprojects",
    "start-filter-none",
    "project",
    "finder",
    "card-menu",
    "user-menu",
    "settings",
    "new-project",
    "remove-project",
    "warning",
    "new-user",
    "remove-user",
    "finder-query",
    "settings-message",
    "settings-data",
    "settings-plugins",
    "settings-plugin-menu",
    "settings-doctor",
    "settings-updates",
)


def test_every_app_view_is_drawn_in_light_and_dark(
    qapp: object, tmp_path: Path
) -> None:
    from PySide6.QtGui import QImage

    out = tmp_path / "pictures"
    # about 90 s on a fast machine; a shared Windows runner beside other workers takes far longer
    done = run(
        str(out),
        "--only",
        *APP_VIEWS,
        "--size",
        "960x600",
        tmp_path=tmp_path,
        timeout=600,
    )
    assert done.returncode == 0, done.stderr
    assert sorted(p.name for p in out.iterdir()) == sorted(
        f"{view}-{scheme}-{language}.png"
        for view in APP_VIEWS
        for scheme in ("light", "dark")
        for language in ("en", "it")
    )
    images = {}
    for view in APP_VIEWS:
        for scheme in ("light", "dark"):
            image = QImage(str(out / f"{view}-{scheme}-en.png"))
            assert (image.width(), image.height()) == (960, 600)
            images[view, scheme] = image
        assert images[view, "light"] != images[view, "dark"]
        italian = QImage(str(out / f"{view}-light-it.png"))
        assert italian.size() == images[view, "light"].size()
        assert italian != images[view, "light"], f"{view} is not translated"
    # The views really show different screens and dialogs.
    for scheme in ("light", "dark"):
        shown = [images[view, scheme] for view in APP_VIEWS]
        assert all(a != b for i, a in enumerate(shown) for b in shown[i + 1 :])


def test_the_sample_folder_has_users_with_different_runs_and_projects(
    qapp: object, tmp_path: Path
) -> None:
    from tools.shots import _build_sample
    from nanoapp_core.datafolder import DataFolder

    _build_sample(tmp_path, "dark", "en")
    data_folder = DataFolder(tmp_path)
    users = data_folder.users()
    assert [u.settings.name for u in users] == [
        "Anna Rossi",
        "Bruno Verdi",
        "Chiara Neri",
    ]
    assert {u.settings.theme for u in users} == {"dark"}
    counts = [data_folder.stats(u.folder).count for u in users]
    assert len(set(counts)) == 3 and counts[2] == 0
    projects = data_folder.projects(users[0])
    assert "Graphene FETs · transfer" in projects and "MoS₂ pilot" in projects
    assert counts[0] == 14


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


def test_the_user_menu_picture_shows_a_users_menu() -> None:
    from tools import shots

    view = shots.VIEWS["user-menu"]
    assert (
        "focus:userRow" in view.steps
        and view.steps[-1] == "menu"
        and view.dialog == "menu"
    )


def test_the_new_pictures_say_what_they_show() -> None:
    from tools import shots

    new_user = shots.VIEWS["new-user"]
    assert new_user.dialog == "newUserDialog" and "ctrl+u" in new_user.steps
    remove = shots.VIEWS["remove-user"]
    assert remove.dialog == "removeUserDialog" and remove.steps[-1] == "delete"
    query = shots.VIEWS["finder-query"]
    assert query.dialog == "finder" and any(s.startswith("type:") for s in query.steps)
    message = shots.VIEWS["settings-message"]
    assert message.dialog == "settingsSheet" and "refuse-folder" in message.steps
    for page in ("plugins", "doctor", "updates"):
        view = shots.VIEWS[f"settings-{page}"]
        assert view.dialog == "settingsSheet" and f"section:{page}" in view.steps
        assert (
            view.settings == page
        )  # the bridges answer from fakes: no network, no real plugin
    assert shots.VIEWS["settings-data"].steps[-1] == "section:data"
    assert shots.VIEWS["settings-plugin-menu"].dialog == "pluginMenu"


BENCH_VIEWS = (
    "bench",
    "bench-attention",
    "bench-empty",
    "bench-nodriver",
    "bench-opening",
    "bench-add",
    "bench-menu",
    "bench-warning",
    "bench-accepted",
    "bench-walking",
    "bench-missing",
    "bench-zeroing",
    "bench-zeroing-long",
    "bench-stuck",
    "bench-away",
    "bench-problem",
    "bench-incomplete",
    "bench-preparing",
    "bench-notsafe",
    "bench-back",
    "bench-needs",
    "bench-sim-off",
    "bench-lists",
    "bench-lists-empty",
    "bench-lockin-form",
    "bench-zero-kind",
    "bench-inrun",
    "settings",
)


def test_the_bench_in_a_run_has_a_picture_of_the_run_fakes_running_state() -> None:
    from tools import shots

    view = shots.VIEWS["bench-inrun"]
    assert isinstance(view, shots.AppView)
    assert view.run == "running" and view.steps == ("enter",)  # the Bench section
    assert view.bench == "inrun"  # the ready bench, lent to the run
    # the run's own view of the state stays the first one, as the run views test wants
    names = [n for n, v in shots.VIEWS.items() if getattr(v, "run", "") == "running"]
    assert names[0] == "run-running"


def test_every_state_of_the_bench_screen_has_a_picture() -> None:
    from tools import shots
    from tools.fakes import bench as bench_fake

    for state in bench_fake.STATES:
        name = "bench" if state == "ready" else f"bench-{state}"
        assert name in BENCH_VIEWS and name in shots.VIEWS, state
        assert shots.VIEWS[name].bench == state, name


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


def test_every_bench_view_is_drawn_in_each_scheme_and_language(
    qapp: object, tmp_path: Path
) -> None:
    from PySide6.QtGui import QImage

    from tools import shots

    assert set(BENCH_VIEWS) <= set(shots.VIEWS)
    out = tmp_path / "pictures"
    done = run(
        str(out),
        "--only",
        *BENCH_VIEWS,
        "--size",
        "1280x800",
        tmp_path=tmp_path,
        timeout=900,
    )
    assert done.returncode == 0, done.stderr
    # A wait that runs out is a named problem, so a non-zero exit above names the view.
    # No limit on the time here: a shared CI runner is several times slower than a desk.
    assert sorted(p.name for p in out.iterdir()) == sorted(
        f"{view}-{scheme}-{language}.png"
        for view in BENCH_VIEWS
        for scheme in ("light", "dark")
        for language in ("en", "it")
    )
    images = {}
    for view in BENCH_VIEWS:
        for scheme in ("light", "dark"):
            image = QImage(str(out / f"{view}-{scheme}-en.png"))
            assert (image.width(), image.height()) == (1280, 800), (view, scheme)
            assert not shots._is_flat(image), f"{view}-{scheme}: a blank picture"
            images[view, scheme] = image
            assert image != QImage(str(out / f"{view}-{scheme}-it.png")), (
                f"{view} not translated"
            )
        assert images[view, "light"] != images[view, "dark"]
    # Every view shows something of its own.
    for scheme in ("light", "dark"):
        shown = [images[view, scheme] for view in BENCH_VIEWS]
        assert all(a != b for i, a in enumerate(shown) for b in shown[i + 1 :])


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


RUN_PART_VIEWS = ("parts-plot", "parts-run")


def test_the_plot_and_run_parts_are_drawn_in_each_scheme_and_language(
    qapp: object, tmp_path: Path
) -> None:
    from PySide6.QtGui import QImage

    from tools import shots

    assert set(RUN_PART_VIEWS) <= set(shots.VIEWS)
    out = tmp_path / "pictures"
    done = run(str(out), "--only", *RUN_PART_VIEWS, tmp_path=tmp_path, timeout=600)
    assert done.returncode == 0, done.stderr
    assert sorted(p.name for p in out.iterdir()) == sorted(
        f"{view}-{scheme}-{language}.png"
        for view in RUN_PART_VIEWS
        for scheme in ("light", "dark")
        for language in ("en", "it")
    )
    for view in RUN_PART_VIEWS:
        for scheme in ("light", "dark"):
            image = QImage(str(out / f"{view}-{scheme}-en.png"))
            assert not shots._is_flat(image), f"{view}-{scheme}: blank picture"
            assert image != QImage(str(out / f"{view}-{scheme}-it.png")), (
                f"{view}-{scheme}: not translated"
            )
        assert QImage(str(out / f"{view}-light-en.png")) != QImage(
            str(out / f"{view}-dark-en.png")
        )


RUNS_VIEWS = (
    "runs",
    "runs-empty",
    "runs-loading",
    "runs-filter-none",
    "runs-menu",
    "runs-trash",
    "runs-refused",
    "runs-all",
    "runs-selected",
    "runs-selected-menu",
    "runs-edit",
    "runs-move",
    "runs-move-refused",
    "run-open",
    "run-open-failed",
    "run-open-notsafe",
    "run-open-interrupted",
    "sections",
)


def test_the_runs_views_say_what_they_show() -> None:
    from tools import shots

    for name in RUNS_VIEWS:
        view = shots.VIEWS[name]
        assert isinstance(view, shots.AppView) and view.runs, name
        assert view.steps[:2] == ("enter", "3"), name
    assert shots.VIEWS["runs-empty"].runs == "empty"
    assert shots.VIEWS["runs-loading"].runs == "loading"
    assert shots.VIEWS["runs-refused"].runs == "refused"
    assert shots.VIEWS["runs-menu"].dialog == "runMenu"
    assert shots.VIEWS["runs-trash"].dialog == "trashRunDialog"
    assert "focus:detailsButton" in shots.VIEWS["run-open-failed"].steps
    assert shots.VIEWS["sections"].steps[-1] == "left"


def test_the_runs_fake_writes_runs_of_every_ending_and_puts_the_bridge_back(
    tmp_path: Path,
) -> None:
    from tools.fakes import runs as runs_fake
    from nanoapp.bridges import trash
    from nanoapp.bridges.runs import bridge as runs_module

    project = tmp_path / "g"
    project.mkdir()
    runs_fake.write(project, "list")
    records = [
        json.loads((folder / "run.json").read_text(encoding="utf-8"))
        for folder in sorted(project.glob("run-*"))
    ]
    assert len(records) == 8
    assert {r["state"] for r in records} == {"done", "aborted", "failed", "running"}
    assert any(r["source"]["bench"]["safe"] is False for r in records)
    assert any(r["source"]["bench"]["instruments"][0]["simulated"] for r in records)
    with pytest.raises(FileExistsError):  # nothing is removed to make room
        runs_fake.write(project, "list")
    assert len(list(project.glob("run-*"))) == 8
    fresh = tmp_path / "fresh"
    fresh.mkdir()
    runs_fake.write(fresh, "empty")
    assert list(fresh.glob("run-*")) == []
    real_read, real_trash = runs_module._read_list, trash.move_to_trash
    for kind in ("loading", "refused"):
        undo = runs_fake.install(kind)
        assert (runs_module._read_list, trash.move_to_trash) != (real_read, real_trash)
        undo()
        assert (runs_module._read_list, trash.move_to_trash) == (real_read, real_trash)


def test_every_runs_view_is_drawn_in_each_scheme_and_language(
    qapp: object, tmp_path: Path
) -> None:
    from PySide6.QtGui import QImage

    from tools import shots

    out = tmp_path / "pictures"
    done = run(str(out), "--only", *RUNS_VIEWS, tmp_path=tmp_path, timeout=2400)
    assert done.returncode == 0, done.stderr
    assert sorted(p.name for p in out.iterdir()) == sorted(
        f"{view}-{scheme}-{language}.png"
        for view in RUNS_VIEWS
        for scheme in ("light", "dark")
        for language in ("en", "it")
    )
    images = {}
    for view in RUNS_VIEWS:
        for scheme in ("light", "dark"):
            image = QImage(str(out / f"{view}-{scheme}-en.png"))
            assert not shots._is_flat(image), f"{view}-{scheme}: blank picture"
            images[view, scheme] = image
            assert image != QImage(str(out / f"{view}-{scheme}-it.png")), (
                f"{view} not translated"
            )
        assert images[view, "light"] != images[view, "dark"]
    for scheme in ("light", "dark"):
        shown = [images[view, scheme] for view in RUNS_VIEWS]
        assert all(a != b for i, a in enumerate(shown) for b in shown[i + 1 :])


RUN_VIEWS = (
    "experiments experiments-none experiments-preparing "
    "run-form run-form-wrong run-form-blocked run-form-away run-lockin-form run-confirm-form run-starting run-running "
    "run-running-noprogress run-paused run-stopping run-making-safe run-done run-stopped "
    "run-failed run-notsafe run-lost run-awake run-nosave "
    "queue queue-holds queue-idle queue-held-stopped queue-held-failed queue-held-refused "
    "queue-held-notsafe queue-held-point series series-wait "
    "leaving-run leaving-queue leaving-stopping leaving-stuck "
    "run-done-kept queue-confirm leaving-kept run-family run-curves run-map run-map-symmetric"
).split()


def test_every_state_of_the_run_fake_has_a_picture() -> None:
    from tools import shots
    from tools.fakes import run as run_fake

    for state in run_fake.STATES:
        views = [n for n, v in shots.VIEWS.items() if getattr(v, "run", "") == state]
        assert views, state
        assert views[0] in RUN_VIEWS, (state, views)
    assert set(RUN_VIEWS) <= set(shots.VIEWS)
    assert len(RUN_VIEWS) == len(set(RUN_VIEWS)) == len(run_fake.STATES) + 2


def test_the_run_views_say_what_they_show() -> None:
    from tools import shots

    for name in RUN_VIEWS:
        view = shots.VIEWS[name]
        assert isinstance(view, shots.AppView) and view.run, name
        assert view.steps[:2] == ("enter", "2"), name
    assert shots.VIEWS["experiments"].run == "list"
    assert shots.VIEWS["run-form"].steps[-1] == "page"
    assert "click:detailsButton" in shots.VIEWS["run-failed"].steps
    assert shots.VIEWS["series"].dialog == "seriesDialog"
    assert shots.VIEWS["series"].run == "form"
    assert shots.VIEWS["series-wait"].dialog == "seriesDialog"
    assert "click:seriesWaitBetween" in shots.VIEWS["series-wait"].steps
    assert shots.VIEWS["queue-held-refused"].run == "queue-held-refused"
    for name in ("leaving-run", "leaving-queue", "leaving-stopping", "leaving-stuck"):
        view = shots.VIEWS[name]
        assert view.dialog == "leavingSheet" and view.steps[-1] == "leave", name


def test_every_run_view_is_drawn_in_each_scheme_and_language(
    qapp: object, tmp_path: Path
) -> None:
    from PySide6.QtGui import QImage

    from tools import shots

    out = tmp_path / "pictures"
    done = run(str(out), "--only", *RUN_VIEWS, tmp_path=tmp_path, timeout=3000)
    assert done.returncode == 0, done.stderr
    assert sorted(p.name for p in out.iterdir()) == sorted(
        f"{view}-{scheme}-{language}.png"
        for view in RUN_VIEWS
        for scheme in ("light", "dark")
        for language in ("en", "it")
    )
    images = {}
    for view in RUN_VIEWS:
        for scheme in ("light", "dark"):
            image = QImage(str(out / f"{view}-{scheme}-en.png"))
            assert not shots._is_flat(image), f"{view}-{scheme}: blank picture"
            images[view, scheme] = image
            assert image != QImage(str(out / f"{view}-{scheme}-it.png")), (
                f"{view} not translated"
            )
        assert images[view, "light"] != images[view, "dark"]
    for scheme in ("light", "dark"):
        shown = [images[view, scheme] for view in RUN_VIEWS]
        assert all(a != b for i, a in enumerate(shown) for b in shown[i + 1 :])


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
