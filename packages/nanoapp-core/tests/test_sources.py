"""Plugin sources: the record `plugins.toml`, add from a folder or Git, update, remove, forget, hide."""

import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

from nanoapp_core import sources
from nanoapp_core.sources import Source, SourceError

PLUGIN = Path(__file__).parent / "plugins" / "pulse-check"
needs_git = pytest.mark.skipif(
    shutil.which("git") is None, reason="git is not installed"
)


def git(folder: Path, *args: str) -> str:
    done = subprocess.run(
        [
            "git",
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.com",
            "-c",
            "commit.gpgsign=false",
            "-c",
            "tag.gpgsign=false",
            *args,
        ],
        cwd=folder,
        check=True,
        capture_output=True,
        encoding="utf-8",
    )
    return done.stdout.strip()


def make_plugin(folder: Path) -> Path:
    shutil.copytree(
        PLUGIN, folder, ignore=shutil.ignore_patterns(".venv", "__pycache__")
    )
    return folder


class Remote:
    """A local bare repository, fed from a working folder."""

    def __init__(self, root: Path):
        self.work = make_plugin(root / "work")
        self.bare = root / "remote.git"
        git(self.work, "init", "-q", "-b", "main")
        git(self.work, "add", "-A")
        git(self.work, "commit", "-q", "-m", "first")
        git(self.work, "tag", "v1.0")
        git(root, "clone", "-q", "--bare", str(self.work), str(self.bare))
        git(self.work, "remote", "add", "origin", str(self.bare))

    @property
    def url(self) -> str:
        return str(self.bare)

    def release(self, tag: str, *, text: str = "", broken: bool = False) -> None:
        """Commit a change on main, tag it and push both."""
        (self.work / "notes.txt").write_text(text or tag, encoding="utf-8")
        if broken:
            (self.work / "pyproject.toml").write_text("[project\n", encoding="utf-8")
        git(self.work, "add", "-A")
        git(self.work, "commit", "-q", "-m", tag)
        git(self.work, "tag", tag)
        git(self.work, "push", "-q", "origin", "main", "--tags")


@pytest.fixture
def settings(tmp_path: Path) -> Path:
    folder = tmp_path / "settings"
    folder.mkdir()
    return folder


@pytest.fixture
def remote(tmp_path: Path) -> Remote:
    return Remote(tmp_path)


def head(source: Source) -> str:
    return git(source.path, "rev-parse", "HEAD")


def leftovers(settings: Path) -> list[str]:
    """Everything under `<settings>/plugins`, as relative names."""
    root = settings / "plugins"
    if not root.exists():
        return []
    return sorted(path.relative_to(root).as_posix() for path in root.rglob("*"))


def rmtree(path: Path) -> None:
    """`shutil.rmtree` that also removes Git's read-only object files (Windows refuses them)."""

    def writable(function, name, error) -> None:
        os.chmod(name, 0o700)
        function(name)

    shutil.rmtree(path, onexc=writable)


def trashing(moved: list[Path]):
    def trash(path: Path) -> tuple[bool, str]:
        moved.append(path)
        rmtree(path)
        return True, ""

    return trash


# --- the record -------------------------------------------------------------------------


def test_nothing_is_on_record_before_anything_is_added(settings: Path) -> None:
    assert sources.read(settings) == []
    assert sources.read(settings / "missing") == []


def test_a_damaged_record_reads_as_empty_and_is_kept_when_written_over(
    settings: Path, tmp_path: Path
) -> None:
    sources.record_path(settings).write_text("[[plugin\nbroken", encoding="utf-8")
    assert sources.read(settings) == []
    folder = make_plugin(tmp_path / "mine")
    sources.add_folder(settings, folder)
    assert sources.read(settings) == [Source("folder", folder)]
    kept = settings / "plugins.toml.damaged"
    assert kept.read_text(encoding="utf-8") == "[[plugin\nbroken"


def test_rows_that_cannot_be_used_are_skipped(settings: Path) -> None:
    sources.record_path(settings).write_text(
        '[[plugin]]\nkind = "other"\npath = "/x"\n\n[[plugin]]\nkind = "folder"\n\n'
        '[[plugin]]\nkind = "folder"\npath = "/ok"\nhidden = true\n',
        encoding="utf-8",
    )
    assert sources.read(settings) == [Source("folder", Path("/ok"), hidden=True)]


def test_a_path_with_quotes_and_accents_round_trips(
    settings: Path, tmp_path: Path
) -> None:
    # Windows forbids a quote in a name; its paths still carry backslashes to escape
    name = "qu'o te è é" if sys.platform == "win32" else 'qu"o\\te è é'
    folder = make_plugin(tmp_path / name)
    sources.add_folder(settings, folder)
    assert sources.read(settings) == [Source("folder", folder)]


# --- add from a folder ------------------------------------------------------------------


