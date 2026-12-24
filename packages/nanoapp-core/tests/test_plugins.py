import sys
from pathlib import Path

import pytest
from nanoapp_core import environments, index, plugins, reading, sources
from nanoapp_sdk import manifest as sdk_manifest
from nanoapp_sdk.tooling import manifest as authoring, strings
from nanoapp_core.problems import sentence
from nanoapp_core.plugins import (
    Plugin,
    PluginEntry,
    PluginNotFound,
    find,
    resolve,
)
from nanoapp_sdk.problem import Problem
from nanoapp_sdk.spec import FORMAT
from nanoapp_sdk.tooling import manifest
from nanoapp_sdk.spec import spec_from_data

REPO = Path(__file__).resolve().parents[3]


def block(ref: str, kind: str = "experiment", name: str = "Demo") -> dict:
    if kind == "experiment":
        return {
            "format": FORMAT,
            "entry": ref,
            "kind": kind,
            "name": name,
            "roles": [{"name": "gate", "kind": "SourceMeter"}],
            "columns": [{"name": "x", "unit": "V"}],
            "plots": [],
            "parameters": [],
        }
    return {
        "format": FORMAT,
        "entry": ref,
        "kind": kind,
        "name": name,
        "roles": [],
        "channels": [],
    }


def make(
    root: Path,
    folder: str,
    name: str | None = None,
    entries: tuple[str, ...] = ("demo_mod:demo",),
    kinds: dict[str, str] | None = None,
    sync: bool = True,
    systems: tuple[str, ...] | None = None,
    code: str | None = "raise RuntimeError('imported')\n",
) -> Path:
    """Write a plugin folder under root; the generated part is written by hand."""
    path = root / folder
    path.mkdir(parents=True)
    lines = ["[project]", f'name = "{name or folder}"', 'version = "1.2.3"', ""]
    lines += [
        "[tool.nanoapp]",
        "entries = [" + ", ".join(f'"{e}"' for e in entries) + "]",
    ]
    if systems is not None:
        lines.append("systems = [" + ", ".join(f'"{s}"' for s in systems) + "]")
    text = "\n".join(lines) + "\n"
    if sync:
        kinds = kinds or {}
        blocks = [block(e, kinds.get(e, "experiment"), f"Name of {e}") for e in entries]
        text += "\n" + manifest.render(blocks)
    (path / "pyproject.toml").write_text(text)
    if code is not None:
        module = entries[0].partition(":")[0]
        (path / f"{module}.py").write_text(code)
    return path


def test_find_lists_a_plugin(tmp_path: Path) -> None:
    folder = make(tmp_path, "demo", entries=("demo_mod:demo",))
    (found,) = find([tmp_path], system="linux")
    assert (found.name, found.version, found.folder) == ("demo", "1.2.3", folder)
    assert found.problem is None and found.warnings == () and found.requires == ()
    assert found.systems == ("windows", "linux", "macos")
    (entry,) = found.entries
    assert (entry.plugin, entry.ref, entry.kind) == (
        "demo",
        "demo_mod:demo",
        "experiment",
    )
    assert entry.name == "Name of demo_mod:demo"
    assert entry.spec == spec_from_data(
        block("demo_mod:demo", name="Name of demo_mod:demo")
    )


def test_find_skips_other_folders_silently(tmp_path: Path) -> None:
    make(tmp_path, "good")
    make(tmp_path, ".hidden")
    (tmp_path / "plain").mkdir()
    (tmp_path / "other").mkdir()
    (tmp_path / "other" / "pyproject.toml").write_text('[project]\nname = "other"\n')
    (tmp_path / "file.txt").write_text("not a folder")
    assert [p.name for p in find([tmp_path])] == ["good"]


def test_find_skips_missing_search_folder_and_finds_nothing_in_none(
    tmp_path: Path,
) -> None:
    assert find([]) == [] and find([tmp_path]) == []
    make(tmp_path, "good")
    assert [p.name for p in find([tmp_path / "nope", tmp_path])] == ["good"]


def test_find_sorts_by_name_across_folders(tmp_path: Path) -> None:
    make(tmp_path / "a", "zeta")
    make(tmp_path / "b", "alpha")
    make(tmp_path / "b", "mid")
    assert [p.name for p in find([tmp_path / "a", tmp_path / "b"])] == [
        "alpha",
        "mid",
        "zeta",
    ]


def test_find_imports_nothing(tmp_path: Path) -> None:
    folder = make(
        tmp_path,
        "boom",
        entries=("never_imported_boom:demo",),
        code="raise RuntimeError('imported')\n",
    )
    make(tmp_path, "nofile", entries=("never_imported_missing:demo",), code=None)
    before_path = list(sys.path)
    found = find([tmp_path])
    assert [p.problem for p in found] == [None, None]
    assert "never_imported_boom" not in sys.modules
    assert "never_imported_missing" not in sys.modules
    assert str(folder) not in sys.path
    assert sys.path == before_path


