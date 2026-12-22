"""A plugin made from an example (M10 R2 to R4): the name it takes, what its files say, and that a
creation that fails leaves nothing."""

import ast
import errno
import os
import stat
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

from nanoapp_core import create, plugins
from nanoapp_core.errors import Refused
from nanoapp_core.problems import sentence, words
from nanoapp_sdk.tooling import manifest

REPO = Path(__file__).resolve().parents[3]
IDS = ("iv-curve", "pretend-meter", "peak-current")
SOURCE = '{ path = "/somewhere/nanoapp-sdk" }'
HARD = 'Diodo "è" \\ 2\nbis'
NAMES = [
    HARD,
    "Triple \"\"\" and ''' quotes",
    "true",
    "def",
    "iv-curve",
    "IV curve",
    "Peak current",
    'x", name="IV curve',
    "back\\slash\\n \\u0041 $1 \\1",
    "Ω 測定 😀 [tool] # 1",
]


def make(parent: Path, shown: str = "Diode test", example: str = "iv-curve", **more):
    return create.create(example, shown, parent, sdk=SOURCE, **more)


def read(folder: Path) -> dict:
    return tomllib.loads((folder / "pyproject.toml").read_text(encoding="utf-8"))


def listing(folder: Path) -> list:
    return sorted(str(path.relative_to(folder)) for path in folder.rglob("*"))


def refusal(parent: Path, *args, **more) -> str:
    before = listing(parent)
    with pytest.raises(Refused) as refused:
        make(parent, *args, **more)
    assert listing(parent) == before
    return refused.value.problem


def test_the_examples_are_offered_in_the_gallery_order():
    assert [e.id for e in create.EXAMPLES] == list(IDS)
    assert [e.kind for e in create.EXAMPLES] == ["experiment", "driver", "analysis"]
    for example in create.EXAMPLES:
        assert set(example.sentence) == {"en", "it"}
        blocks = read(create.FOLDER / example.id)["tool"]["nanoapp"]["declared"]
        assert [(b["kind"], b["name"]) for b in blocks] == [
            (example.kind, example.name)
        ]


@pytest.mark.parametrize(
    "shown, name",
    [
        ("Diodo è 2", "diodo-e-2"),
        ("  IV curve!  ", "iv-curve"),
        ("Vth (linear)", "vth-linear"),
        ("ﬁt n²", "fit-n2"),
        ("Straße", "stra-e"),
        ("Hall_bar.v2", "hall-bar-v2"),
        ("Диод", ""),
        ("---", ""),
        ("", ""),
    ],
)
def test_name_table(shown, name):
    assert create.plugin_name(shown) == name


def test_no_dash_at_the_ends_after_the_cut():
    assert create.plugin_name("a" * 39 + " b") == "a" * 39
    assert create.plugin_name("!" * 50 + "a") == "a"
    assert create.plugin_name("a" * 50) == "a" * 40


def test_reserved_names_cover_what_pytest_needs():
    lock = tomllib.loads((REPO / "uv.lock").read_text(encoding="utf-8"))
    packages = {package["name"]: package for package in lock["package"]}
    needed, left = set(), ["pytest"]
    while left:
        name = left.pop()
        if name not in needed:
            needed.add(name)
            left += [d["name"] for d in packages[name].get("dependencies", ())]
    assert needed | {"nanoapp-sdk"} <= create.RESERVED


@pytest.mark.parametrize(
    "shown, code",
    [
        ("Диод", "name-no-letter"),
        ("\x00\n", "name-no-letter"),
        ("CON", "name-reserved"),
        ("lpt1", "name-reserved"),
        ("PyTest", "name-reserved"),
        ("Hall bar", "name-taken"),
        ("Diode test", "folder-exists"),
    ],
)
def test_a_name_that_is_refused(tmp_path, shown, code):
    (tmp_path / "diode-test").mkdir()  # even an empty folder is not written into
    problem = create.check_name(shown, tmp_path, ["Hall_Bar"])
    assert problem.code == code
    assert refusal(tmp_path, shown, taken=["Hall_Bar"]) == problem


