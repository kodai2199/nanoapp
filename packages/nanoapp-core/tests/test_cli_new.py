"""`new` of the command line (M10 R25): the app's own files, prepared in the author's folder.
Locking and building are fakes here: they need the package index, and have their own tests."""

import shutil
from pathlib import Path

import pytest

from nanoapp_core import cli, create, environments
from nanoapp_core.names import system_folders


@pytest.fixture
def prepared(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> list:
    """Throwaway system folders; returns the calls that would prepare a plugin."""
    for name in ("XDG_CONFIG_HOME", "APPDATA", "HOME", "USERPROFILE"):
        monkeypatch.setenv(name, str(tmp_path / "home"))
    calls: list = []
    for step in ("lock", "ensure"):
        monkeypatch.setattr(
            environments, step, lambda *args, step=step: calls.append((step, *args))
        )
    return calls


def files(folder: Path) -> dict[str, bytes]:
    return {path.name: path.read_bytes() for path in folder.iterdir()}


def test_lists_the_examples(prepared, capsys) -> None:
    assert cli.main(["new"]) == 0
    out = capsys.readouterr().out
    for example in create.EXAMPLES:
        assert example.id in out and example.sentence["en"] in out
    assert prepared == []


@pytest.mark.parametrize("example", [e.id for e in create.EXAMPLES])
def test_same_files_as_create(example, prepared, tmp_path, monkeypatch, capsys) -> None:
    (tmp_path / "app").mkdir()
    expected = files(create.create(example, "Diodo è", tmp_path / "app"))
    default = system_folders().settings / "plugins"  # not there yet
    (tmp_path / "rel").mkdir()
    monkeypatch.chdir(tmp_path)
    for more, new_in, parent in (
        ([], None, default),
        ([], tmp_path / "given", tmp_path / "given"),
        (["--to", "rel"], tmp_path / "unused", tmp_path / "rel"),  # uv needs it whole
    ):
        assert cli.main(["new", example, "Diodo è", *more], new_in=new_in) == 0
        folder = parent.resolve() / "diodo-e"
        assert files(folder) == expected
        assert prepared == [(step, "diodo-e", folder) for step in ("lock", "ensure")]
        assert str(folder) in capsys.readouterr().out
        prepared.clear()
        shutil.rmtree(folder)  # or its name is taken


def test_made_but_not_prepared_says_both(prepared, monkeypatch, capsys) -> None:
    def fails(plugin: str, folder: Path) -> None:
        raise environments.EnvironmentProblem(plugin, "build-failed", "no\nindex")

    monkeypatch.setattr(environments, "lock", fails)
    assert cli.main(["new", "iv-curve", "Diode"]) == 1
    out, err = capsys.readouterr()
    folder = system_folders().settings.resolve() / "plugins" / "diode"
    assert str(folder) in out and (folder / "pyproject.toml").is_file()
    assert err.startswith("error: the files are made") and "no index" in err
    assert err.count("\n") == 1


def test_refusal_is_one_line_and_returns_1(prepared, tmp_path, capsys) -> None:
    (tmp_path / "file").write_text("")
    assert cli.main(["new", "iv-curve", "Diode"]) == 0
    capsys.readouterr()
    prepared.clear()
    for args, words in (
        (["iv-curve", "!!!"], "at least one letter"),
        (["iv-curve", "con"], "reserved name"),
        # a name some plugin has, wherever the new one would go
        (["iv-curve", "Diode", "--to", str(tmp_path)], "already a plugin"),
        (["iv-curve", "New", "--to", str(tmp_path / "file")], "cannot be written"),
        (["iv-curve"], "name"),
        (["nope", "New"], "invalid choice"),
    ):
        assert cli.main(["new", *args]) == 1, args
        out, err = capsys.readouterr()
        assert out == "" and err.startswith("error: ") and err.count("\n") == 1, args
        assert words in err, args
    assert prepared == []
