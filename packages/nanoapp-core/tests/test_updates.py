"""Updates: versions, the daily release check, how an install updates, the outcome line."""

from __future__ import annotations

import json
import subprocess
import sys
import tomllib
from datetime import date, timedelta
from pathlib import Path

import pytest

from nanoapp_core import updates
from nanoapp_core.updates import (
    Install,
    Outcome,
    Release,
    UpdateError,
    check,
    dismiss,
    how_to_update,
    install_command,
    newest,
    parse_version,
    prepare,
    read_install,
    read_outcome,
)

TODAY = date(2026, 12, 5)


def _rel(tag: str, **extra: object) -> dict:
    return {
        "tag_name": tag,
        "html_url": f"https://github.com/x/releases/tag/{tag}",
        **extra,
    }


class Fetcher:
    def __init__(self, releases: list[dict] | Exception) -> None:
        self.releases = releases
        self.calls = 0

    def __call__(self) -> list[dict]:
        self.calls += 1
        if isinstance(self.releases, Exception):
            raise self.releases
        return self.releases


# -- versions ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("v0.7.0", (0, 7, 0)),
        ("0.7.0", (0, 7, 0)),
        ("v1.10", (1, 10)),
        ("v0.7.0rc1", None),
        ("0.7.0-beta.1", None),
        ("0.7.0.dev3", None),
        ("sdk-v0.7.0", None),
        ("v", None),
        ("", None),
        ("1..2", None),
        ("v\u0661.0", None),
        ("\u0661.\u0662", None),
        ("1.\u0663", None),
        ("v1.\u06f2", None),
    ],
)
def test_parse_version(text: str, expected: tuple[int, ...] | None) -> None:
    assert parse_version(text) == expected


# -- newest -----------------------------------------------------------------------------------


def test_newest_takes_the_highest_plain_release() -> None:
    releases = [_rel("v0.9.0"), _rel("v0.10.0"), _rel("v0.2.1")]
    assert newest(releases) == Release("0.10.0", "v0.10.0", releases[1]["html_url"])


def test_newest_skips_sdk_tags_drafts_and_prereleases() -> None:
    releases = [
        _rel("sdk-v9.0.0"),
        _rel("v8.0.0", draft=True),
        _rel("v7.0.0", prerelease=True),
        _rel("v6.0.0rc1"),
        _rel("v0.7.0"),
    ]
    found = newest(releases)
    assert found is not None
    assert found.tag == "v0.7.0"


def test_newest_of_nothing_is_none() -> None:
    assert newest([]) is None
    assert newest([_rel("sdk-v1.0.0"), {"nope": 1}]) is None  # type: ignore[list-item]


# -- check ------------------------------------------------------------------------------------


def test_check_finds_a_newer_release_and_remembers_the_day(tmp_path: Path) -> None:
    state = tmp_path / "settings" / "update.json"
    fetch = Fetcher([_rel("v0.8.0"), _rel("v0.7.0")])
    found = check(state, "0.7.0", today=TODAY, fetch=fetch)
    assert found is not None
    assert (found.version, found.tag) == ("0.8.0", "v0.8.0")
    saved = json.loads(state.read_text(encoding="utf-8"))
    assert saved["day"] == TODAY.isoformat()
    assert saved["tag"] == "v0.8.0"


def test_check_asks_once_a_day(tmp_path: Path) -> None:
    state = tmp_path / "update.json"
    fetch = Fetcher([_rel("v0.8.0")])
    first = check(state, "0.7.0", today=TODAY, fetch=fetch)
    again = check(state, "0.7.0", today=TODAY, fetch=fetch)
    assert fetch.calls == 1
    assert again == first
    check(state, "0.7.0", today=TODAY + timedelta(days=1), fetch=fetch)
    assert fetch.calls == 2


def test_check_is_none_when_current_is_newest_or_newer(tmp_path: Path) -> None:
    fetch = Fetcher([_rel("v0.7.0")])
    assert check(tmp_path / "a.json", "0.7.0", today=TODAY, fetch=fetch) is None
    assert check(tmp_path / "b.json", "0.8.0", today=TODAY, fetch=fetch) is None


def test_check_is_none_for_a_current_it_cannot_read(tmp_path: Path) -> None:
    fetch = Fetcher([_rel("v0.8.0")])
    assert check(tmp_path / "a.json", "0.7.0.dev1", today=TODAY, fetch=fetch) is None