def test_the_words_of_the_refusals(tmp_path):
    (tmp_path / "x").mkdir()
    said = [
        words(create.check_name(shown, tmp_path, ["a"]))[language]
        for shown in ("?", "con", "A", "x")
        for language in ("en", "it")
    ]
    folder = tmp_path / "x"
    assert said == [
        "Use at least one letter from a to z, or a digit.",
        "Serve almeno una lettera dalla a alla z, o una cifra.",
        "“con” is a reserved name. Choose another.",
        "“con” è un nome riservato. Sceglierne un altro.",
        "There is already a plugin named “a”. Choose another name.",
        "Esiste già un plugin di nome “a”. Scegliere un altro nome.",
        f"The folder {folder} already exists. Nothing was written. Choose another name.",
        f"La cartella {folder} esiste già. Non è stato scritto nulla. Scegliere un altro nome.",
    ]
    assert create.check_name("Fine", tmp_path, ["a"]) is None


@pytest.mark.parametrize("example", IDS)
@pytest.mark.parametrize("shown", NAMES)
def test_quote_backslash_accent_and_line_break(tmp_path, example, shown):
    folder = make(tmp_path, shown, example)
    assert folder == tmp_path / create.plugin_name(shown.replace("\n", ""))
    data = read(folder)
    assert data["project"]["name"] == folder.name
    clean = shown.replace("\n", "")
    assert [b["name"] for b in data["tool"]["nanoapp"]["declared"]] == [clean]
    for path in folder.glob("*.py"):
        ast.parse(path.read_bytes())
    assert manifest.check(folder) == []


def test_the_shown_name_is_cleaned_and_cut(tmp_path):
    folder = make(tmp_path, "  a\x00b\r\u2028\udc80" + "c" * 200)
    name = read(folder)["tool"]["nanoapp"]["declared"][0]["name"]
    assert name == "ab" + "c" * 78


def test_only_the_declared_names_change(tmp_path):
    analysis = make(tmp_path, "Mine", "peak-current")
    block = read(analysis)["tool"]["nanoapp"]["declared"][0]
    assert [c["label"] for c in block["columns"]][-1] == "Peak current"
    assert 'label="Peak current"' in (analysis / "peak_current.py").read_text("utf-8")
    driver = make(tmp_path, "My meter", "pretend-meter")
    code = (driver / "pretend_meter.py").read_text("utf-8")
    assert '(Link.ADDRESS, "My meter")' in code and '"Pretend meter")' not in code
    assert '"NanoApp,Pretend meter,0,1.0"' in code  # what the instrument answers