def test_a_folder_without_a_manifest_is_refused_and_not_recorded(
    settings: Path, tmp_path: Path
) -> None:
    (tmp_path / "plain").mkdir()
    with pytest.raises(SourceError) as error:
        sources.add_folder(settings, tmp_path / "plain")
    assert error.value.code == "no-manifest"
    (tmp_path / "other").mkdir()
    (tmp_path / "other" / "pyproject.toml").write_text(
        '[project]\nname = "x"\n', encoding="utf-8"
    )
    with pytest.raises(SourceError) as error:
        sources.add_folder(settings, tmp_path / "other")
    assert error.value.code == "no-manifest"
    assert sources.read(settings) == []


def test_a_manifest_that_does_not_read_is_refused(
    settings: Path, tmp_path: Path
) -> None:
    folder = make_plugin(tmp_path / "bad")
    (folder / "pyproject.toml").write_text(
        '[project]\nname = "bad"\nversion = "1"\n\n[tool.nanoapp]\nentries = []\n',
        encoding="utf-8",
    )
    with pytest.raises(SourceError) as error:
        sources.add_folder(settings, folder)
    assert error.value.code == "bad-manifest"
    assert sources.read(settings) == []


def test_a_folder_that_is_not_there_or_already_added_is_refused(
    settings: Path, tmp_path: Path
) -> None:
    with pytest.raises(SourceError) as error:
        sources.add_folder(settings, tmp_path / "nowhere")
    assert error.value.code == "not-found"
    folder = make_plugin(tmp_path / "mine")
    sources.add_folder(settings, folder)
    with pytest.raises(SourceError) as error:
        sources.add_folder(settings, folder)
    assert error.value.code == "exists"
    assert len(sources.read(settings)) == 1


# --- forget and hide --------------------------------------------------------------------


def test_forget_drops_the_record_and_never_touches_the_folder(
    settings: Path, tmp_path: Path
) -> None:
    folder = make_plugin(tmp_path / "mine")
    added = sources.add_folder(settings, folder)
    sources.forget(settings, added)
    assert sources.read(settings) == []
    assert (folder / "pyproject.toml").is_file()
    with pytest.raises(SourceError) as error:
        sources.forget(settings, added)
    assert error.value.code == "not-found"


def test_forget_is_refused_while_a_run_uses_the_plugin(
    settings: Path, tmp_path: Path
) -> None:
    added = sources.add_folder(settings, make_plugin(tmp_path / "mine"))
    asked: list[str] = []

    def in_use(name: str) -> bool:
        asked.append(name)
        return True

    with pytest.raises(SourceError) as error:
        sources.forget(settings, added, in_use=in_use)
    assert error.value.code == "in-use"
    assert asked and asked[0] == "pulse-check"
    assert sources.read(settings) == [added]


def test_forget_is_for_folder_sources_and_never_for_shipped_ones(
    settings: Path, tmp_path: Path
) -> None:
    git_source = Source("git", tmp_path / "clone", "u", "")
    with pytest.raises(SourceError) as error:
        sources.forget(settings, git_source)
    assert error.value.code == "not-folder"
    shipped = tmp_path / "app" / "plugins"
    inside = Source("folder", shipped / "pulse-check")
    with pytest.raises(SourceError) as error:
        sources.forget(settings, inside, shipped=shipped)
    assert error.value.code == "shipped"


def test_hide_marks_a_known_source_and_shows_it_again(
    settings: Path, tmp_path: Path
) -> None:
    folder = make_plugin(tmp_path / "mine")
    sources.add_folder(settings, folder)
    sources.hide(settings, folder, True)
    assert sources.read(settings) == [Source("folder", folder, hidden=True)]
    sources.hide(settings, folder, False)
    assert sources.read(settings) == [Source("folder", folder, hidden=False)]


def test_hiding_a_plugin_with_no_record_writes_a_shipped_record_and_showing_it_drops_it(
    settings: Path, tmp_path: Path
) -> None:
    shipped = tmp_path / "app" / "plugins" / "pulse-check"
    sources.hide(settings, shipped, False)
    assert sources.read(settings) == []
    sources.hide(settings, shipped, True)
    assert sources.read(settings) == [Source("shipped", shipped, hidden=True)]
    assert 'kind = "shipped"' in sources.record_path(settings).read_text(
        encoding="utf-8"
    )
    sources.hide(settings, shipped, False)
    assert sources.read(settings) == []


def test_a_hidden_shipped_record_is_refused_by_update_remove_and_forget(
    settings: Path, tmp_path: Path
) -> None:
    shipped = tmp_path / "app" / "plugins" / "pulse-check"
    sources.hide(settings, shipped, True)
    record = sources.read(settings)[0]
    for call in (
        lambda: sources.update(settings, record, trashing([])),
        lambda: sources.remove(settings, record, trashing([])),
        lambda: sources.forget(settings, record),
    ):
        with pytest.raises(SourceError) as error:
            call()
        assert error.value.code == "shipped"
    assert sources.read(settings) == [record]


# --- add from Git -----------------------------------------------------------------------