@pytest.mark.parametrize(
    "failure",
    [
        OSError("offline"),
        TimeoutError(),
        ValueError("bad json"),
        json.JSONDecodeError("x", "", 0),
    ],
)
def test_check_swallows_every_failure_and_does_not_record_the_day(
    tmp_path: Path, failure: Exception
) -> None:
    state = tmp_path / "update.json"
    fetch = Fetcher(failure)
    assert check(state, "0.7.0", today=TODAY, fetch=fetch) is None
    assert (
        not state.exists()
    )  # a failure does not use up the day: the next start asks again
    check(state, "0.7.0", today=TODAY, fetch=fetch)
    assert fetch.calls == 2


def test_check_keeps_the_old_answer_when_the_next_fetch_fails(tmp_path: Path) -> None:
    state = tmp_path / "update.json"
    check(state, "0.7.0", today=TODAY, fetch=Fetcher([_rel("v0.8.0")]))
    later = TODAY + timedelta(days=1)
    found = check(state, "0.7.0", today=later, fetch=Fetcher(OSError("offline")))
    assert found is not None
    assert found.version == "0.8.0"
    assert json.loads(state.read_text(encoding="utf-8"))["day"] == TODAY.isoformat()


@pytest.mark.parametrize("content", ["", "{not json", "[1, 2]", '"text"'])
def test_check_treats_a_broken_state_file_as_empty(
    tmp_path: Path, content: str
) -> None:
    state = tmp_path / "update.json"
    state.write_text(content, encoding="utf-8")
    fetch = Fetcher([_rel("v0.8.0")])
    assert check(state, "0.7.0", today=TODAY, fetch=fetch) is not None
    assert fetch.calls == 1


def test_dismiss_hides_that_version_until_a_newer_one(tmp_path: Path) -> None:
    state = tmp_path / "update.json"
    fetch = Fetcher([_rel("v0.8.0")])
    assert check(state, "0.7.0", today=TODAY, fetch=fetch) is not None
    dismiss(state, "0.8.0")
    assert check(state, "0.7.0", today=TODAY, fetch=fetch) is None
    tomorrow = TODAY + timedelta(days=1)
    assert check(state, "0.7.0", today=tomorrow, fetch=fetch) is None
    newer = Fetcher([_rel("v0.9.0"), _rel("v0.8.0")])
    found = check(state, "0.7.0", today=TODAY + timedelta(days=2), fetch=newer)
    assert found is not None
    assert found.version == "0.9.0"


def test_dismiss_creates_the_file_and_leaves_no_temp(tmp_path: Path) -> None:
    state = tmp_path / "deep" / "update.json"
    dismiss(state, "0.8.0")
    assert json.loads(state.read_text(encoding="utf-8"))["dismissed"] == "0.8.0"
    assert [p.name for p in state.parent.iterdir()] == ["update.json"]


def test_an_unwritable_state_folder_is_not_an_error(tmp_path: Path) -> None:
    blocker = tmp_path / "file"
    blocker.write_text("x", encoding="utf-8")
    state = blocker / "update.json"  # a file where a folder should be
    assert (
        check(state, "0.7.0", today=TODAY, fetch=Fetcher([_rel("v0.8.0")])) is not None
    )
    dismiss(state, "0.8.0")


# -- how this install updates -----------------------------------------------------------------


def test_read_install_defaults_to_tool(tmp_path: Path) -> None:
    assert read_install(tmp_path / "prefix") == Install("tool")


@pytest.mark.parametrize("kind", ["tool", "zip", "appimage", "brew", "aur", "winget"])
def test_read_install_reads_the_prefix_file(tmp_path: Path, kind: str) -> None:
    (tmp_path / "install.toml").write_text(f'kind = "{kind}"\n', encoding="utf-8")
    assert read_install(tmp_path) == Install(kind)


def test_read_install_falls_back_to_the_parent(tmp_path: Path) -> None:
    prefix = tmp_path / "app" / "venv"
    prefix.mkdir(parents=True)
    (prefix.parent / "install.toml").write_text('kind = "zip"\n', encoding="utf-8")
    assert read_install(prefix) == Install("zip")
    (prefix / "install.toml").write_text('kind = "brew"\n', encoding="utf-8")
    assert read_install(prefix) == Install("brew")  # the prefix's own file wins


