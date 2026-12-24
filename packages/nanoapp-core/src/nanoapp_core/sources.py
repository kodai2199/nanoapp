"""Where plugins come from: the record ``<settings>/plugins.toml`` and the operations on it.

A source is a plugin folder the user pointed at (``folder``) or a Git repository cloned into
``<settings>/plugins/<name>`` (``git``); a ``shipped`` record only holds the ``hidden`` flag of a
plugin that came with the app, keyed by its folder, and is never a place to look in. Every manifest is read as data, through
``nanoapp_core.plugins``: no plugin code runs here, and a failed add leaves nothing behind.
Git is run as a process with no shell, no prompt and a time limit.
"""

from __future__ import annotations

import contextlib
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import tomllib
from collections.abc import Callable, Collection, Iterator
from dataclasses import dataclass, replace
from pathlib import Path

from nanoapp_core import plugins
from nanoapp_core.store import Store, rename

__all__ = [
    "SourceError",
    "Source",
    "add_folder",
    "add_git",
    "authors",
    "entries_to",
    "forget",
    "git_command",
    "hide",
    "newest_tag",
    "read",
    "record_path",
    "remove",
    "update",
]

RECORD_FILE = "plugins.toml"
_INCOMING = ".incoming"
_CLONE = ".clone"  # no plugin's folder starts with a dot
_KINDS = ("folder", "git", "shipped")
_TAIL = 400


class SourceError(Exception):
    """A plugin source could not be added, updated or removed.

    ``code`` is one of "no-manifest", "bad-manifest", "exists", "not-found", "git-missing",
    "git-failed", "in-use", "update-files", "not-put-back", "not-git", "not-folder", "added-folder", "trash-failed" or
    "shipped";
    ``detail`` is a plain sentence.
    """

    def __init__(self, code: str, detail: str):
        super().__init__(detail)
        self.code = code
        self.detail = detail


@dataclass(frozen=True)
class Source:
    """One record of ``plugins.toml``. ``url`` and ``ref`` are for Git only."""

    kind: str
    path: Path
    url: str = ""
    ref: str = ""
    hidden: bool = False


def record_path(settings: Path) -> Path:
    """The record file inside the settings folder."""
    return Path(settings) / RECORD_FILE


def read(settings: Path) -> list[Source]:
    """The sources on record; none when the file is missing or damaged."""
    return _load(Path(settings))[0]


def authors(
    settings: Path,
    *,
    shipped: Path | None,
    checkout: Path | None,
    only: Path | None = None,
) -> list[Path]:
    """The folders of the authors' plugins: those in the user's plugins folder and those added
    from a folder. Never a Git clone, nor what came with the app or a checkout. With `only`,
    no other folder is looked into: [`only`] or []."""
    settings = Path(settings)
    kept = read(settings)
    others = {_resolved(s.path) for s in kept if s.kind == "git"}
    theirs = [_resolved(Path(root)) for root in (shipped, checkout) if root is not None]
    try:
        dropped = list((settings / "plugins").iterdir())
    except OSError:
        dropped = []
    dropped = [path for path in dropped if not path.name.startswith(".")]
    found = {}
    for path in [*dropped, *(s.path for s in kept if s.kind == "folder")]:
        folder = _resolved(path)
        if (
            (only is not None and folder != only)
            or folder in others
            or any(folder.is_relative_to(root) for root in theirs)
            or not plugins._is_plugin(folder)
        ):
            continue
        found[folder] = None
    return sorted(found)


def add_folder(settings: Path, folder: Path) -> Source:
    """Record ``folder`` (a plugin folder) where it is; refused unless its manifest reads. It
    need not be generated yet: the app reads an author's plugin from its code."""
    folder = Path(os.path.abspath(folder))
    if not folder.is_dir():
        raise SourceError("not-found", f"{folder} is not a folder.")
    _plugin_in(folder, ungenerated=True)
    sources = read(settings)
    if _find(sources, folder) is not None:
        raise SourceError("exists", f"{folder} is already on the list.")
    source = Source("folder", folder)
    _write(Path(settings), [*sources, source])
    return source


