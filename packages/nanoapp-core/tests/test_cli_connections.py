"""The command line runs on the project's confirmed connections and `--pick` alone, never on
labels or last use; through the real command line, on the simulated lock-in."""

from dataclasses import replace

import pytest

from nanoapp_core.instrument_files import load_instruments, save_instruments
from nanoapp_core.datafolder import DataFolder
from nanoapp_core.wiring import remember

from core_support.cli_rig import SWEEP, cli_run, lock_in_instruments, save_args
from core_support.live import FOLDERS


@pytest.fixture
def rig(env, tmp_path):
    """`rig(table, *args)`: a run with `table` as the experiment's table (None: no table).
    The labels say what each channel is wired to, so a label match would answer both."""
    cfg = lock_in_instruments(tmp_path)
    file = cfg / "instruments.toml"
    found = dict(load_instruments(file))
    labels = {"ref": "lockin", "in1": "meter"}
    found["lockin1"] = replace(found["lockin1"], wired_to=labels)
    save_instruments(file, found)
    path = tmp_path / "data" / "Giulio" / "FETs" / "connections.toml"

    def run(table, *args, record=found["lockin1"].address):
        text = "format = 1\n"
        if table is not None:
            text += f'[experiments."{SWEEP}"]\n{table}'
            item = found["lockin1"]
            text += f'[confirmed_on."{SWEEP}"]\n' if record else ""
            text += f'lockin1 = ["{item.driver}", "{record}"]\n' if record else ""
        path.write_text(text, "utf-8")
        plugins = [arg for p in FOLDERS for arg in ("--plugins", p)]
        return cli_run(
            env,
            "run",
            SWEEP,
            *save_args(tmp_path),
            "--settings",
            cfg,
            *plugins,
            *args,
        )

    return run


def channel_lines(err):
    return [
        line
        for line in err.splitlines()
        if line.startswith(("lockin:", "sources:", "meter:"))
    ]


GOOD = 'lockin = "lockin1:ref"\n'


@pytest.mark.parametrize(
    ("table", "role", "said"),
    [
        ('lockin = "lockin1:gone"\n', "lockin", "lockin1:gone"),
        ('lockin = "nowhere:ref"\n', "lockin", "nowhere:ref"),
        ('lockin = "lockin1:aux1"\n', "lockin", "lockin1:aux1"),  # does not fit
        (GOOD + 'meter = "lockin1:in9"\n', "meter", "lockin1:in9"),
        (GOOD + 'sources = ["lockin1:aux1", "lockin1:aux9"]\n', "sources", "aux9"),
        ("", "lockin", ""),
        ('meter = "lockin1:in1"\n', "lockin", ""),
        ('lockin = ""\n', "lockin", ""),
        ("lockin = []\n", "lockin", ""),
        (GOOD + 'meter = ["lockin1:in1", "lockin1:in2"]\n', "meter", "one channel"),
    ],
)
def test_a_table_that_does_not_answer_a_role_is_refused(rig, table, role, said):
    code, out, err = rig(table)
    assert code != 0, out
    (line,) = err.splitlines()
    assert f"'{role}'" in line and said in line, err
    assert f"--pick {role}=" in line and "NanoApp" in line, err


@pytest.mark.parametrize(
    "table",
    [
        GOOD,
        GOOD + 'meter = ""\n',
        GOOD + "meter = []\n",
        GOOD + "sources = []\n",
        GOOD + 'sources = ""\n',
        'lockin = ["lockin1:ref"]\n',
    ],
)
def test_a_role_the_table_leaves_out_stays_empty_and_is_said(rig, table):
    code, out, err = rig(table)
    assert code == 0, err
    assert channel_lines(err) == [
        "lockin: lockin1:ref",
        "sources: none",
        "meter: none",
    ]


def test_one_text_on_a_list_role_is_that_one_channel(rig):
    code, out, err = rig(GOOD + 'sources = "lockin1:aux2"\n')
    assert code == 0, err
    assert "sources: lockin1:aux2" in channel_lines(err)


def test_pick_fills_what_the_table_cannot(rig):
    code, out, err = rig(
        'lockin = "lockin1:gone"\nmeter = "lockin1:in9"\n',
        "--pick",
        "lockin=lockin1:ref",
        "--pick",
        "meter=",
    )
    assert code == 0, err
    assert channel_lines(err)[0] == "lockin: lockin1:ref"


def test_with_nothing_confirmed_a_run_is_refused_whatever_the_labels_say(rig, tmp_path):
    code, out, err = rig(None)
    assert code != 0, out
    (line,) = err.splitlines()
    assert "'lockin'" in line and "--pick lockin=" in line and "NanoApp" in line, err
    assert not list(tmp_path.rglob("run.json")), "a refused run left a record"


def test_with_nothing_confirmed_the_last_use_does_not_choose(rig, tmp_path):
    datafolder = DataFolder(tmp_path / "data")
    user = datafolder.user("Giulio")
    datafolder.save_settings(
        user, remember(user.settings, SWEEP, {"lockin": "lockin1:ref"})
    )
    code, out, err = rig(None)
    assert code != 0 and "'lockin'" in err, err


def test_with_nothing_confirmed_pick_alone_chooses(rig):
    """The meter's label would answer it: it is left empty, and said."""
    code, out, err = rig(None, "--pick", "lockin=lockin1:ref")
    assert code == 0, err
    assert channel_lines(err) == [
        "lockin: lockin1:ref",
        "sources: none",
        "meter: none",
    ]


@pytest.mark.parametrize(
    "record, said",
    [("SIM::other", "another instrument now"), ("", "nothing says which instrument")],
)
def test_a_table_confirmed_on_another_instrument_is_refused(rig, record, said):
    code, out, err = rig(GOOD, record=record)
    assert code != 0, out
    assert "'lockin'" in err and said in err and "lockin1" in err, err