@pytest.mark.parametrize("content", ['kind = "snap"\n', "kind = 3\n", "= broken", ""])
def test_read_install_unknown_or_broken_is_tool(tmp_path: Path, content: str) -> None:
    (tmp_path / "install.toml").write_text(content, encoding="utf-8")
    assert read_install(tmp_path) == Install("tool")


def test_how_to_update() -> None:
    assert how_to_update(Install("tool")) == ("self", "")
    assert how_to_update(Install("zip")) == ("page", "")
    assert how_to_update(Install("appimage")) == ("page", "")
    assert how_to_update(Install("brew")) == ("command", "brew upgrade nanoapp")
    assert how_to_update(Install("aur")) == ("command", "yay -Syu nanoapp-bin")
    assert how_to_update(Install("winget")) == (
        "command",
        f"winget upgrade {updates.WINGET_ID}",
    )


@pytest.mark.parametrize(
    ("folder", "kind"),
    [
        ("WinGet/Packages/kodai2199.NanoApp_x", "winget"),
        ("winget/packages/a/b", "winget"),
        ("WinGet/NanoApp", "zip"),
    ],
)
def test_read_install_a_zip_in_winget_packages_is_winget(
    tmp_path: Path, folder: str, kind: str
) -> None:
    package = tmp_path / folder
    (package / "python").mkdir(parents=True)
    (package / "install.toml").write_text('kind = "zip"\n', encoding="utf-8")
    assert read_install(package / "python") == Install(kind)


# -- prepare and the install command ----------------------------------------------------------


BASE = "https://github.com/kodai2199/nanoapp/releases/download"


def _requirements(tag: str) -> str:
    folder = f"{BASE}/{tag}"
    return (
        f"nanoapp @ {folder}/nanoapp-1.0-py3-none-any.whl\n"
        f"nanoapp-core @ {folder}/nanoapp_core-1.0-py3-none-any.whl\n"
        f"nanoapp-sdk @ {folder}/nanoapp_sdk-1.0-py3-none-any.whl\n"
    )


def _release_files(url: str) -> str:
    """What a release holds, for a fake download: constraints and requirements of that tag."""
    tag = url.split("/")[-2]
    if url.endswith("/install-requirements.txt"):
        return _requirements(tag)
    return f"pyside6=={'6.10.0' if tag == 'v0.8.0' else '6.9.0'}\n"


@pytest.mark.parametrize("current", ["", "0.7.0.dev1", "1.0rc1", "main"])
def test_prepare_refuses_a_running_version_it_cannot_name(
    tmp_path: Path, current: str
) -> None:
    asked: list[str] = []

    def fetch_text(url: str) -> str:
        asked.append(url)
        return "x==1\n"

    with pytest.raises(UpdateError) as caught:
        prepare(
            Release("0.8.0", "v0.8.0", ""),
            tmp_path,
            current=current,
            fetch_text=fetch_text,
        )
    assert caught.value.code == "no-constraints"
    assert not asked


@pytest.mark.parametrize("bad", ["v0.7.0", "v0.8.0"])
@pytest.mark.parametrize("name", ["constraints.txt", "install-requirements.txt"])
@pytest.mark.parametrize("failure", ["raise", "empty", "no-wheel"])
def test_prepare_fails_when_a_file_of_either_version_is_missing_or_has_no_wheel(
    tmp_path: Path, bad: str, name: str, failure: str
) -> None:
    def fetch_text(url: str) -> str:
        if f"/{bad}/" not in url or not url.endswith(name):
            return _release_files(url)
        if failure == "raise":
            raise OSError("offline")
        if failure == "no-wheel" and name == "install-requirements.txt":
            return _requirements(bad).splitlines()[0] + "\n"
        return "\n"

    with pytest.raises(UpdateError) as caught:
        prepare(
            Release("0.8.0", "v0.8.0", ""),
            tmp_path,
            current="0.7.0",
            fetch_text=fetch_text,
        )
    assert caught.value.code == "no-constraints"
    assert caught.value.detail
    assert not (tmp_path / "constraints.txt").exists()


