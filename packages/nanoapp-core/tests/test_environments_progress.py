"""What uv says while it builds is read as progress; a network failure is said in words."""

import stat
import sys
import threading
from pathlib import Path

import pytest

from nanoapp_core import environments
from nanoapp_core.environments import EnvironmentProblem, ensure
from nanoapp_core.plugins import environment_problem
from nanoapp_core.problems import words
from nanoapp_core.uvprogress import Progress, UvProgress, network_cause

posix_only = pytest.mark.skipif(sys.platform == "win32", reason="needs a shell script")
WAIT = 10.0

# Lines as uv 0.13 wrote them to a pipe (`uv sync --color never` on a local index), and the
# Python download line as uv documents it.
UV_LINES = [
    ("Using CPython 3.14.6", None),
    ("Creating virtual environment at: /tmp/x/venv", None),
    ("Resolved 4 packages in 0.56ms", Progress("fetching")),
    (
        "Downloading tinyone (2.9MiB)",
        Progress("downloading", "tinyone", "2.9MiB", 0, 1),
    ),
    (
        "Downloading tinytwo (195.5KiB)",
        Progress("downloading", "tinytwo", "195.5KiB", 0, 2),
    ),
    (" Downloaded tinytwo", Progress("downloading", "tinyone", "2.9MiB", 1, 2)),
    (" Downloaded tinyone", Progress("downloading", "", "", 2, 2)),
    ("Prepared 3 packages in 5ms", Progress("installing", done=3)),
    ("Installed 3 packages in 4ms", Progress("installed")),
    (" + tinyone==1.0", None),
    (
        "Downloading cpython-3.14.6-linux-x86_64-gnu (download) (31.5MiB)",
        Progress("python", "cpython-3.14.6-linux-x86_64-gnu", "31.5MiB"),
    ),
    (
        "Downloading cpython-3.12.5-linux-x86_64-gnu (download)",
        Progress("python", "cpython-3.12.5-linux-x86_64-gnu"),
    ),
    ("warning: something odd", None),
    ("", None),
]


def test_uvs_lines_are_read_as_progress():
    reader = UvProgress()
    for line, want in UV_LINES:
        assert reader.feed(line) == want, line


def test_a_fraction_is_told_only_for_downloads():
    assert Progress("downloading", "a", "1MiB", 1, 4).fraction == 0.25
    assert Progress("resolving").fraction == -1
    assert Progress("python", "cpython").fraction == -1


@pytest.mark.parametrize(
    "text, cause",
    [
        (
            "error: Failed to fetch: http://x/simple/a/\n  cause: Connection refused (os error 111)",
            "no-connection",
        ),
        (
            "  cause: dns error: failed to lookup address information: Name or service not known",
            "no-connection",
        ),
        ("  cause: Temporary failure in name resolution", "no-connection"),
        ("  cause: Network is unreachable (os error 101)", "no-connection"),
        (
            "error: Request failed after 3 retries\n  cause: operation timed out",
            "network-timeout",
        ),
        (
            "Failed to download distribution due to network timeout. Try increasing UV_HTTP_TIMEOUT",
            "network-timeout",
        ),
        ("error: No solution found when resolving dependencies", ""),
        ("", ""),
    ],
)
def test_uvs_words_name_the_network(text, cause):
    assert network_cause(text) == cause


def lone_plugin(tmp_path: Path) -> Path:
    folder = tmp_path / "plug"
    folder.mkdir()
    (folder / "pyproject.toml").write_text("[project]\n", encoding="utf-8")
    (folder / "uv.lock").write_text("", encoding="utf-8")
    return folder


def fake_uv(tmp_path: Path, body: str) -> str:
    uv = tmp_path / "fake-uv"
    uv.write_text("#!/bin/sh\nmkdir -p .venv\n" + body, encoding="utf-8")
    uv.chmod(uv.stat().st_mode | stat.S_IEXEC)
    return str(uv)


