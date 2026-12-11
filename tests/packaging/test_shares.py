"""Duration-balanced test shares (scripts/shares.py) and the durations the root conftest records."""

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent.parent
_spec = importlib.util.spec_from_file_location("shares", REPO / "scripts" / "shares.py")
assert _spec is not None and _spec.loader is not None
shares = importlib.util.module_from_spec(_spec)
sys.modules["shares"] = shares
_spec.loader.exec_module(shares)

SKEWED = {"big": 10.0, "a": 4.0, "b": 3.0, "c": 3.0, "d": 2.0, "e": 2.0}


def test_every_test_is_in_exactly_one_share() -> None:
    ids = [f"t{i}" for i in range(25)]
    durations = {nodeid: float(i % 7) for i, nodeid in enumerate(ids[:20])}
    for n in (1, 3, 6):
        parts = [shares.share(ids, k, n, durations) for k in range(1, n + 1)]
        assert sorted(x for part in parts for x in part) == sorted(ids)


def test_longest_first_balances_a_skewed_set() -> None:
    parts = [shares.share(list(SKEWED), k, 2, SKEWED) for k in (1, 2)]
    assert parts == [{"big", "d"}, {"a", "b", "c", "e"}]  # 12 s and 12 s


def test_unknown_test_counts_as_the_median() -> None:
    # recorded 9, 5, 1: the median is 5, so "new" weighs 5 and the shares come out 9+1 | 5+5
    durations = {"x": 9.0, "y": 5.0, "z": 1.0}
    parts = [shares.share(["x", "y", "z", "new"], k, 2, durations) for k in (1, 2)]
    assert parts == [{"x", "z"}, {"y", "new"}]
    # nothing recorded: every test weighs 1.0, dealt round-robin by name
    ids = ["d", "c", "b", "a"]
    assert shares.share(ids, 1, 2, {}) == {"a", "c"}


def test_share_does_not_depend_on_the_input_order() -> None:
    ids = list(SKEWED) + ["new1", "new2"]
    forward = [shares.share(ids, k, 3, SKEWED) for k in (1, 2, 3)]
    backward = [shares.share(ids[::-1], k, 3, SKEWED) for k in (1, 2, 3)]
    assert forward == backward


@pytest.mark.parametrize("k, n", [(0, 3), (4, 3), (-1, 2)])
def test_bad_share_number_is_refused(k: int, n: int) -> None:
    with pytest.raises(ValueError):
        shares.share(["a"], k, n, {})


def test_quick_keeps_the_fast_and_the_new_tests() -> None:
    durations = {"fast": 0.2, "edge": 1.0, "slow": 1.5}
    assert shares.quick(["fast", "edge", "slow", "new"], durations) == {
        "fast",
        "edge",
        "new",
    }
    assert shares.quick(["fast", "slow"], durations, over=2.0) == {"fast", "slow"}


def _write(folder: Path, name: str, data: dict) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_merge_maps_the_runner_os_to_the_platform(tmp_path: Path) -> None:
    paths = [
        _write(tmp_path, "durations-Linux-1.json", {"a": 1.0}),
        _write(tmp_path, "durations-Windows-1.json", {"a": 2.0}),
        _write(tmp_path, "durations-macOS-3.json", {"a": 3.0}),
    ]
    assert shares.merge(paths) == {
        "linux": {"a": 1.0},
        "win32": {"a": 2.0},
        "darwin": {"a": 3.0},
    }


def test_merge_keeps_the_maximum_and_rounds(tmp_path: Path) -> None:
    paths = [
        _write(tmp_path, "durations-Linux-1.json", {"a": 1.234, "b": 0.004}),
        _write(tmp_path, "durations-Linux-2.json", {"a": 2.3456, "c": 5}),
    ]
    assert shares.merge(paths) == {"linux": {"a": 2.35, "b": 0.0, "c": 5}}


def test_merge_refuses_a_file_of_an_unknown_system(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        shares.merge([_write(tmp_path, "durations-Plan9-1.json", {})])


def _cli(*args: object) -> None:
    subprocess.run(
        [sys.executable, str(REPO / "scripts" / "shares.py"), *map(str, args)],
        check=True,
        capture_output=True,
    )


def test_merge_command_reads_nested_folders_and_keeps_an_absent_platform(
    tmp_path: Path,
) -> None:
    down = tmp_path / "down"
    _write(down / "durations-Linux-1", "durations-Linux-1.json", {"b": 2.0, "a": 1.0})
    _write(down / "durations-Linux-2", "durations-Linux-2.json", {"a": 1.5})
    _write(down / "durations-Windows-1", "durations-Windows-1.json", {"a": 9.0})
    into = tmp_path / "out" / "durations.json"
    into.parent.mkdir()
    old = {"darwin": {"a": 7.0}, "linux": {"gone": 1.0}}
    into.write_text(json.dumps(old), encoding="utf-8")
    _cli("merge", down, "--into", into)
    text = into.read_text(encoding="utf-8")
    assert text.endswith("}\n")
    assert json.loads(text) == {
        "darwin": {"a": 7.0},
        "linux": {"a": 1.5, "b": 2.0},
        "win32": {"a": 9.0},
    }
    assert text == json.dumps(json.loads(text), sort_keys=True, indent=1) + "\n"


def test_a_run_records_each_tests_seconds(tmp_path: Path) -> None:
    (tmp_path / "test_tiny.py").write_text(
        "import pytest\n\n\n"
        "@pytest.fixture\ndef fix():\n    yield\n\n\n"
        "def test_a(fix):\n    pass\n\n\n"
        "@pytest.mark.parametrize('x', [1, 2])\ndef test_b(x):\n    pass\n",
        encoding="utf-8",
    )
    # the nested run is outside the repository: it takes the root conftest's hooks through its own
    (tmp_path / "conftest.py").write_text(
        "import importlib.util\n"
        f"spec = importlib.util.spec_from_file_location('root_conftest', {str(REPO / 'conftest.py')!r})\n"
        "root = importlib.util.module_from_spec(spec)\n"
        "spec.loader.exec_module(root)\n"
        "pytest_runtest_logreport = root.pytest_runtest_logreport\n"
        "pytest_sessionfinish = root.pytest_sessionfinish\n",
        encoding="utf-8",
    )
    out = tmp_path / "durations.json"
    done = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "-p",
            "no:cacheprovider",
            "test_tiny.py",
        ],
        cwd=tmp_path,
        env={**os.environ, "NANOAPP_TEST_DURATIONS": str(out)},
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    recorded = json.loads(out.read_text(encoding="utf-8"))
    assert sorted(recorded) == [
        "test_tiny.py::test_a",
        "test_tiny.py::test_b[1]",
        "test_tiny.py::test_b[2]",
    ]
    assert all(seconds >= 0 for seconds in recorded.values())