@needs_git
def test_git_without_a_ref_takes_the_newest_tag(settings: Path, remote: Remote) -> None:
    remote.release("v1.2", text="one two")
    remote.release("v1.10", text="one ten")
    remote.release("v1.9", text="one nine")
    added = sources.add_git(settings, remote.url)
    assert added == Source("git", settings / "plugins" / "pulse-check", remote.url, "")
    assert sources.read(settings) == [added]
    assert (added.path / "notes.txt").read_text(encoding="utf-8") == "one ten"
    assert not (settings / "plugins" / ".incoming").exists()
    assert [path.name for path in (settings / "plugins").iterdir()] == ["pulse-check"]


@needs_git
def test_git_with_a_tag_or_a_branch_takes_that(settings: Path, remote: Remote) -> None:
    remote.release("v2.0", text="two")
    git(remote.work, "branch", "dev", "v1.0")
    git(remote.work, "push", "-q", "origin", "dev")
    by_tag = sources.add_git(settings, remote.url, "v2.0")
    assert (by_tag.path / "notes.txt").read_text(encoding="utf-8") == "two"
    assert by_tag.ref == "v2.0"
    sources.remove(settings, by_tag, trashing([]))
    by_branch = sources.add_git(settings, remote.url, "dev")
    assert not (by_branch.path / "notes.txt").exists()
    assert by_branch.ref == "dev"


@needs_git
def test_a_name_already_taken_is_refused_and_nothing_is_left(
    settings: Path, remote: Remote
) -> None:
    sources.add_git(settings, remote.url)
    before = leftovers(settings)
    with pytest.raises(SourceError) as error:
        sources.add_git(settings, remote.url)
    assert error.value.code == "exists"
    assert leftovers(settings) == before
    assert len(sources.read(settings)) == 1


@needs_git
def test_a_missing_ref_is_refused_and_nothing_is_left(
    settings: Path, remote: Remote
) -> None:
    with pytest.raises(SourceError) as error:
        sources.add_git(settings, remote.url, "no-such-tag")
    assert error.value.code == "git-failed"
    assert leftovers(settings) == []
    assert not (settings / "plugins").exists()
    assert sources.read(settings) == []
    with pytest.raises(SourceError) as error:
        sources.add_git(settings, remote.url, "--upload-pack=x")
    assert error.value.code == "git-failed"
    assert leftovers(settings) == []


@needs_git
def test_a_repository_without_a_manifest_is_refused_and_nothing_is_left(
    settings: Path, tmp_path: Path
) -> None:
    plain = tmp_path / "plain"
    plain.mkdir()
    (plain / "readme.txt").write_text("hello", encoding="utf-8")
    git(plain, "init", "-q", "-b", "main")
    git(plain, "add", "-A")
    git(plain, "commit", "-q", "-m", "x")
    (settings / "plugins").mkdir()
    with pytest.raises(SourceError) as error:
        sources.add_git(settings, str(plain))
    assert error.value.code == "no-manifest"
    assert leftovers(settings) == []
    assert (settings / "plugins").is_dir()  # it was there before: kept


@needs_git
def test_a_manifest_that_does_not_read_is_refused_and_nothing_is_left(
    settings: Path, remote: Remote
) -> None:
    remote.release("v2.0", broken=True)
    with pytest.raises(SourceError) as error:
        sources.add_git(settings, remote.url)
    assert error.value.code in ("bad-manifest", "no-manifest")
    assert leftovers(settings) == []
    assert not (settings / "plugins").exists()


def test_missing_git_is_named(settings: Path, tmp_path: Path) -> None:
    with pytest.raises(SourceError) as error:
        sources.add_git(settings, str(tmp_path), git=str(tmp_path / "no-such-git"))
    assert error.value.code == "git-missing"
    assert leftovers(settings) == []
    assert not (settings / "plugins").exists()


# --- update -----------------------------------------------------------------------------


@needs_git
def test_update_follows_a_branch_head_and_a_moved_tag(
    settings: Path, remote: Remote
) -> None:
    git(remote.work, "branch", "dev")
    git(remote.work, "push", "-q", "origin", "dev")
    on_branch = sources.add_git(settings, remote.url, "dev")
    remote.release("v1.1", text="on main")
    git(remote.work, "checkout", "-q", "dev")
    (remote.work / "notes.txt").write_text("on dev", encoding="utf-8")
    git(remote.work, "add", "-A")
    git(remote.work, "commit", "-q", "-m", "dev")
    git(remote.work, "push", "-q", "origin", "dev")
    sources.update(settings, on_branch, trashing([]))
    assert (on_branch.path / "notes.txt").read_text(encoding="utf-8") == "on dev"
    sources.remove(settings, on_branch, trashing([]))
    on_tag = sources.add_git(settings, remote.url, "v1.1")
    assert (on_tag.path / "notes.txt").read_text(encoding="utf-8") == "on main"
    git(remote.work, "tag", "-f", "v1.1", "dev")  # the tag moves to the commit on dev
    git(remote.work, "push", "-q", "-f", "origin", "--tags")
    sources.update(settings, on_tag, trashing([]))
    assert (on_tag.path / "notes.txt").read_text(encoding="utf-8") == "on dev"