def add_git(
    settings: Path,
    url: str,
    ref: str = "",
    *,
    git: str = "git",
    timeout: float = 120.0,
    taken: Collection[str] = (),
    claim: Callable[[Path], None] = lambda folder: None,
) -> Source:
    """Clone ``url`` (at ``ref``: a tag or a branch; empty is the newest tag, else the head).

    A plugin whose name is in `taken` is refused; `claim` hears the folder about to be made
    and may raise to refuse it.

    The clone is made in ``<settings>/plugins/.incoming`` and moved to
    ``<settings>/plugins/<name>`` only when its manifest reads; on any failure nothing is left.
    """
    settings = Path(settings)
    try:
        with _release(settings, url, ref, git, timeout) as (_, clone, found):
            name = found.name
            dest = settings / "plugins" / name
            if dest.exists():
                raise SourceError("exists", f"{dest} already exists.")
            if name in taken:
                raise SourceError("plugin-name-taken", name)
            claim(dest)
            try:
                rename(clone, dest)  # never into a folder that appeared since the check
            except OSError as error:
                if dest.exists():
                    raise SourceError("exists", f"{dest} already exists.") from error
                raise
            source = Source("git", dest, url, ref)
            try:
                _write(settings, [*_but(read(settings), dest), source])
            except BaseException:
                _remove_tree(dest)
                raise
            return source
    except OSError as error:
        raise SourceError("git-failed", f"Could not add the plugin: {error}") from error


def update(
    settings: Path,
    source: Source,
    trash: Callable[[Path], tuple[bool, str]],
    *,
    git: str = "git",
    timeout: float = 120.0,
    in_use: Callable[[str], bool] | None = None,
    shipped: Path | None = None,
    taken: Collection[str] = (),
) -> Source:
    """Install a Git plugin's newest tag (or its branch's head) as `add_git` does, beside its
    folder; then the two change places and the old folder goes to ``trash`` whole.

    The record decides what is updated, not ``source``, and neither it nor the folder's path
    changes. Refused ("update-files", one name a line) while the folder holds work of the
    user's. When anything fails, the old folder is in its place as it was. The plugin's
    environment is for the caller to prepare again.
    """
    settings = Path(settings)
    source = _need_git(settings, source, shipped)
    folder = source.path
    # replaced by hand: not the app's clone, and of a link only the link would move
    link = folder.is_symlink() or folder.is_junction()
    if link or not (folder / ".git").exists():
        raise SourceError("not-git", f"{folder} is not a Git clone.")

    def ready() -> None:
        _refuse_in_use(folder, in_use)
        _refuse_users_work(git, folder, timeout)

    ready()
    old = _name_of(folder)
    try:
        with _release(settings, source.url, source.ref, git, timeout) as release:
            work, clone, found = release
            if found.name != old and found.name in taken:
                raise SourceError("plugin-name-taken", found.name)
            ready()  # again: the clone is slow
            _replace(folder, clone, work / folder.name, trash)
    except OSError as error:
        raise SourceError(
            "git-failed", f"Could not update {folder}: {error}"
        ) from error
    return source


@contextlib.contextmanager
def _release(
    settings: Path, url: str, ref: str, git: str, timeout: float
) -> Iterator[tuple[Path, Path, plugins.Plugin]]:
    """A fresh clone of `url` on `ref` in a work folder of ``<settings>/plugins/.incoming``,
    and the plugin read from it: what both `add_git` and `update` install. Yields
    `(work, clone, plugin)`. After it the clone goes, and each folder made here that is left
    empty: whatever else was put in the work folder stays."""
    plugins_dir = settings / "plugins"
    incoming = plugins_dir / _INCOMING
    created = not plugins_dir.exists()
    incoming.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(dir=incoming))
    try:
        clone = work / _CLONE
        _git(git, ["clone", "--quiet", "--", url, str(clone)], work, timeout)
        _check_out(git, clone, ref, timeout)
        found = _plugin_in(clone)
        name = found.name
        if not name or name.startswith(".") or name != Path(name).name:
            raise SourceError(
                "bad-manifest", f"The plugin name {name!r} cannot be a folder."
            )
        yield work, clone, found
    finally:
        _remove_tree(work / _CLONE)
        with contextlib.suppress(OSError):  # not empty: other adds, the user's plugins
            work.rmdir()
            incoming.rmdir()
            if created:
                plugins_dir.rmdir()


