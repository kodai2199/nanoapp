"""`python -m nanoapp.shots` draws named views off-screen to PNG files (M4 spec, F11)."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

SIZE = "640x480"


def run(
    *args: str, tmp_path: Path, timeout: int = 180
) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen"}
    return subprocess.run(
        [sys.executable, "-m", "nanoapp.shots", *args],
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

    from nanoapp.shots import _is_flat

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
    "start-nogroups",
    "start-filter-none",
    "group",
    "finder",
    "card-menu",
    "user-menu",
    "settings",
    "new-group",
    "remove-group",
    "warning",
    "new-user",
    "remove-user",
    "finder-query",
    "settings-message",
)


def test_every_app_view_is_drawn_in_light_and_dark(
    qapp: object, tmp_path: Path
) -> None:
    from PySide6.QtGui import QImage

    out = tmp_path / "pictures"
    done = run(str(out), "--only", *APP_VIEWS, "--size", "960x600", tmp_path=tmp_path)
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


def test_the_sample_folder_has_users_with_different_runs_and_nested_groups(
    qapp: object, tmp_path: Path
) -> None:
    from nanoapp.shots import _build_sample
    from nanoapp_core.workspace import Workspace

    _build_sample(tmp_path, "dark", "en")
    workspace = Workspace(tmp_path)
    users = workspace.users()
    assert [u.profile.name for u in users] == [
        "Anna Rossi",
        "Bruno Verdi",
        "Chiara Neri",
    ]
    assert {u.profile.theme for u in users} == {"dark"}
    counts = [workspace.stats(u.folder).count for u in users]
    assert len(set(counts)) == 3 and counts[2] == 0
    groups = workspace.groups(users[0])
    assert "Graphene FETs/Transfer curves" in groups and "MoS₂ pilot" in groups
    assert counts[0] == 14


def test_the_pictures_are_drawn_with_the_shipped_inter(
    qapp: object, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from PySide6.QtGui import QFont, QFontDatabase, QFontInfo

    from nanoapp import shots

    seen: list[str] = []

    def draw(*_: object, **__: object) -> None:
        seen.append(QFontInfo(QFont("Inter")).family())
        seen.append(str("Inter" in QFontDatabase.families()))

    monkeypatch.setattr(shots, "_draw_app", draw)
    shots.main([str(tmp_path), "--only", "start"])
    assert seen[:2] == ["Inter", "True"]


def test_the_user_menu_picture_shows_a_users_menu() -> None:
    from nanoapp import shots

    view = shots.VIEWS["user-menu"]
    assert (
        "focus:userRow" in view.steps
        and view.steps[-1] == "menu"
        and view.dialog == "menu"
    )


def test_the_new_pictures_say_what_they_show() -> None:
    from nanoapp import shots

    new_user = shots.VIEWS["new-user"]
    assert new_user.dialog == "newUserDialog" and "ctrl+u" in new_user.steps
    remove = shots.VIEWS["remove-user"]
    assert remove.dialog == "removeUserDialog" and remove.steps[-1] == "delete"
    query = shots.VIEWS["finder-query"]
    assert query.dialog == "finder" and any(s.startswith("type:") for s in query.steps)
    message = shots.VIEWS["settings-message"]
    assert message.dialog == "settingsSheet" and "refuse-folder" in message.steps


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
    "settings",
)


def test_every_state_of_the_bench_screen_has_a_picture() -> None:
    from nanoapp import _bench_fake as bench_fake, shots

    for state in bench_fake.STATES:
        name = "bench" if state == "ready" else f"bench-{state}"
        assert name in BENCH_VIEWS and name in shots.VIEWS, state
        assert shots.VIEWS[name].bench == state, name


def test_every_bench_view_is_drawn_in_each_scheme_and_language(
    qapp: object, tmp_path: Path
) -> None:
    from PySide6.QtGui import QImage

    from nanoapp import shots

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
    from nanoapp import shots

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

    from nanoapp import shots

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