def tree(folder: Path) -> dict[str, bytes]:
    """The files of a plugin's folder, Git's own apart."""
    return {
        path.relative_to(folder).as_posix(): path.read_bytes()
        for path in folder.rglob("*")
        if path.is_file() and ".git" not in path.relative_to(folder).parts
    }


def binned(tmp_path: Path):
    """A trash that keeps what it is given."""

    def trash(path: Path) -> tuple[bool, str]:
        os.rename(path, tmp_path / "bin")
        return True, ""

    return trash


@needs_git
def test_update_puts_the_new_release_in_place_and_trashes_the_old_folder(
    settings: Path, remote: Remote, tmp_path: Path
) -> None:
    added = sources.add_git(settings, remote.url)
    (added.path / ".git" / "info" / "exclude").write_text("mine.txt\n")
    (added.path / "mine.txt").write_text("ignored")
    for made in (".venv", "src/__pycache__", "src/pulse.egg-info"):  # by the app
        (added.path / made).mkdir(parents=True)
        (added.path / made / "made").write_text("x")
    for left in (".DS_Store", "desktop.ini", "Thumbs.db"):  # by a file manager
        (added.path / left).write_text("x")
    remote.release("v2.0")
    record = sources.record_path(settings).read_bytes()
    assert sources.update(settings, added, binned(tmp_path))
    assert (added.path / "notes.txt").read_text() == "v2.0"
    assert not (added.path / "mine.txt").exists()
    assert (tmp_path / "bin" / "mine.txt").read_text() == "ignored"
    assert sources.record_path(settings).read_bytes() == record
    assert not (settings / "plugins" / ".incoming").exists()


def committed(folder: Path) -> None:
    (folder / "gain.txt").write_text("measured here\n")
    git(folder, "add", "gain.txt")
    git(folder, "commit", "-q", "-m", "mine")


def staged(folder: Path) -> None:
    before = (folder / "gain.txt").read_bytes()
    (folder / "gain.txt").write_text("measured here\n")
    git(folder, "add", "gain.txt")
    (folder / "gain.txt").write_bytes(before)


def in_a_build_folder(folder: Path) -> None:
    """Only what nobody committed there is the app's own."""
    (folder / "__pycache__").mkdir()
    (folder / "__pycache__" / "mine.txt").write_text("x")
    git(folder, "add", "-f", "__pycache__")


def on_a_branch(folder: Path) -> None:
    """Committed on a branch of the user's, and the release checked out again."""
    there = git(folder, "rev-parse", "HEAD")
    git(folder, "checkout", "-q", "-b", "my-calibration")
    committed(folder)
    git(folder, "checkout", "-q", "--detach", there)


@needs_git
@pytest.mark.parametrize(
    "work,names",
    [
        (lambda f: (f / "gain.txt").write_text("measured here\n"), "gain.txt"),
        (staged, "gain.txt"),
        (lambda f: (f / "new.toml").write_text("x"), "new.toml"),
        (committed, "gain.txt"),
        (on_a_branch, "gain.txt"),
        (in_a_build_folder, "__pycache__/mine.txt"),
    ],
    ids=["edited", "staged", "untracked", "committed", "branch", "build folder"],
)
def test_update_changes_nothing_where_the_user_has_work(
    settings: Path, remote: Remote, tmp_path: Path, work, names: str
) -> None:
    (remote.work / "gain.txt").write_text("1\n")
    remote.release("v1.1")
    added = sources.add_git(settings, remote.url)
    work(added.path)
    before = tree(added.path), head(added), git(added.path, "status", "--porcelain")
    remote.release("v2.0")
    with pytest.raises(SourceError) as error:
        sources.update(settings, added, binned(tmp_path))
    assert (error.value.code, error.value.detail) == (
        "update-files",
        f"{remote.url}\n{names}",
    )
    after = tree(added.path), head(added), git(added.path, "status", "--porcelain")
    assert after == before and not (tmp_path / "bin").exists()


@needs_git
def test_update_is_refused_when_git_cannot_say_what_is_there(
    settings: Path, remote: Remote
) -> None:
    added = sources.add_git(settings, remote.url)
    remote.release("v2.0")
    (added.path / ".git" / "index").write_bytes(b"not an index")
    with pytest.raises(SourceError) as error:
        sources.update(settings, added, trashing([]))
    assert error.value.code == "git-failed" and "status" in error.value.detail