@pytest.mark.parametrize("example", IDS)
def test_created_plugin_checks_without_sync(tmp_path, example):
    folder = make(tmp_path, "Mine", example)
    done = subprocess.run(
        [sys.executable, "-B", "-m", "nanoapp_sdk", "check"],
        cwd=folder,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    (found,) = plugins.find([tmp_path])
    assert (found.name, found.problem) == ("mine", None)


@pytest.mark.parametrize("example", IDS)
def test_no_marker_and_no_old_name_left(tmp_path, example):
    source = create.FOLDER / example
    folder = make(tmp_path, "Mine", example)
    assert listing(folder) == sorted(
        path.name for path in [*source.glob("*.py"), source / "pyproject.toml"]
    )
    shown = next(e.name for e in create.EXAMPLES if e.id == example)
    for path in folder.iterdir():
        text = path.read_text("utf-8")
        assert "--8<--" not in text
        assert f'name = "{example}"' not in text
        assert f'name="{shown}",\n' not in text and f'name = "{shown}"\n' not in text
        assert b"\r" not in path.read_bytes()
    assert read(folder)["tool"]["uv"]["sources"] == {
        "nanoapp-sdk": {"path": "/somewhere/nanoapp-sdk"}
    }


def _writes(monkeypatch, fail_at: int, error: int = errno.ENOSPC) -> list:
    """Every call that writes counts; the one numbered ``fail_at`` fails, a file after half of
    it is on the disk."""
    calls = []
    real = {"mkdir": os.mkdir, "rename": os.rename, "write_text": Path.write_text}

    def step(name):
        def run(path, *args, **more):
            calls.append(name)
            if len(calls) == fail_at:
                if name == "write_text":
                    real[name](path, args[0][: len(args[0]) // 2], **more)
                raise OSError(error, os.strerror(error), str(path))
            return real[name](path, *args, **more)

        return run

    monkeypatch.setattr(os, "mkdir", step("mkdir"))
    monkeypatch.setattr(os, "rename", step("rename"))
    monkeypatch.setattr(Path, "write_text", step("write_text"))
    return calls


@pytest.mark.parametrize("example", IDS)
def test_full_disk_at_each_write_leaves_nothing(tmp_path, monkeypatch, example):
    (tmp_path / "other").mkdir()
    with monkeypatch.context() as patch:
        calls = _writes(patch, 0)
        make(tmp_path / "other", "Mine", example)
    assert calls.count("write_text") == 3 and calls.count("rename") == 1
    before = listing(tmp_path)
    for number in range(1, len(calls) + 1):
        with monkeypatch.context() as patch:
            _writes(patch, number)
            problem = refusal(tmp_path, "Mine", example)
        assert problem.code == "disk-full", calls[number - 1]
        assert listing(tmp_path) == before
    assert sentence(problem) == (
        "The disk is full. Nothing was created. Free some space and try again."
    )


def test_another_write_error_names_the_folder(tmp_path, monkeypatch):
    _writes(monkeypatch, 3, errno.EIO)
    problem = refusal(tmp_path)
    assert problem.code == "cannot-create"
    assert sentence(problem) == (
        f"{tmp_path} cannot be written: {os.strerror(errno.EIO)}. Nothing was created."
    )


def test_a_missing_parent_is_not_made(tmp_path):
    problem = refusal(tmp_path / "nowhere")
    assert problem.code == "cannot-create"
    assert not (tmp_path / "nowhere").exists()


@pytest.mark.skipif(
    sys.platform == "win32" or os.geteuid() == 0, reason="needs a folder mode"
)
def test_a_read_only_parent(tmp_path):
    tmp_path.chmod(stat.S_IRUSR | stat.S_IXUSR)
    try:
        assert refusal(tmp_path).code == "cannot-create"
    finally:
        tmp_path.chmod(stat.S_IRWXU)


@pytest.mark.parametrize("kind", ["empty folder", "folder", "file", "dangling link"])
def test_existing_folder_refused(tmp_path, monkeypatch, kind):
    target = tmp_path / "diode-test"

    def appear():
        if kind == "file":
            target.write_bytes(b"mine")
        elif kind == "dangling link":
            target.symlink_to(tmp_path / "gone")
        else:
            target.mkdir()
            if kind == "folder":
                (target / "mine").write_bytes(b"mine")

    if kind == "dangling link" and sys.platform == "win32":
        pytest.skip("links need a privilege")
    appear()
    assert refusal(tmp_path).code == "folder-exists"

    # ... and one that appears after the check, before the rename
    if target.is_symlink() or target.is_file():
        target.unlink()
    else:
        for path in target.iterdir():
            path.unlink()
        target.rmdir()
    real = create.check_name

    def check_then_appear(*args):
        problem = real(*args)
        appear()
        return problem

    monkeypatch.setattr(create, "check_name", check_then_appear)
    with pytest.raises(Refused) as refused:
        make(tmp_path)
    assert refused.value.problem.code == "folder-exists"
    assert [path.name for path in tmp_path.iterdir()] == ["diode-test"]
    if kind == "empty folder":
        assert list(target.iterdir()) == []


def test_unfinished_folder_is_not_found_by_find(tmp_path):
    """A process killed with the files written and the folder not yet renamed."""
    code = (
        "import os, sys, pathlib\n"
        "from nanoapp_core import create\n"
        "real = pathlib.Path.write_text\n"
        "def write(path, *a, **k):\n"
        "    real(path, *a, **k)\n"
        "    if path.name == 'pyproject.toml': os._exit(7)\n"
        "pathlib.Path.write_text = write\n"
        "create.create('iv-curve', 'Diode test', pathlib.Path(sys.argv[1]), sdk='{}')\n"
    )
    done = subprocess.run(
        [sys.executable, "-c", code, str(tmp_path)], timeout=120, check=False
    )
    assert done.returncode == 7
    (left,) = tmp_path.iterdir()
    assert left.name.startswith(".") and (left / "pyproject.toml").is_file()
    assert plugins.find([tmp_path]) == []
    assert make(tmp_path).is_dir()
