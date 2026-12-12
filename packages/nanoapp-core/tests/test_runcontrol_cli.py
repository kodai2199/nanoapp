"""The command line keeps its own runner but shares the guard with the run control."""

from pathlib import Path

from nanoapp_core import awake, cli

from core_support.cli_rig import common, write_bench

HERE = Path(__file__).resolve().parent


class Hold:
    released = 0

    def release(self):
        Hold.released += 1


def run_cli(tmp_path, monkeypatch, cli_token, capsys):
    monkeypatch.setenv("UV_OFFLINE", "1")
    monkeypatch.setenv(cli_token, "1")
    bench = write_bench(tmp_path)
    code = cli.main(["run", "scenarios:scenarios:sweep", *map(str, common(bench))])
    return code, capsys.readouterr()


def test_a_run_from_the_command_line_warns_when_the_pc_cannot_be_held_awake(
    tmp_path, monkeypatch, cli_token, capsys
):
    monkeypatch.setattr(
        awake, "keep_awake", lambda reason, **kw: (None, "no inhibitor")
    )
    code, seen = run_cli(tmp_path, monkeypatch, cli_token, capsys)
    assert code == 0, seen.err
    assert seen.err.count("warning: Could not keep this PC awake: no inhibitor") == 1
    assert "run: done" in seen.err


def test_a_run_from_the_command_line_holds_and_releases_the_pc_once(
    tmp_path, monkeypatch, cli_token, capsys
):
    Hold.released = 0
    monkeypatch.setattr(awake, "keep_awake", lambda reason, **kw: (Hold(), None))
    code, seen = run_cli(tmp_path, monkeypatch, cli_token, capsys)
    assert code == 0, seen.err
    assert Hold.released == 1 and "warning:" not in seen.err


def test_the_pc_is_released_even_when_closing_the_runner_raises(
    tmp_path, monkeypatch, cli_token, capsys
):
    from nanoapp_core.runner import Runner

    Hold.released = 0
    monkeypatch.setattr(awake, "keep_awake", lambda reason, **kw: (Hold(), None))
    real = Runner.close

    def close(runner):
        real(runner)  # really closed: no worker is left
        raise RuntimeError("close broke")

    monkeypatch.setattr(Runner, "close", close)
    try:
        run_cli(tmp_path, monkeypatch, cli_token, capsys)
    except RuntimeError:
        pass
    assert Hold.released == 1