def test_prepare_downloads_what_installs_that_tag_and_what_puts_the_running_one_back(
    tmp_path: Path,
) -> None:
    asked: list[str] = []

    def fetch_text(url: str) -> str:
        asked.append(url)
        return _release_files(url)

    release = Release("0.8.0", "v0.8.0", "https://example.test/page")
    work = tmp_path / "work"
    path = prepare(release, work, current="0.7.0", fetch_text=fetch_text)
    assert path == work / "constraints.txt"
    assert path.read_text(encoding="utf-8") == "pyside6==6.10.0\n"
    previous = work / "previous-constraints.txt"
    assert previous.read_text(encoding="utf-8") == "pyside6==6.9.0\n"
    assert (work / "requirements.txt").read_text(encoding="utf-8") == _requirements(
        "v0.8.0"
    )
    assert (work / "previous-requirements.txt").read_text(
        encoding="utf-8"
    ) == _requirements("v0.7.0")
    assert sorted(asked) == [
        f"{BASE}/v0.7.0/constraints.txt",
        f"{BASE}/v0.7.0/install-requirements.txt",
        f"{BASE}/v0.8.0/constraints.txt",
        f"{BASE}/v0.8.0/install-requirements.txt",
    ]


def test_install_command_installs_the_nanoapp_wheel_with_the_other_two(
    tmp_path: Path,
) -> None:
    requirements = tmp_path / "requirements.txt"
    requirements.write_text(
        "# the wheels of this release\n"
        "nanoapp-sdk @ https://x/nanoapp_sdk-1.0-py3-none-any.whl\n"
        "\n"
        "nanoapp @ https://x/nanoapp-1.0-py3-none-any.whl\n"
        "nanoapp-core @ https://x/nanoapp_core-1.0-py3-none-any.whl\n",
        encoding="utf-8",
    )
    constraints = tmp_path / "constraints.txt"
    assert install_command("uv", requirements, constraints) == [
        "uv",
        "tool",
        "install",
        "--python",
        "3.14",
        "--force",
        "--constraints",
        str(constraints),
        "nanoapp @ https://x/nanoapp-1.0-py3-none-any.whl",
        "--with",
        "nanoapp-core @ https://x/nanoapp_core-1.0-py3-none-any.whl",
        "--with",
        "nanoapp-sdk @ https://x/nanoapp_sdk-1.0-py3-none-any.whl",
    ]


@pytest.mark.parametrize("missing", ["nanoapp", "nanoapp-core", "nanoapp-sdk"])
def test_install_command_needs_all_three_wheels(tmp_path: Path, missing: str) -> None:
    requirements = tmp_path / "requirements.txt"
    rows = [
        row
        for row in _requirements("v1.0").splitlines()
        if not row.startswith(f"{missing} @")
    ]
    requirements.write_text("\n".join(rows) + "\n", encoding="utf-8")
    with pytest.raises(UpdateError) as caught:
        install_command("uv", requirements, tmp_path / "c.txt")
    assert caught.value.code == "no-constraints"
    assert missing in caught.value.detail


def test_install_command_without_the_file_is_no_constraints(tmp_path: Path) -> None:
    with pytest.raises(UpdateError) as caught:
        install_command("uv", tmp_path / "nope.txt", tmp_path / "c.txt")
    assert caught.value.code == "no-constraints"


# -- the script's text (every system, none run) -----------------------------------------------


def _handover(tmp_path: Path, system: str, **over: object) -> str:
    args: dict = {
        "work": tmp_path / "work",
        "pid": 4242,
        "install": ["uv", "tool", "install", "nanoapp @ git+https://x/y@v1"],
        "restore": ["uv", "tool", "install", "nanoapp @ git+https://x/y@v0"],
        "launch": ["nanoapp", "--flag"],
        "logs": tmp_path / "logs",
        "version": "0.8.0",
        "system": system,
    }
    args.update(over)
    script = updates.write_handover(**args)
    return script.read_text(encoding="utf-8-sig")


def test_the_powershell_script_text(tmp_path: Path) -> None:
    text = _handover(
        tmp_path,
        "windows",
        install=["C:\\Program Files\\uv.exe", "it's"],
        restore=["C:\\Program Files\\uv.exe", "back"],
        launch=["C:\\a b\\nanoapp.exe", "--x y"],
    )
    assert "Wait-Process -Id 4242" in text
    assert "'C:\\Program Files\\uv.exe' 'it''s'" in text
    assert (
        "Start-Process -FilePath 'C:\\a b\\nanoapp.exe' -ArgumentList '\"--x y\"'"
        in text
    )
    assert "'C:\\Program Files\\uv.exe' 'back'" in text
    assert "'not-restored'" in text
    assert "'restored'" in text
    assert "update-outcome.txt" in text
    assert text.index("== update to 0.8.0 ==") < text.index("'it''s'")