@pytest.fixture
def no_real_env(monkeypatch):
    monkeypatch.setattr(environments, "_interpreter", lambda target: target / "python")
    monkeypatch.setattr(environments, "is_current", lambda folder: False)


@posix_only
def test_progress_is_heard_while_uv_still_runs(tmp_path, no_real_env):
    # uv waits for a file the test makes after it saw the line before: the lines are read as they come
    gate = tmp_path / "gate"
    uv = fake_uv(
        tmp_path,
        f'''echo "Resolved 2 packages in 1ms" >&2
n=0; while [ ! -e "{gate}1" ] && [ $n -lt 500 ]; do sleep 0.02; n=$((n+1)); done
echo "Downloading numpy (12.3MiB)" >&2
n=0; while [ ! -e "{gate}2" ] && [ $n -lt 500 ]; do sleep 0.02; n=$((n+1)); done
echo "Prepared 2 packages in 1s" >&2
''',
    )
    heard: list[Progress] = []

    def hear(event: Progress) -> None:
        heard.append(event)
        if event.step == "fetching":
            Path(f"{gate}1").write_text("")
        if event.step == "downloading":
            Path(f"{gate}2").write_text("")

    ensure("plug", lone_plugin(tmp_path), uv=uv, progress=hear, timeout=WAIT)
    assert heard == [
        Progress("resolving"),
        Progress("fetching"),
        Progress("downloading", "numpy", "12.3MiB", 0, 1),
        Progress("installing", done=2),
    ]


@posix_only
def test_uv_is_asked_for_no_colour(tmp_path, no_real_env):
    uv = fake_uv(tmp_path, f'echo "$@" > "{tmp_path}/args"\n')
    ensure("plug", lone_plugin(tmp_path), uv=uv)
    assert "--color never" in (tmp_path / "args").read_text()


@posix_only
@pytest.mark.parametrize(
    "uv_says, network, sentence",
    [
        (
            "error: Failed to fetch: http://x/\n  cause: Connection refused (os error 111)",
            "no-connection",
            "There is no connection to the package index",
        ),
        (
            "error: Request failed\n  cause: operation timed out",
            "network-timeout",
            "The download timed out",
        ),
        ("error: boom", "", "Building the environment of plugin plug failed"),
    ],
)
def test_a_network_failure_is_said_in_words_and_keeps_uvs_lines(
    tmp_path, no_real_env, uv_says, network, sentence
):
    uv = fake_uv(tmp_path, f"cat >&2 <<'EOF'\n{uv_says}\nEOF\nexit 2\n")
    with pytest.raises(EnvironmentProblem) as caught:
        ensure("plug", lone_plugin(tmp_path), uv=uv)
    problem = caught.value
    assert (problem.cause, problem.network) == ("build-failed", network)
    assert str(problem).startswith(sentence)
    assert uv_says.splitlines()[-1].strip() in problem.detail
    said = words(environment_problem(problem))
    if network:
        assert uv_says.splitlines()[-1].strip() in said["en"]
        assert {
            "no-connection": "No connection",
            "network-timeout": "The download timed out",
        }[network] in said["en"]
        assert {
            "no-connection": "Nessuna connessione",
            "network-timeout": "Il download è scaduto",
        }[network] in said["it"]
    else:
        assert said["en"].startswith("The plugin’s environment could not be built")


def test_the_timeout_still_ends_a_silent_uv(tmp_path, no_real_env):
    uv = fake_uv(tmp_path, "exec sleep 30\n") if sys.platform != "win32" else None
    if uv is None:
        pytest.skip("needs a shell script")
    started = threading.Event()
    with pytest.raises(EnvironmentProblem) as caught:
        ensure(
            "plug",
            lone_plugin(tmp_path),
            uv=uv,
            timeout=0.5,
            progress=lambda e: started.set(),
        )
    assert caught.value.timeout == 0.5 and started.is_set()
