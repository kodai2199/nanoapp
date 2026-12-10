"""Doctor's checks (M7): every state of every check, and the report's shape."""

import threading
import time
from pathlib import Path

from nanoapp_core import doctor
from nanoapp_core.doctor import Check, PluginInfo, report, run_checks


def plugin(name="alpha", label="Alpha", **kw) -> PluginInfo:
    base = dict(
        name=name,
        label=label,
        systems=("windows", "linux", "macos"),
        requires=(),
        env_state="ready",
        env_detail="",
        source_kind="shipped",
    )
    base.update(kw)
    return PluginInfo(**base)


def checks(tmp_path, plugins=(), **kw):
    args = dict(
        uv="uv",
        folders={"data": tmp_path},
        plugins=plugins,
        system="linux",
        which=lambda name: f"/bin/{name}",
        run=lambda cmd: "uv 0.9.5 (abc 2025-10-01)\n",
        reach=lambda url: True,
    )
    args.update(kw)
    return run_checks(**args)


def by_id(result: list[Check]) -> dict[str, Check]:
    return {c.id: c for c in result}


def test_uv_found_with_version(tmp_path):
    seen = []

    def run(cmd):
        seen.append(cmd)
        return "uv 0.9.5 (abc 2025-10-01)\n"

    found = by_id(checks(tmp_path, run=run, uv="/opt/uv"))["uv"]
    assert seen == [["/opt/uv", "--version"]]
    assert (found.state, found.code) == ("ok", "uv-found")
    assert found.details[0] == "0.9.5"


def test_uv_missing_when_the_command_fails(tmp_path):
    def run(cmd):
        raise FileNotFoundError("no uv")

    found = by_id(checks(tmp_path, run=run))["uv"]
    assert (found.state, found.code) == ("missing", "uv-missing")


def test_default_run_raises_on_a_missing_command():
    try:
        doctor._run(["nanoapp-no-such-command-xyz"])
    except OSError:
        return
    raise AssertionError("expected OSError")


def test_folder_ok_leaves_nothing_behind(tmp_path):
    found = by_id(checks(tmp_path))["folder:data"]
    assert (found.state, found.code, found.details) == (
        "ok",
        "folder-writable",
        (str(tmp_path),),
    )
    assert list(tmp_path.iterdir()) == []


def test_folder_not_yet_made_is_judged_by_its_parent_and_not_created(tmp_path):
    later = tmp_path / "a" / "b"
    found = by_id(checks(tmp_path, folders={"settings": later}))["folder:settings"]
    assert found.state == "ok"
    assert not later.exists()


def test_folder_not_writable(tmp_path, monkeypatch):
    def refuse(*args, **kwargs):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(doctor.tempfile, "TemporaryFile", refuse)
    found = by_id(checks(tmp_path, folders={"logs": tmp_path}))["folder:logs"]
    assert (found.state, found.code) == ("warning", "not-writable")
    assert found.details == (str(tmp_path), "Permission denied")


def test_folder_order_follows_the_mapping(tmp_path):
    folders = {"data": tmp_path, "settings": tmp_path, "logs": tmp_path}
    ids = [c.id for c in checks(tmp_path, folders=folders)]
    assert ids[1:4] == ["folder:data", "folder:settings", "folder:logs"]


def test_env_states(tmp_path):
    cases = {
        "ready": ("ok", "env-ready"),
        "to-prepare": ("warning", "env-to-prepare"),
        "failed": ("missing", "env-failed"),
    }
    for env, expected in cases.items():
        found = by_id(checks(tmp_path, [plugin(env_state=env, env_detail="why")]))[
            "env:alpha"
        ]
        assert (found.state, found.code) == expected
        assert found.details == ("why",)


def test_env_without_detail_has_none(tmp_path):
    assert by_id(checks(tmp_path, [plugin()]))["env:alpha"].details == ()


def test_system_declared_and_not_declared(tmp_path):
    got = by_id(checks(tmp_path, [plugin()]))["system:alpha"]
    assert (got.state, got.code) == ("ok", "system-declared")
    only = plugin(systems=("windows",))
    got = by_id(checks(tmp_path, [only], system="macos"))["system:alpha"]
    assert (got.state, got.code) == ("warning", "system-not-declared")
    assert got.details == ("macos", "windows")


def test_requires_cannot_be_checked(tmp_path):
    p = plugin(requires=(("NI-VISA", "reads the meter", "https://ni.com/visa"),))
    got = by_id(checks(tmp_path, [p]))["requires:alpha:NI-VISA"]
    assert (got.state, got.code) == ("unknown", "requires-look")
    assert got.details == ("NI-VISA", "reads the meter", "https://ni.com/visa")