def test_the_powershell_script_has_a_bom_and_no_launch_arguments_when_none(
    tmp_path: Path,
) -> None:
    updates.write_handover(
        work=tmp_path,
        pid=1,
        install=["uv"],
        restore=["uv", "back"],
        launch=["nanoapp"],
        logs=tmp_path / "logs",
        version="1",
        system="windows",
    )
    raw = (tmp_path / "update.ps1").read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")
    assert b"-ArgumentList" not in raw


# -- the outcome line -------------------------------------------------------------------------


def test_read_outcome_ok_is_told_once(tmp_path: Path) -> None:
    assert read_outcome(tmp_path) is None
    (tmp_path / "update-outcome.txt").write_text("ok 0.8.0\n", encoding="utf-8")
    assert read_outcome(tmp_path) == Outcome(True, "0.8.0", "")
    assert not (tmp_path / "update-outcome.txt").exists()
    assert (tmp_path / "update-outcome.read").exists()
    assert read_outcome(tmp_path) is None


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("ok 0.8.0\n", Outcome(True, "0.8.0", "")),
        ("failed 0.8.0 1\n", Outcome(False, "0.8.0", "", None)),
        ("failed 0.8.0 3 restored\r\n", Outcome(False, "0.8.0", "", True)),
        ("failed 0.8.0 3 not-restored\n", Outcome(False, "0.8.0", "", False)),
        (
            "skipped 0.8.0 busy\r\n",
            Outcome(False, "0.8.0", "the app did not close", None),
        ),
        ("failed 0.8.0 3 maybe\n", None),
        ("what is this\n", None),
    ],
)
def test_read_outcome_understands_only_known_lines(
    tmp_path: Path, text: str, expected: Outcome | None
) -> None:
    (tmp_path / "update-outcome.txt").write_text(text, encoding="utf-8")
    assert read_outcome(tmp_path) == expected


# -- review fixes (M7) ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("current", "tag", "expected"),
    [
        ("1.0", "v1.0.0", False),
        ("1.0.0", "v1.0", False),
        ("1.0", "v1.0.1", True),
        ("1.0.0.0", "v1.0.1", True),
    ],
)
def test_check_compares_versions_zero_padded(
    tmp_path: Path, current: str, tag: str, expected: bool
) -> None:
    state = tmp_path / "update.json"
    found = check(state, current, today=TODAY, fetch=Fetcher([_rel(tag)]))
    assert (found is not None) is expected


def test_a_dismissed_version_stays_dismissed_when_written_with_fewer_zeros(
    tmp_path: Path,
) -> None:
    state = tmp_path / "update.json"
    check(state, "0.9", today=TODAY, fetch=Fetcher([_rel("v1.0.0")]))
    dismiss(state, "1.0")
    assert check(state, "0.9", today=TODAY, fetch=Fetcher([])) is None


# the PowerShell quote characters


@pytest.mark.parametrize("quote", ["'", "\u2018", "\u2019", "\u201a", "\u201b"])
def test_ps_doubles_every_character_powershell_reads_as_a_single_quote(
    quote: str,
) -> None:
    assert updates._ps(f"a{quote}b") == f"'a{quote}{quote}b'"
    assert updates._ps(f"{quote}") == f"'{quote}{quote}'"


@pytest.mark.skipif(sys.platform != "win32", reason="needs PowerShell")
def test_a_windows_script_with_curly_quotes_parses(tmp_path: Path) -> None:
    text = _handover(tmp_path, "windows", logs=tmp_path / "it\u2019s")
    script = tmp_path / "work" / "update.ps1"
    assert script.exists() and text
    done = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-Command",
            f"[ScriptBlock]::Create((Get-Content -Raw '{script}'))",
        ],
        capture_output=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr


# the outcome line, read once and only when understood