@needs_git
@pytest.mark.parametrize(
    "fault,code",
    [
        ("clone", "git-failed"),
        ("manifest", "no-manifest"),
        ("taken", "plugin-name-taken"),
        ("trash", "trash-failed"),
    ],
)
def test_an_update_that_fails_leaves_the_old_folder_whole_and_in_place(
    settings: Path, remote: Remote, fault: str, code: str
) -> None:
    added = sources.add_git(settings, remote.url)
    (added.path / "mine.txt").write_text("ignored")
    (added.path / ".git" / "info" / "exclude").write_text("mine.txt\n")
    before, record = tree(added.path), sources.read(settings)
    if fault == "taken":
        renamed = remote.work / "pyproject.toml"
        text = renamed.read_text().replace('name = "pulse-check"', 'name = "other"')
        renamed.write_text(text)
    remote.release("v2.0", broken=fault == "manifest")
    if fault == "clone":
        rmtree(remote.bare)
    trash = keeping if fault == "trash" else trashing([])
    with pytest.raises(SourceError) as error:
        sources.update(settings, added, trash, taken={"other"})
    assert error.value.code == code
    assert tree(added.path) == before and sources.read(settings) == record
    assert not (settings / "plugins" / ".incoming").exists()


def keeping(path: Path) -> tuple[bool, str]:
    return False, "no trash"