def _replace(
    folder: Path,
    clone: Path,
    aside: Path,
    trash: Callable[[Path], tuple[bool, str]],
) -> None:
    """Put `clone` where `folder` is and give the old folder, moved `aside`, to `trash`.
    When anything fails it is put back; when even that fails it stays `aside`."""
    try:
        rename(folder, aside)  # Windows: refused while a file in it is open
    except OSError as error:
        raise SourceError("trash-failed", error.strerror or str(error)) from None
    try:
        rename(clone, folder)
        done, detail = trash(aside)
        if not done:
            rename(folder, clone)
            raise SourceError("trash-failed", detail or f"Could not trash {aside}.")
    except BaseException:
        try:
            rename(aside, folder)
        except OSError as error:
            raise SourceError("not-put-back", str(aside)) from error
        raise


def _refuse_users_work(git: str, folder: Path, timeout: float) -> None:
    """Refuse to update a clone the user has work in, edits or commits of their own: a
    calibration that silently went back to the release's would give wrong measurements."""

    def said(*args: str) -> list[str]:
        out = _git(git, list(args), folder, timeout)
        return [one for one in (one.strip("\n") for one in out.split("\0")) if one]

    status = said(
        "status", "--porcelain", "-z", "--no-renames", "--untracked-files=all"
    )
    names = {
        line[3:]
        for line in status
        if not (line.startswith("??") and _made_by_preparing(line[3:]))
    }
    names.update(
        said(
            *("log", "-m", "--name-only", "--no-renames", "--format=", "-z"),
            *("HEAD", "--branches", "--not", "--tags", "--remotes"),
        )
    )
    if names:
        raise SourceError("update-files", "\n".join(sorted(names)))


def _made_by_preparing(name: str) -> bool:
    """Whether the untracked `name` is what building the environment leaves in a clone."""
    return any(
        part in (".venv", "__pycache__") or part.endswith(".egg-info")
        for part in Path(name).parts
    )


def remove(
    settings: Path,
    source: Source,
    trash: Callable[[Path], tuple[bool, str]],
    *,
    in_use: Callable[[str], bool] | None = None,
    shipped: Path | None = None,
) -> None:
    """Move a plugin of ``<settings>/plugins`` to the trash (``trash`` says whether it worked)
    and drop its record: a Git clone, or one the user made or put there. Where a link stands
    there, the link alone is removed, never its target.

    The record decides what is trashed, not ``source``: a folder added from elsewhere is
    only ever forgotten.
    """
    settings = Path(settings)
    recorded = _find(read(settings), source.path)
    if recorded is not None and recorded.kind == "git":
        source = _need_git(settings, source, shipped)
        paths = [source.path]
    else:
        paths = _own(settings, source.path, recorded, shipped)
    _refuse_in_use(source.path, in_use)
    for path in paths:
        if path.is_symlink() or path.is_junction():
            try:
                os.unlink(path)  # never a trash, which might take what it leads to
            except OSError as error:
                raise SourceError(
                    "trash-failed", error.strerror or str(error)
                ) from None
        elif path.exists():
            done, detail = trash(path)
            if not done:
                raise SourceError("trash-failed", detail or f"Could not trash {path}.")
    if recorded is not None:
        _drop(settings, source)


def entries_to(settings: Path, folder: Path) -> list[Path]:
    """What in ``<settings>/plugins`` leads to ``folder``: the folder itself, or links to it."""
    here = _resolved(folder)
    try:
        inside = list((Path(settings) / "plugins").iterdir())
    except OSError:
        return []
    return [
        entry
        for entry in inside
        if not entry.name.startswith(".") and _resolved(entry) == here
    ]


def _own(
    settings: Path, path: Path, recorded: Source | None, shipped: Path | None
) -> list[Path]:
    """What `remove` takes away for the plugin at ``path`` that is not a Git clone: empty
    when it is one of the user's plugins folder and already gone from it."""
    if recorded is not None and recorded.kind == "folder":
        raise SourceError("added-folder", f"{path} was added from a folder; forget it.")
    if shipped is not None and _is_under(path, shipped):
        raise SourceError("shipped", f"{path} came with the app; hide it instead.")
    entries = entries_to(settings, path)
    # the plugins folder itself, and anything outside it, is never taken
    if not entries and _resolved(path).parent != _resolved(Path(settings) / "plugins"):
        code = "not-found" if recorded is None else "shipped"
        raise SourceError(code, f"{path} is not in the plugins folder.")
    if not entries and os.path.lexists(path):  # there, and not found in a listing
        raise SourceError("trash-failed", "The plugins folder cannot be listed.")
    return entries