def test_a_line_that_does_not_parse_is_kept_for_the_next_read(tmp_path: Path) -> None:
    path = tmp_path / "update-outcome.txt"
    path.write_text("ok", encoding="utf-8")  # half written
    assert read_outcome(tmp_path) is None
    assert path.exists() and not (tmp_path / "update-outcome.read").exists()
    path.write_text("ok 0.8.0\n", encoding="utf-8")
    assert read_outcome(tmp_path) == Outcome(True, "0.8.0", "")
    assert (tmp_path / "update-outcome.read").exists()


def test_the_reason_is_the_last_twenty_lines_the_last_run_wrote(tmp_path: Path) -> None:
    (tmp_path / "update-outcome.txt").write_text("failed 0.9.0 2\n", encoding="utf-8")
    rows = "".join(f"line {n}\n" for n in range(1, 31))
    (tmp_path / "update.log").write_text(
        "== update to 0.8.0 ==\nold trouble\n== update to 0.9.0 ==\n" + rows,
        encoding="utf-8",
    )
    outcome = read_outcome(tmp_path)
    assert outcome is not None
    assert outcome.reason.splitlines() == [f"line {n}" for n in range(11, 31)]


def test_the_powershell_script_skips_the_update_when_the_app_is_still_there(
    tmp_path: Path,
) -> None:
    text = _handover(tmp_path, "windows", wait_seconds=7)
    assert "Wait-Process -Id 4242 -Timeout 7" in text
    check_at = text.index("Get-Process -Id 4242")
    assert check_at < text.index("'tool' 'install'")
    assert "skipped 0.8.0 busy" in text
    assert "exit" in text[check_at : text.index("'tool' 'install'")]


# -- how the hand-over is started on Windows -----------------------------------------------


class _Popen:
    """A stand-in for subprocess.Popen that records its calls and can refuse some flags."""

    def __init__(self, refuse_flag: int = 0) -> None:
        self.refuse_flag = refuse_flag
        self.calls: list[dict] = []

    def __call__(self, command: list[str], **kwargs: object) -> None:
        self.calls.append(kwargs)
        flags = kwargs.get("creationflags", 0)
        assert isinstance(flags, int)
        if self.refuse_flag and flags & self.refuse_flag:
            raise PermissionError("the job does not allow breakaway")


def _windows(monkeypatch: pytest.MonkeyPatch, popen: _Popen) -> dict[str, int]:
    values = {
        "DETACHED_PROCESS": 0x8,
        "CREATE_NEW_PROCESS_GROUP": 0x200,
        "CREATE_NO_WINDOW": 0x08000000,
        "CREATE_BREAKAWAY_FROM_JOB": 0x01000000,
    }
    for name, value in values.items():
        monkeypatch.setattr(updates.subprocess, name, value, raising=False)
    monkeypatch.setattr(updates.sys, "platform", "win32")
    monkeypatch.setattr(updates.subprocess, "Popen", popen)
    return values


def test_windows_starts_the_script_hidden_and_out_of_the_apps_job(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    popen = _Popen()
    flag = _windows(monkeypatch, popen)
    updates.start_handover(tmp_path / "update.ps1")
    assert len(popen.calls) == 1
    flags = popen.calls[0]["creationflags"]
    assert flags & flag["CREATE_BREAKAWAY_FROM_JOB"]
    assert flags & flag["CREATE_NO_WINDOW"] and flags & flag["CREATE_NEW_PROCESS_GROUP"]
    # PowerShell with no console at all ends before running a line
    assert not flags & flag["DETACHED_PROCESS"]


def test_windows_retries_without_breakaway_when_the_job_refuses_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    popen = _Popen(refuse_flag=0x01000000)
    flag = _windows(monkeypatch, popen)
    updates.start_handover(tmp_path / "update.ps1")
    assert len(popen.calls) == 2
    retry = popen.calls[1]["creationflags"]
    assert not retry & flag["CREATE_BREAKAWAY_FROM_JOB"]
    assert retry & flag["CREATE_NO_WINDOW"] and not retry & flag["DETACHED_PROCESS"]


def test_windows_gives_up_when_the_retry_fails_too(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    popen = _Popen(refuse_flag=0x08000000)  # every attempt carries CREATE_NO_WINDOW
    _windows(monkeypatch, popen)
    with pytest.raises(PermissionError):
        updates.start_handover(tmp_path / "update.ps1")
    assert len(popen.calls) == 2