@needs_git
def test_a_release_that_cannot_take_its_place_says_the_old_one_is_in_the_trash(
    settings: Path, remote: Remote, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    added = sources.add_git(settings, remote.url)
    before = tree(added.path)
    remote.release("v2.0")

    def held(old: Path, new: Path) -> None:
        raise PermissionError(13, "held open", str(old))

    monkeypatch.setattr(sources, "rename", held)
    with pytest.raises(SourceError) as error:
        sources.update(settings, added, binned(tmp_path))
    assert (error.value.code, error.value.detail) == ("update-lost", "held open")
    assert tree(tmp_path / "bin") == before and not added.path.exists()


@needs_git
def test_update_with_nothing_new_changes_nothing(
    settings: Path, remote: Remote
) -> None:
    added = sources.add_git(settings, remote.url)
    (remote.work / "gain.txt").write_text("1\n")
    git(remote.work, "add", "gain.txt")
    git(remote.work, "commit", "-q", "-m", "off every branch")
    git(remote.work, "tag", "v1.5")  # a release on a tag alone
    git(remote.work, "push", "-q", "origin", "v1.5")
    moved: list = []
    assert sources.update(settings, added, trashing(moved))
    assert len(moved) == 1
    (added.path / "mine.txt").write_text("measured here\n")  # nor is it in the way
    assert sources.update(settings, added, trashing(moved)) is False
    assert len(moved) == 1
    assert (added.path / "mine.txt").read_text() == "measured here\n"
    remote.release("v2.0")
    with pytest.raises(SourceError) as error:
        sources.update(settings, added, trashing(moved))
    assert error.value.detail == f"{remote.url}\nmine.txt"


@needs_git
def test_work_that_begins_while_the_release_is_fetched_is_seen(
    settings: Path, remote: Remote, monkeypatch: pytest.MonkeyPatch
) -> None:
    added = sources.add_git(settings, remote.url)
    remote.release("v2.0")
    real = sources._check_out

    def slow(*args) -> None:
        real(*args)
        (added.path / "gain.txt").write_text("measured here\n")

    monkeypatch.setattr(sources, "_check_out", slow)
    with pytest.raises(SourceError) as error:
        sources.update(settings, added, trashing([]))
    assert error.value.code == "update-files"
    assert (added.path / "gain.txt").read_text() == "measured here\n"


@needs_git
@pytest.mark.skipif(sys.platform == "win32", reason="links need a privilege there")
def test_update_leaves_a_folder_that_is_a_link(settings: Path, remote: Remote) -> None:
    added = sources.add_git(settings, remote.url)
    real = added.path.rename(added.path.with_name("elsewhere"))
    added.path.symlink_to(real, target_is_directory=True)
    before = tree(real)
    remote.release("v2.0")
    with pytest.raises(SourceError) as error:
        sources.update(settings, added, trashing([]))
    assert error.value.code == "not-git"
    assert added.path.is_symlink() and tree(real) == before


@needs_git
def test_update_follows_a_default_branch_renamed_upstream(
    settings: Path, remote: Remote
) -> None:
    git(remote.bare, "tag", "-d", "v1.0")
    added = sources.add_git(settings, remote.url)
    git(remote.bare, "branch", "-m", "main", "trunk")
    git(remote.work, "fetch", "-q", "origin")
    (remote.work / "new.txt").write_text("2\n")
    git(remote.work, "add", "-A")
    git(remote.work, "commit", "-q", "-m", "two")
    git(remote.work, "push", "-q", "origin", "main:trunk")
    sources.update(settings, added, trashing([]))
    assert (added.path / "new.txt").exists()


@needs_git
def test_update_is_refused_while_a_run_uses_the_plugin(
    settings: Path, remote: Remote
) -> None:
    added = sources.add_git(settings, remote.url)
    first = head(added)
    remote.release("v1.1")
    with pytest.raises(SourceError) as error:
        sources.update(
            settings, added, trashing([]), in_use=lambda name: name == "pulse-check"
        )
    assert error.value.code == "in-use"
    assert head(added) == first
    sources.update(settings, added, trashing([]), in_use=lambda name: False)
    assert head(added) != first


def test_update_is_for_git_plugins_that_are_installed(
    settings: Path, tmp_path: Path
) -> None:
    folder = make_plugin(tmp_path / "mine")
    with pytest.raises(SourceError) as error:
        sources.update(settings, sources.add_folder(settings, folder), trashing([]))
    assert error.value.code == "not-git"
    with pytest.raises(SourceError) as error:
        sources.update(
            settings, Source("git", tmp_path / "gone", "u", ""), trashing([])
        )
    assert error.value.code == "not-found"


# --- remove -----------------------------------------------------------------------------


@needs_git
def test_remove_trashes_the_clone_and_drops_the_record(
    settings: Path, remote: Remote
) -> None:
    added = sources.add_git(settings, remote.url)
    moved: list[Path] = []
    sources.remove(settings, added, trashing(moved))
    assert moved == [added.path]
    assert not added.path.exists()
    assert sources.read(settings) == []


@needs_git
def test_remove_keeps_everything_when_the_trash_fails(
    settings: Path, remote: Remote
) -> None:
    added = sources.add_git(settings, remote.url)
    with pytest.raises(SourceError) as error:
        sources.remove(settings, added, lambda path: (False, "the trash is full"))
    assert error.value.code == "trash-failed"
    assert "full" in error.value.detail
    assert added.path.is_dir()
    assert sources.read(settings) == [added]


@needs_git
def test_remove_is_refused_while_a_run_uses_the_plugin(
    settings: Path, remote: Remote
) -> None:
    added = sources.add_git(settings, remote.url)
    moved: list[Path] = []
    with pytest.raises(SourceError) as error:
        sources.remove(settings, added, trashing(moved), in_use=lambda name: True)
    assert error.value.code == "in-use"
    assert moved == [] and added.path.is_dir()


def test_remove_is_for_git_plugins_and_never_for_shipped_ones(
    settings: Path, tmp_path: Path
) -> None:
    folder = make_plugin(tmp_path / "mine")
    added = sources.add_folder(settings, folder)
    with pytest.raises(SourceError) as error:
        sources.remove(settings, added, trashing([]))
    assert error.value.code == "added-folder"
    assert folder.is_dir()
    shipped = tmp_path / "app"
    with pytest.raises(SourceError) as error:
        sources.remove(
            settings,
            Source("git", shipped / "p", "u", ""),
            trashing([]),
            shipped=shipped,
        )
    assert error.value.code == "shipped"


# --- review fixes (M7) ------------------------------------------------------------------


def test_a_path_with_a_non_bmp_character_and_a_delete_character_round_trips(
    settings: Path, tmp_path: Path
) -> None:
    # Windows forbids control characters in a name, but keeps the delete character
    name = "\U0001f600lab\x7fx" if sys.platform == "win32" else "\U0001f600lab\x7f\x01x"
    folder = make_plugin(tmp_path / name)
    sources.add_folder(settings, folder)
    text = sources.record_path(settings).read_text(encoding="utf-8")
    assert "\\U0001F600" in text and "\\ud83d" not in text.lower()
    assert "\x7f" not in text
    assert sources.read(settings) == [Source("folder", folder)]


@pytest.mark.parametrize(
    "tags, expected",
    [
        (["v1.0", "v1.3.0-rc1", "latest", "nightly"], "v1.0"),
        (["v1.9.0", "v1.10.0", "1.2"], "v1.10.0"),
        (["v1.0", "v01.0.1", "v1.0.0"], "v01.0.1"),
        (["latest", "nightly", "v1.0-rc1", "v١.0"], ""),
        ([], ""),
    ],
)
def test_newest_tag_takes_only_numbered_tags_and_compares_numerically(
    tags: list[str], expected: str
) -> None:
    assert sources.newest_tag(tags) == expected


@needs_git
def test_a_repository_with_only_odd_tags_takes_the_default_branch_head(
    settings: Path, remote: Remote
) -> None:
    git(remote.work, "tag", "-d", "v1.0")
    git(remote.work, "push", "-q", "origin", ":refs/tags/v1.0")
    remote.release("nightly", text="head")
    remote.release("v1.0-rc1", text="head two")
    added = sources.add_git(settings, remote.url)
    assert (added.path / "notes.txt").read_text(encoding="utf-8") == "head two"


@needs_git
def test_remove_and_update_act_on_the_recorded_entry_not_the_callers_kind(
    settings: Path, tmp_path: Path
) -> None:
    folder = make_plugin(tmp_path / "mine")
    sources.add_folder(settings, folder)
    moved: list[Path] = []
    fake = Source("git", folder, "u", "")
    with pytest.raises(SourceError) as error:
        sources.remove(settings, fake, trashing(moved))
    assert error.value.code == "added-folder"
    with pytest.raises(SourceError) as error:
        sources.update(settings, fake, trashing([]))
    assert error.value.code == "not-git"
    assert moved == [] and folder.is_dir()
    assert sources.read(settings) == [Source("folder", folder)]


@needs_git
def test_a_git_record_outside_the_plugins_folder_is_not_a_clone_to_trash(
    settings: Path, tmp_path: Path
) -> None:
    folder = make_plugin(tmp_path / "elsewhere")
    sources._write(settings, [Source("git", folder, "u", "")])
    moved: list[Path] = []
    with pytest.raises(SourceError) as error:
        sources.remove(settings, Source("git", folder, "u", ""), trashing(moved))
    assert error.value.code == "not-git"
    assert moved == [] and folder.is_dir()


@needs_git
def test_remove_trashes_the_recorded_path_even_when_the_caller_spells_it_otherwise(
    settings: Path, remote: Remote
) -> None:
    added = sources.add_git(settings, remote.url)
    moved: list[Path] = []
    sources.remove(
        settings,
        Source("git", added.path / ".." / "pulse-check", "x", "y"),
        trashing(moved),
    )
    assert moved == [added.path]


def _fake_git(tmp_path: Path, body: str) -> Path:
    fake = tmp_path / "fake-git"
    fake.write_text("#!/bin/sh\n" + body, encoding="utf-8")
    fake.chmod(0o755)
    return fake


@pytest.mark.skipif(sys.platform == "win32", reason="the fake git is a shell script")
def test_git_gets_a_batch_ssh_and_no_credential_prompt(
    settings: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen = tmp_path / "seen.txt"
    spy = _fake_git(
        tmp_path,
        f'echo "$GIT_SSH_COMMAND|$GCM_INTERACTIVE|$GIT_TERMINAL_PROMPT" >> "{seen}"\nexit 1\n',
    )
    monkeypatch.delenv("GIT_SSH_COMMAND", raising=False)
    monkeypatch.delenv("GIT_SSH", raising=False)
    with pytest.raises(SourceError):
        sources.add_git(settings, "anything", git=str(spy))
    assert seen.read_text(encoding="utf-8").split("\n")[0] == (
        "ssh -o BatchMode=yes|never|0"
    )


@pytest.mark.skipif(sys.platform == "win32", reason="the fake git is a shell script")
@pytest.mark.parametrize("name", ["GIT_SSH_COMMAND", "GIT_SSH"])
def test_the_users_own_ssh_setting_is_kept(
    settings: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    seen = tmp_path / "seen.txt"
    spy = _fake_git(
        tmp_path,
        f'echo "$GIT_SSH_COMMAND|$GIT_SSH" >> "{seen}"\nexit 1\n',
    )
    monkeypatch.delenv("GIT_SSH_COMMAND", raising=False)
    monkeypatch.delenv("GIT_SSH", raising=False)
    monkeypatch.setenv(name, "mine")
    with pytest.raises(SourceError):
        sources.add_git(settings, "anything", git=str(spy))
    got = seen.read_text(encoding="utf-8").split("\n")[0]
    assert got == ("mine|" if name == "GIT_SSH_COMMAND" else "|mine")


@pytest.mark.skipif(sys.platform == "win32", reason="the fake git is a shell script")
def test_a_timeout_kills_git_and_the_children_that_hold_its_pipe(
    settings: Path, tmp_path: Path
) -> None:
    child = tmp_path / "child.pid"
    slow = _fake_git(tmp_path, f'sleep 30 &\necho $! > "{child}"\nwait\n')
    started = time.monotonic()
    try:
        with pytest.raises(SourceError) as error:
            sources.add_git(settings, "anything", git=str(slow), timeout=0.5)
        took = time.monotonic() - started
        assert error.value.code == "git-failed" and "seconds" in error.value.detail
        assert took < 10
        pid = int(child.read_text(encoding="utf-8"))
        end = time.monotonic() + 10
        while time.monotonic() < end:
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                break
            time.sleep(0.05)
        else:
            pytest.fail("the child of git is still running")
    finally:
        if child.exists():
            try:
                os.kill(int(child.read_text(encoding="utf-8")), signal.SIGKILL)
            except ProcessLookupError, ValueError:
                pass


@needs_git
def test_a_name_taken_after_the_check_is_refused_and_the_clone_removed(
    settings: Path, remote: Remote, monkeypatch: pytest.MonkeyPatch
) -> None:
    taken = settings / "plugins" / "pulse-check"

    def late(src, dst):
        taken.mkdir(parents=True)
        (taken / "mine.txt").write_text("keep", encoding="utf-8")
        raise FileExistsError(dst)

    monkeypatch.setattr(os, "rename", late)
    with pytest.raises(SourceError) as error:
        sources.add_git(settings, remote.url)
    assert error.value.code == "exists"
    assert leftovers(settings) == ["pulse-check", "pulse-check/mine.txt"]
    assert sources.read(settings) == []


@needs_git
def test_git_refuses_a_name_a_listed_plugin_has(settings: Path, remote: Remote) -> None:
    with pytest.raises(SourceError) as refused:
        sources.add_git(settings, remote.url, taken={"pulse-check"})
    assert (refused.value.code, refused.value.detail) == (
        "plugin-name-taken",
        "pulse-check",
    )
    assert not (settings / "plugins").exists() and sources.read(settings) == []


@needs_git
@pytest.mark.skipif(sys.platform == "win32", reason="links need a privilege there")
@pytest.mark.parametrize("clone,said", [("gone", "not-git"), ("empty", "git-failed")])
def test_git_never_looks_above_a_folder_that_is_no_clone_any_more(
    tmp_path: Path, remote: Remote, clone: str, said: str
) -> None:
    home = tmp_path / "home"  # a Git work tree around the settings folder
    home.mkdir()
    (home / "notes.txt").write_text("committed")
    git(home, "init", "-q")
    git(home, "add", "notes.txt")
    git(home, "commit", "-qm", "one")
    (tmp_path / "link").symlink_to(home, target_is_directory=True)
    settings = tmp_path / "link" / "settings"
    source = sources.add_git(settings, remote.url)
    rmtree(source.path / ".git")
    if clone == "empty":
        (source.path / ".git").mkdir()
    (home / "notes.txt").write_text("not committed")
    with pytest.raises(SourceError) as error:
        sources.update(settings, source, trashing([]))
    assert error.value.code == said
    assert (home / "notes.txt").read_text() == "not committed"
    rmtree(source.path)  # added again: the old record goes
    assert sources.read(settings) == [sources.add_git(settings, remote.url)]


@needs_git
def test_the_environment_cannot_point_git_at_another_repository(
    settings: Path, remote: Remote, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = sources.add_git(settings, remote.url)
    other = tmp_path / "other"
    other.mkdir()
    git(other, "init", "-q")
    monkeypatch.setenv("GIT_DIR", str(other / ".git"))
    monkeypatch.setenv("GIT_WORK_TREE", str(other))
    sources.update(settings, source, trashing([]))
    assert not [path for path in other.iterdir() if path.name != ".git"]


@pytest.mark.skipif(sys.platform == "win32", reason="no such permission there")
def test_remove_fails_when_the_plugins_folder_cannot_be_listed(settings: Path) -> None:
    mine = make_plugin(settings / "plugins" / "mine")
    moved: list[Path] = []
    mine.parent.chmod(0o300)
    try:
        with pytest.raises(SourceError) as error:
            sources.remove(settings, Source("git", mine), trashing(moved))
    finally:
        mine.parent.chmod(0o700)
    assert error.value.code == "trash-failed" and mine.is_dir() and not moved


class Killed(BaseException):
    """The app ends here."""


@needs_git
@pytest.mark.parametrize("moved", [False, True])
def test_a_git_add_killed_at_the_move_leaves_no_plugin_of_the_users(
    settings: Path, remote: Remote, monkeypatch: pytest.MonkeyPatch, moved: bool
) -> None:
    real = sources.rename

    def killed(clone: Path, dest: Path) -> None:
        if moved:
            real(clone, dest)
        raise Killed

    with monkeypatch.context() as dying:
        dying.setattr(sources, "rename", killed)
        with pytest.raises(Killed):
            sources.add_git(settings, remote.url)
    assert not sources.authors(settings, shipped=None, checkout=None)
    if not moved:  # nothing there: it is added again
        sources.add_git(settings, remote.url)
    (source,) = sources.read(settings)
    assert source.kind == "git" and source.path.is_dir()


@needs_git
def test_a_clone_that_cannot_be_moved_into_place_leaves_no_record(
    settings: Path, remote: Remote, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refused(clone: Path, dest: Path) -> None:
        raise PermissionError("held open")

    monkeypatch.setattr(sources, "rename", refused)
    with pytest.raises(sources.SourceError) as caught:
        sources.add_git(settings, remote.url)
    assert caught.value.code == "git-failed" and not sources.read(settings)


@needs_git
def test_two_apps_adding_one_repository_leave_it_on_record(
    settings: Path, remote: Remote, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = sources.rename

    def the_other_app_first(clone: Path, dest: Path) -> None:
        monkeypatch.setattr(sources, "rename", real)
        sources.add_git(settings, remote.url)
        real(clone, dest)

    monkeypatch.setattr(sources, "rename", the_other_app_first)
    with pytest.raises(sources.SourceError) as caught:
        sources.add_git(settings, remote.url)
    assert caught.value.code == "exists"
    assert [(s.kind, s.path.is_dir()) for s in sources.read(settings)] == [
        ("git", True)
    ]


@needs_git
def test_a_failed_add_keeps_what_was_recorded_meanwhile(
    settings: Path, remote: Remote, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    other = make_plugin(tmp_path / "mine")

    def refused(clone: Path, dest: Path) -> None:
        sources.add_folder(settings, other)  # another app
        raise PermissionError("held open")

    monkeypatch.setattr(sources, "rename", refused)
    with pytest.raises(sources.SourceError):
        sources.add_git(settings, remote.url)
    assert [s.kind for s in sources.read(settings)] == ["folder"]