def test_git_only_when_a_plugin_comes_from_git(tmp_path):
    asked = []

    def which(name):
        asked.append(name)
        return "/usr/bin/git"

    result = by_id(
        checks(
            tmp_path, [plugin(), plugin("b", "B", source_kind="folder")], which=which
        )
    )
    assert "git" not in result and asked == []
    result = by_id(checks(tmp_path, [plugin(source_kind="git")], which=which))
    assert asked == ["git"]
    assert (result["git"].state, result["git"].code) == ("ok", "git-found")
    assert result["git"].details == ("/usr/bin/git",)


def test_git_missing(tmp_path):
    result = by_id(
        checks(tmp_path, [plugin(source_kind="git")], which=lambda name: None)
    )
    assert (result["git"].state, result["git"].code) == ("missing", "git-missing")


def test_github_reachable_and_never_missing(tmp_path):
    asked = []

    def reach(url):
        asked.append(url)
        return True

    got = by_id(checks(tmp_path, reach=reach))["github"]
    assert asked == ["https://github.com"]
    assert (got.state, got.code) == ("ok", "github-reachable")
    got = by_id(checks(tmp_path, reach=lambda url: False))["github"]
    assert (got.state, got.code) == ("warning", "github-unreachable")


def test_default_reach_is_false_when_unreachable(monkeypatch):
    def refuse(request, timeout):
        assert timeout == 3.0 and request.get_method() == "HEAD"
        raise OSError("offline")

    monkeypatch.setattr(doctor.urllib.request, "urlopen", refuse)
    assert doctor._reach("https://github.com") is False


def test_default_reach_is_true_when_answered(monkeypatch):
    class Reply:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    monkeypatch.setattr(
        doctor.urllib.request, "urlopen", lambda request, timeout: Reply()
    )
    assert doctor._reach("https://github.com") is True


def test_default_reach_gives_up_when_the_whole_call_takes_too_long(monkeypatch):
    release = threading.Event()

    def hang(request, timeout):  # a name lookup that the socket timeout does not cover
        release.wait(10)
        return None

    monkeypatch.setattr(doctor.urllib.request, "urlopen", hang)
    started = time.monotonic()
    try:
        assert doctor._reach("https://github.com", timeout=0.3) is False
        assert time.monotonic() - started < 3
    finally:
        release.set()


def test_order_uv_folders_plugins_by_label_git_github(tmp_path):
    plugins = [
        plugin("z", "Zed", source_kind="git", requires=(("X", "w", "u"),)),
        plugin("a", "alpha"),
    ]
    ids = [c.id for c in checks(tmp_path, plugins)]
    assert ids == [
        "uv",
        "folder:data",
        "env:a",
        "system:a",
        "env:z",
        "system:z",
        "requires:z:X",
        "git",
        "github",
    ]


def test_report_shape(tmp_path):
    plugins = [plugin(source_kind="git", requires=(("NI-VISA", "reads", "https://x"),))]
    result = checks(tmp_path, plugins)
    text = report(result, app_version="0.7.0", system="linux", plugins=plugins)
    lines = text.splitlines()
    assert lines[0] == "NanoApp 0.7.0"
    assert lines[1] == "System: linux"
    assert "- Alpha (alpha), git, ready" in lines
    assert f"[ok] folder:data: folder-writable ({tmp_path})" in lines
    assert "[unknown] requires:alpha:NI-VISA: unknown" not in text
    assert (
        "[unknown] requires:alpha:NI-VISA: requires-look (NI-VISA; reads; https://x)"
        in lines
    )
    assert "[ok] github: github-reachable (https://github.com)" in lines
    assert text.endswith("\n")
    for check in result:
        assert check.id in text


def test_report_without_plugins(tmp_path):
    text = report(checks(tmp_path), app_version="1", system="windows", plugins=[])
    assert "- none" in text.splitlines()


def test_report_never_lists_the_data_inside_a_folder(tmp_path):
    (tmp_path / "secret-run-name").mkdir()
    text = report(checks(tmp_path), app_version="1", system="linux", plugins=[])
    assert "secret-run-name" not in text
    assert isinstance(tmp_path, Path)


def test_a_failed_build_names_its_cause_in_the_code(tmp_path):
    for cause, code in {
        "build-failed": "env-failed",
        "": "env-failed",
        "build-timeout": "env-build-timeout",
        "lock-outdated": "env-lock-outdated",
        "lock-missing": "env-lock-missing",
        "uv-missing": "env-uv-missing",
    }.items():
        info = plugin(env_state="failed", env_cause=cause, env_detail="uv said")
        found = by_id(checks(tmp_path, [info]))["env:alpha"]
        assert (found.state, found.code, found.details) == (
            "missing",
            code,
            ("uv said",),
        )