def test_a_pyproject_saved_with_a_bom_is_a_plugin_like_any_other(
    tmp_path: Path,
) -> None:
    path = make(tmp_path, "demo") / "pyproject.toml"
    path.write_bytes(path.read_text("utf-8").encode("utf-8-sig"))
    (found,) = plugins.find([tmp_path])
    assert found.problem is None and [e.name for e in found.entries] == [
        "Name of demo_mod:demo"
    ]


PROJECT = '[project]\nname = "demo"\n[tool.nanoapp]\nentries = ["demo:demo"]\n'
PLUGIN_RECORD = '[[plugin]]\nkind = "folder"\nname = "demo"\npath = "/p"\n'


@pytest.mark.parametrize(
    "file, text, read",
    [
        ("pyproject.toml", PROJECT, environments._project),
        ("pyproject.toml", PROJECT, reading._project),
        ("pyproject.toml", PROJECT, plugins._is_plugin),
        ("pyproject.toml", PROJECT, sdk_manifest.read_table),
        ("pyproject.toml", PROJECT, lambda f: authoring._text(f / "pyproject.toml")),
        ("strings.toml", '[demo]\nen = "a"\n', strings.read),
        ("plugins.toml", PLUGIN_RECORD, sources._load),
        (
            "index.toml",
            "version = 1\n",
            lambda f: index.parse((f / "index.toml").read_text("utf-8")),
        ),
    ],
)
def test_a_toml_file_a_person_edits_is_read_past_a_bom(tmp_path, file, text, read):
    (tmp_path / file).write_text(text, encoding="utf-8")
    plain = read(tmp_path)
    (tmp_path / file).write_text(text, encoding="utf-8-sig")
    assert read(tmp_path) == plain


def test_invalid_toml_is_a_problem_not_a_crash(tmp_path: Path) -> None:
    make(tmp_path, "good")
    bad = tmp_path / "bad"
    bad.mkdir()
    (bad / "pyproject.toml").write_text("[tool.nanoapp\nentries = [\n")
    found = {p.name: p for p in find([tmp_path])}
    assert found["good"].problem is None
    assert found["bad"].problem and "not valid TOML" in sentence(found["bad"].problem)
    assert found["bad"].entries == ()
    assert found["bad"].version == ""
    assert found["bad"].folder == bad


@pytest.mark.parametrize(
    "extra, message",
    [
        ('colour = "red"', "unknown key 'colour'"),
        ('entries = ["not an entry"]', "must be text like"),
        ('systems = ["amiga"]', "unknown system"),
    ],
)
def test_mistaken_manifest_gives_the_sdk_message(
    tmp_path: Path, extra: str, message: str
) -> None:
    make(tmp_path, "good")
    bad = tmp_path / "bad"
    bad.mkdir()
    (bad / "pyproject.toml").write_text(
        '[project]\nname = "bad"\nversion = "2.0"\n\n'
        "[tool.nanoapp]\n"
        + ("" if extra.startswith("entries") else 'entries = ["m:o"]\n')
        + extra
        + "\n"
    )
    found = {p.name: p for p in find([tmp_path])}
    assert found["good"].problem is None and len(found["good"].entries) == 1
    assert found["bad"].problem and message in sentence(found["bad"].problem)
    assert found["bad"].entries == ()


def test_partly_synced_manifest_tells_to_sync(tmp_path: Path) -> None:
    folder = make(tmp_path, "part", entries=("demo_mod:a", "demo_mod:b"))
    text = (folder / "pyproject.toml").read_text()
    # Drop the second generated table.
    head, _, tail = text.partition("[[tool.nanoapp.declared]]")
    first, _, _second = tail.partition("[[tool.nanoapp.declared]]")
    (folder / "pyproject.toml").write_text(
        head + "[[tool.nanoapp.declared]]" + first + manifest.END + "\n"
    )
    (found,) = find([tmp_path])
    assert found.problem and "python -m nanoapp_sdk sync" in sentence(found.problem)
    assert found.entries == ()


def test_system_defaults_to_the_current_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    make(tmp_path, "demo", systems=("windows",))
    monkeypatch.setattr(plugins, "current_system", lambda: "linux")
    (found,) = find([tmp_path])
    assert found.warnings == (
        Problem("not-declared", {"plugin": "demo", "system": "linux"}),
    )
    assert found.problem is None
    assert len(found.entries) == 1


