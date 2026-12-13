"""No slot of any bridge lets an exception reach the QML, whatever it is given (M4 spec, step 5)."""

import inspect
import itertools
from pathlib import Path
from typing import Any

import pytest
from nanoapp.bridges import settings as settings_module
from PySide6.QtCore import QMetaMethod

from tests.bridges_support import Set, act, collect, make_project, make_run
from tests.bridges_support import make_user

pytest_plugins = ("tests.bridges_support",)


def collect_into(bridge: Any, seen: list[tuple[str, Any]]) -> None:
    """Add the ``(code, facts)`` of each refusal of the bridge to ``seen``."""
    if hasattr(bridge, "events"):
        bridge.events.connect(
            lambda event: (
                event["ok"]
                or seen.append((event["problem"]["code"], event["problem"]["facts"]))
            )
        )
    else:
        bridge.refusedProblem.connect(
            lambda _action, problem: seen.append((problem["code"], problem["facts"]))
        )


def slots(bridge: Any) -> list[tuple[str, list[str]]]:
    """``(name, parameter types)`` of every slot the bridge itself declares."""
    meta = type(bridge).staticMetaObject
    found = []
    for index in range(meta.methodOffset(), meta.methodCount()):
        method = meta.method(index)
        if method.methodType() == QMetaMethod.MethodType.Slot:
            found.append(
                (
                    bytes(method.name().data()).decode(),
                    [bytes(t.data()).decode() for t in method.parameterTypes()],
                )
            )
    return found


def test_every_slot_is_covered(bridges: Set) -> None:
    names = {
        type(bridge).__name__: {name for name, _ in slots(bridge)}
        for bridge in vars(bridges).values()
        if hasattr(bridge, "metaObject")
    }
    assert {"chooseUser", "saveWindowSize", "setScheme"} <= set(bridges.shell._acts)
    assert {"create", "remove", "runCount", "refresh"} <= names["Users"]
    assert {"setDataFolder", "pathFromUrl", "openDataFolder"} <= set(
        bridges.settings._acts
    )
    assert {"setLanguage"} <= set(bridges.language._acts)
    assert {"openFolder"} <= names["Users"] & names["Projects"]
    assert {"find", "go", "setCommands", "refresh"} <= names["Finder"]


def test_no_slot_raises_and_none_fails_more_than_once(
    bridges: Set,
    tmp_path: Path,
    trashed: list[Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings_module, "open_folder", lambda path: True)
    afile = tmp_path / "afile"
    afile.write_text("x", encoding="utf-8")
    hostile_text = [
        "",
        "\0",
        "a\0b",
        "/\0",
        "/tmp/a\0b",
        "x" * 5000,
        "/" + "x" * 5000,
        "../..",
        "..",
        ".",
        "/",
        str(afile),
        str(afile / "inside"),
        "file:///\0",
        "C:\\x",
    ]
    hostile_int = [-1, 0, 5, 2**31 - 1, -(2**31)]
    hostile_list = [
        [],
        [None],
        [1],
        ["x"],
        [[]],
        [{}],
        [{"id": "a"}],
        [{"id": 1, "title": 2}],
        [{"id": "a\0", "title": "b\0"}],
        [{"id": "ok", "title": "fine"}],
    ]
    hostile_map = [
        {},
        {"kind": "user"},
        {"kind": 5, "user": 3},
        {"kind": "user", "user": "\0"},
        {"kind": "user", "user": "../.."},
        {"kind": "project", "user": "x", "project": "../.."},
        {"kind": "project", "user": "a\0", "project": "a\0"},
        {"kind": "project", "user": 1, "project": 2},
        {"kind": "command", "command": "x"},
    ]
    pool_of_annotation = {
        "str": hostile_text,
        "int": hostile_int,
        "bool": [True, False],
        "object": [*hostile_text, True, 5, None],
    }
    pool_of = {
        "QString": hostile_text,
        "QVariantList": hostile_list,
        "QVariantMap": hostile_map,
    }

    # A user, a project and a run to give the slots something real to work on.
    folder = make_user(bridges, "Anna")
    assert bridges.shell.chooseUser(folder)
    make_project(bridges, "g")
    make_run(bridges.context.data_folder.path / folder / "g" / "r1")
    bridges.shell.chooseProject("g")
    all_bridges = [b for b in vars(bridges).values() if hasattr(b, "metaObject")]
    seen: list[tuple[str, Any]] = []
    for bridge in all_bridges:
        collect_into(bridge, seen)

    calls = 0
    for bridge in all_bridges:
        for name, method in getattr(bridge, "_acts", {}).items():
            pools = [
                pool_of_annotation[p.annotation]
                for p in list(inspect.signature(method).parameters.values())[1:]
            ]
            names = [p for p in list(inspect.signature(method).parameters)[1:]]
            for args in itertools.product(*pools):
                seen.clear()
                bridge.act(name, dict(zip(names, args)))
                calls += 1
                assert len(seen) <= 1, (type(bridge).__name__, name, args, seen)
        for name, types in slots(bridge):
            if name in ("remove", "act"):
                continue  # covered below, with a user worth keeping
            pools = [pool_of.get(t, hostile_int) for t in types]
            for args in itertools.product(*pools):
                seen.clear()
                getattr(bridge, name)(*args)
                calls += 1
                assert len(seen) <= 1, (type(bridge).__name__, name, args, seen)
    assert calls > 100

    # remove is given hostile names; the right user and project are put back each time.
    for bridge, name in ((bridges.users, "remove"), (bridges.projects, "remove")):
        for text, count in itertools.product(hostile_text, hostile_int):
            seen.clear()
            assert getattr(bridge, name)(text, count) is False
            assert len(seen) == 1 and seen[0][0] in ("not-found", "invalid-value")
    assert trashed == []
    assert (
        bridges.context.data_folder.path / folder / "g" / "r1" / "run.json"
    ).is_file()


def test_a_nul_in_a_name_is_invalid_not_an_exception(bridges: Set) -> None:
    failures = collect(bridges.shell)
    assert not act(bridges.shell, "chooseUser", folder="a\0b")["ok"]
    assert [code for code, _ in failures] in (["not-found"], ["invalid-value"])
