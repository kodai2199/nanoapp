"""The command line keeps its own session but shares the guard with the run control."""

import importlib.util
from pathlib import Path

from nanoapp_core import awake, cli

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location(
    "test_cli_for_runcontrol", HERE / "test_cli.py"
)
cli_tests = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cli_tests)
token = cli_tests.token  # the fixture: no process may be left


class Hold:
    released = 0

    def release(self):
        Hold.released += 1


def run_cli(tmp_path, monkeypatch, token, capsys):
    monkeypatch.setenv("UV_OFFLINE", "1")
    monkeypatch.setenv(token, "1")
    bench = cli_tests.write_bench(tmp_path)
    code = cli.main(
        ["run", "scenarios:scenarios:sweep", *map(str, cli_tests.common(bench))]
    )
    return code, capsys.readouterr()


def test_a_run_from_the_command_line_warns_when_the_pc_cannot_be_held_awake(
    tmp_path, monkeypatch, token, capsys
):
    monkeypatch.setattr(
        awake, "keep_awake", lambda reason, **kw: (None, "no inhibitor")
    )
    code, seen = run_cli(tmp_path, monkeypatch, token, capsys)
    assert code == 0, seen.err
    assert seen.err.count("warning: Could not keep this PC awake: no inhibitor") == 1
    assert "run: done" in seen.err


def test_a_run_from_the_command_line_holds_and_releases_the_pc_once(
    tmp_path, monkeypatch, token, capsys
):
    Hold.released = 0
    monkeypatch.setattr(awake, "keep_awake", lambda reason, **kw: (Hold(), None))
    code, seen = run_cli(tmp_path, monkeypatch, token, capsys)
    assert code == 0, seen.err
    assert Hold.released == 1 and "warning:" not in seen.err


def test_the_pc_is_released_even_when_closing_the_session_raises(
    tmp_path, monkeypatch, token, capsys
):
    from nanoapp_core.session import Session

    Hold.released = 0
    monkeypatch.setattr(awake, "keep_awake", lambda reason, **kw: (Hold(), None))
    real = Session.close

    def close(session):
        real(session)  # really closed: no worker is left
        raise RuntimeError("close broke")

    monkeypatch.setattr(Session, "close", close)
    try:
        run_cli(tmp_path, monkeypatch, token, capsys)
    except RuntimeError:
        pass
    assert Hold.released == 1