def drop_dead(settings: Path, folder: Path) -> None:
    """Drop the records of ``folder`` when nothing is there: what is made there later takes
    nothing over from them."""
    kept = read(settings)
    left = _but(kept, folder)
    if left != kept and not os.path.lexists(folder):
        _write(Path(settings), left)


def forget(
    settings: Path,
    source: Source,
    *,
    in_use: Callable[[str], bool] | None = None,
    shipped: Path | None = None,
) -> None:
    """Drop a folder source's record; the folder itself is never touched."""
    _refuse_shipped(source, shipped)
    if source.kind != "folder":
        raise SourceError("not-folder", f"{source.path} is not a folder source.")
    _refuse_in_use(source.path, in_use)
    _drop(settings, source)


def hide(settings: Path, path: Path, hidden: bool) -> None:
    """Mark the plugin in ``path`` hidden or shown again (a shipped one gets a record to hold it)."""
    settings = Path(settings)
    path = Path(os.path.abspath(path))
    sources = read(settings)
    kept = _find(sources, path)
    if kept is None:
        if not hidden:
            return
        sources.append(Source("shipped", path, hidden=True))
    elif kept.kind == "shipped" and not hidden:
        sources.remove(kept)  # a record that only held the flag
    else:
        sources[sources.index(kept)] = replace(kept, hidden=hidden)
    _write(settings, sources)


# --- checks ---------------------------------------------------------------------------------


def _plugin_in(folder: Path, ungenerated: bool = False) -> plugins.Plugin:
    """The plugin in ``folder``, read as data; raise when there is none or it is unusable."""
    if not plugins._is_plugin(folder):
        raise SourceError(
            "no-manifest",
            f"{folder} has no [tool.nanoapp] table in its pyproject.toml.",
        )
    found = plugins._read(folder, plugins.current_system())
    problem = found.problem
    if problem is not None and not (ungenerated and problem.code == "not-generated"):
        raise SourceError("bad-manifest", problem)
    return found


def _name_of(folder: Path) -> str:
    """The plugin's own name for the run state, its folder's name when the manifest is unreadable."""
    try:
        return plugins._read(folder, plugins.current_system()).name or folder.name
    except OSError:
        return folder.name


def _refuse_in_use(folder: Path, in_use: Callable[[str], bool] | None) -> None:
    if in_use is not None and in_use(_name_of(folder)):
        raise SourceError(
            "in-use", f"A run is using {_name_of(folder)}; wait until it ends."
        )


def _refuse_shipped(source: Source, shipped: Path | None) -> None:
    if source.kind == "shipped":
        raise SourceError(
            "shipped", f"{source.path} came with the app; hide it instead."
        )
    if shipped is None:
        return
    root = Path(os.path.abspath(shipped))
    if _is_under(source.path, root):
        raise SourceError(
            "shipped", f"{source.path} came with the app; hide it instead."
        )


def _need_git(settings: Path, source: Source, shipped: Path | None) -> Source:
    """The recorded entry of ``source.path``, which must be a Git clone inside the settings'
    ``plugins`` folder; the caller's ``kind`` is never trusted."""
    _refuse_shipped(source, shipped)
    recorded = _find(read(settings), source.path)
    if recorded is None or not recorded.path.is_dir():
        raise SourceError("not-found", f"{source.path} is not an installed Git plugin.")
    _refuse_shipped(recorded, shipped)
    if recorded.kind != "git" or not _is_under(
        recorded.path, Path(settings) / "plugins"
    ):
        raise SourceError("not-git", f"{source.path} is not a Git plugin.")
    return recorded


def _is_under(path: Path, root: Path) -> bool:
    return _resolved(path).is_relative_to(_resolved(root))


def _resolved(path: Path) -> Path:
    try:
        return Path(path).resolve()
    except OSError:
        return Path(os.path.abspath(path))


def _find(sources: list[Source], path: Path) -> Source | None:
    here = _resolved(path)
    for source in sources:
        if source.path == path or _resolved(source.path) == here:
            return source
    return None