def test_declared_system_gives_no_warning(tmp_path: Path) -> None:
    make(tmp_path, "demo", systems=("windows",))
    (found,) = find([tmp_path], system="windows")
    assert found.warnings == ()
    (other,) = find([tmp_path], system="macos")
    assert other.warnings == (
        Problem("not-declared", {"plugin": "demo", "system": "macos"}),
    )
    assert other.problem is None


def make_set(tmp_path: Path) -> list[Plugin]:
    make(
        tmp_path,
        "exp",
        entries=("m:one",),
    )
    make(
        tmp_path,
        "many",
        entries=("m:a", "m:b", "m:drv"),
        kinds={"m:drv": "driver"},
    )
    make(tmp_path, "drv", entries=("d:d",), kinds={"d:d": "driver"})
    make(tmp_path, "broken", sync=False)
    return find([tmp_path])


def test_resolve_by_plugin_name(tmp_path: Path) -> None:
    found = make_set(tmp_path)
    assert resolve(found, "exp", "experiment").ref == "m:one"
    assert resolve(found, "drv", "driver").ref == "d:d"
    assert resolve(found, "many", "driver").ref == "m:drv"


def test_resolve_by_full_reference(tmp_path: Path) -> None:
    found = make_set(tmp_path)
    entry = resolve(found, "many:m:b", "experiment")
    assert (entry.plugin, entry.ref, entry.kind) == ("many", "m:b", "experiment")


# The texts the app shows carry a stable code and facts (the English stays).


def test_a_manifest_that_cannot_be_read_is_a_coded_problem(tmp_path: Path) -> None:
    folder = tmp_path / "bad"
    folder.mkdir()
    (folder / "pyproject.toml").write_text(
        '[project]\nname = "bad"\n[tool.nanoapp]\nentries = 3\n', encoding="utf-8"
    )
    (found,) = find([tmp_path], system="linux")
    assert isinstance(found.problem, Problem)
    assert found.problem.code == "manifest"
    # the SDK's own sentence is the fact: the app quotes it as the tool's words


def test_a_missing_generated_part_is_a_coded_problem(tmp_path: Path) -> None:
    folder = make(tmp_path, "fresh", sync=False)
    (found,) = find([tmp_path], system="linux")
    assert isinstance(found.problem, Problem)
    assert found.problem.code == "not-generated"
    assert found.problem.facts["folder"] == str(folder)
    assert found.problem.facts["ref"] == "demo_mod:demo"
    assert "python -m nanoapp_sdk sync" in sentence(
        found.problem
    )  # the English text stays


def test_a_second_folder_of_the_same_plugin_is_a_coded_problem(tmp_path: Path) -> None:
    first = make(tmp_path / "a", "one", name="same")
    second = make(tmp_path / "b", "two", name="same")
    found = find([tmp_path / "a", tmp_path / "b"], system="linux")
    ignored = next(p for p in found if p.problem is not None)
    assert ignored.problem.code == "duplicate"
    assert ignored.problem.facts == {"name": "same", "other": str(first)}
    assert ignored.folder == second


def test_a_language_the_app_lacks_is_a_note_with_a_code() -> None:
    notes = plugins._language_notes("poly", [_entry_with_name({"en": "A", "xx": "B"})])
    (note,) = notes
    assert note.code == "language"
    assert note.facts["languages"] == ["xx"]
    assert "xx" in sentence(note)


def _entry_with_name(name: dict):
    from nanoapp_sdk.spec import spec_from_data

    data = block("m:f")
    data["name"] = name
    return PluginEntry("poly", "m:f", spec_from_data(data))


def test_resolving_a_broken_plugin_says_why_in_a_code(tmp_path: Path) -> None:
    found = make_set(tmp_path)
    with pytest.raises(PluginNotFound) as caught:
        resolve(found, "broken", "experiment")
    assert caught.value.problem.code == "plugin-unusable"
    assert caught.value.problem.facts["plugin"] == "broken"


def test_resolving_an_unknown_plugin_names_the_ones_found(tmp_path: Path) -> None:
    found = make_set(tmp_path)
    with pytest.raises(PluginNotFound) as caught:
        resolve(found, "ghost", "experiment")
    assert caught.value.problem.code == "no-plugin"
    assert caught.value.problem.facts["plugin"] == "ghost"
    assert "exp" in caught.value.problem.facts["found"]


def test_resolving_a_missing_kind_or_ambiguous_entry_has_codes(tmp_path: Path) -> None:
    found = make_set(tmp_path)
    with pytest.raises(PluginNotFound) as caught:
        resolve(found, "exp", "driver")
    assert (caught.value.problem.code, caught.value.problem.facts["kind"]) == (
        "no-entry",
        "driver",
    )
    with pytest.raises(PluginNotFound) as caught:
        resolve(found, "many", "experiment")
    assert caught.value.problem.code == "many-entries"
    assert "m:a" in caught.value.problem.facts["refs"]