def _but(sources: list[Source], folder: Path) -> list[Source]:
    here = _resolved(folder)
    return [source for source in sources if _resolved(source.path) != here]


def _drop(settings: Path, source: Source) -> None:
    settings = Path(settings)
    sources = read(settings)
    kept = _find(sources, source.path)
    if kept is None:
        raise SourceError("not-found", f"{source.path} is not on the list.")
    sources.remove(kept)
    _write(settings, sources)


# --- git ------------------------------------------------------------------------------------


def git_command(git: str, args: list[str], cwd: Path, timeout: float) -> str:
    """Run ``git args`` in ``cwd`` and return its standard output (no prompt, no terminal);
    ``SourceError`` (``git-missing``, ``git-failed``) when it cannot run, fails or takes
    more than ``timeout`` seconds."""
    return _git(git, args, cwd, timeout)


# they would point git at another repository than the folder it runs in
_ELSEWHERE = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")


def _git(git: str, args: list[str], cwd: Path, timeout: float) -> str:
    """Run git and return its standard output; ``SourceError`` when it cannot run or fails.

    No prompt of any kind (terminal, ssh, credential manager). Git runs in its own process group;
    on a timeout the whole tree is killed, children that hold the pipes included.
    """
    env = {k: v for k, v in os.environ.items() if k not in _ELSEWHERE}
    env |= {"GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"}
    # a folder that is no clone any more must not reach a repository around it
    env["GIT_CEILING_DIRECTORIES"] = str(_resolved(cwd).parent)
    if "GIT_SSH_COMMAND" not in env and "GIT_SSH" not in env:
        env["GIT_SSH_COMMAND"] = "ssh -o BatchMode=yes"
    apart: dict = (
        {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
        if sys.platform == "win32"
        else {"start_new_session": True}
    )
    try:
        process = subprocess.Popen(
            [git, *args],
            cwd=cwd,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            encoding="utf-8",
            errors="replace",
            **apart,
        )
    except FileNotFoundError as error:
        raise SourceError(
            "git-missing",
            "Git was not found; install Git to add a plugin from a repository.",
        ) from error
    try:
        stdout, stderr = process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired as error:
        _kill_tree(process)
        raise SourceError(
            "git-failed", f"git {args[0]} took more than {timeout:g} seconds."
        ) from error
    except BaseException:
        _kill_tree(process)
        raise
    if process.returncode != 0:
        tail = (stderr or stdout or "").strip()[-_TAIL:]
        raise SourceError("git-failed", f"git {args[0]} failed: {tail}".rstrip(": "))
    return stdout


def _kill_tree(process: subprocess.Popen) -> None:
    """Kill ``process`` and everything it started, then reap it and close its pipes."""
    try:
        if sys.platform == "win32":
            subprocess.run(
                ["taskkill", "/T", "/F", "/PID", str(process.pid)],
                capture_output=True,
                check=False,
                timeout=15,
            )
        else:
            os.killpg(process.pid, signal.SIGKILL)
    except OSError, subprocess.SubprocessError:
        pass
    try:
        process.kill()
    except OSError:
        pass
    try:
        process.communicate(timeout=5)
    except subprocess.TimeoutExpired, OSError, ValueError:
        for pipe in (process.stdout, process.stderr):
            if pipe is not None:
                try:
                    pipe.close()
                except OSError:
                    pass


_RELEASE_TAG = re.compile(r"v?[0-9]+(\.[0-9]+)*")


def tag_key(tag: str) -> tuple[int, ...] | None:
    """A release tag (``v1.10.0``, ``1.2``: ASCII digits and dots) as numbers with the trailing
    zeros dropped, so ``1.0`` equals ``1.0.0``; None for any other tag (``v1.3-rc1``, ``latest``)."""
    if not _RELEASE_TAG.fullmatch(tag):
        return None
    numbers = [int(part) for part in tag.removeprefix("v").split(".")]
    while len(numbers) > 1 and numbers[-1] == 0:
        numbers.pop()
    return tuple(numbers)


def newest_tag(tags: list[str]) -> str:
    """The highest release tag of ``tags``, compared by its numbers; "" when none is one."""
    best = ""
    best_key: tuple[int, ...] | None = None
    for tag in tags:
        key = tag_key(tag)
        if key is not None and (best_key is None or (key, tag) > (best_key, best)):
            best, best_key = tag, key
    return best


def _check_out(git: str, folder: Path, ref: str, timeout: float) -> None:
    """Put a fresh clone on `ref` (a tag or a branch; a branch is `origin`'s), else on the
    newest tag; with neither it is on the default branch's head already."""
    if ref.startswith("-"):
        raise SourceError("git-failed", f"{ref!r} cannot be a tag or a branch name.")
    if ref:
        names = (f"refs/tags/{ref}", f"refs/remotes/origin/{ref}")
        target = next((n for n in names if _has(git, folder, n, timeout)), "")
        if not target:
            raise SourceError("git-failed", f"There is no tag or branch {ref!r}.")
    else:
        newest = newest_tag(_git(git, ["tag", "--list"], folder, timeout).split())
        if not newest:
            return
        target = f"refs/tags/{newest}"
    command = ["checkout", "--quiet", "--detach", "--force", f"{target}^{{commit}}"]
    _git(git, command, folder, timeout)


def _has(git: str, folder: Path, name: str, timeout: float) -> bool:
    try:
        _git(
            git,
            ["rev-parse", "--verify", "--quiet", f"{name}^{{commit}}"],
            folder,
            timeout,
        )
    except SourceError as error:
        if error.code == "git-failed":
            return False
        raise
    return True


# --- the record file --------------------------------------------------------------------------


def _load(settings: Path) -> tuple[list[Source], bool]:
    """The sources, and whether the file is damaged (present but not usable)."""
    path = record_path(settings)
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return [], False
    except OSError, UnicodeDecodeError, tomllib.TOMLDecodeError:
        return [], True
    rows = data.get("plugin")
    if not isinstance(rows, list):
        return [], "plugin" in data
    found: list[Source] = []
    for row in rows:
        if not isinstance(row, dict) or row.get("kind") not in _KINDS:
            continue
        where = row.get("path")
        if not isinstance(where, str) or not where:
            continue
        found.append(
            Source(
                row["kind"],
                Path(where),
                str(row.get("url") or ""),
                str(row.get("ref") or ""),
                row.get("hidden") is True,
            )
        )
    return found, False


def _write(settings: Path, sources: list[Source]) -> None:
    """Write the record whole or not at all; a damaged one is kept as ``.damaged``."""
    store = Store(record_path(settings), None, "toml")
    if _load(settings)[1]:
        store.set_aside()
    blocks = []
    for source in sources:
        lines = [
            "[[plugin]]",
            f"kind = {_quote(source.kind)}",
            f"path = {_quote(str(source.path))}",
        ]
        if source.kind == "git":
            lines += [f"url = {_quote(source.url)}", f"ref = {_quote(source.ref)}"]
        lines.append(f"hidden = {'true' if source.hidden else 'false'}")
        blocks.append("\n".join(lines))
    store.path.parent.mkdir(parents=True, exist_ok=True)
    store.write_text("\n\n".join(blocks) + ("\n" if blocks else ""))


_ESCAPES = {
    '"': '\\"',
    "\\": "\\\\",
    "\b": "\\b",
    "\t": "\\t",
    "\n": "\\n",
    "\f": "\\f",
    "\r": "\\r",
}


def _quote(text: str) -> str:
    """A TOML basic string, all ASCII: control characters (DEL too) and everything above ASCII
    escaped, a character beyond the BMP as one ``\\UXXXXXXXX`` (never a surrogate pair). A lone
    surrogate (not a Unicode character, TOML has none) becomes U+FFFD."""
    out = ['"']
    for char in text:
        code = ord(char)
        if char in _ESCAPES:
            out.append(_ESCAPES[char])
        elif 0x20 <= code < 0x7F:
            out.append(char)
        elif 0xD800 <= code <= 0xDFFF:
            out.append("\\uFFFD")
        elif code <= 0xFFFF:
            out.append(f"\\u{code:04X}")
        else:
            out.append(f"\\U{code:08X}")
    out.append('"')
    return "".join(out)


def _remove_tree(folder: Path) -> None:
    """Delete ``folder`` whatever is in it, read-only Git objects included."""

    def writable(function, path, error) -> None:
        try:
            os.chmod(path, 0o700)
            function(path)
        except OSError:
            pass

    if folder.exists():
        shutil.rmtree(folder, onexc=writable)
