"""`processes_with`, the check that no worker is left, must see something on every system."""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent


def _load():
    if "live_support" not in sys.modules:
        spec = importlib.util.spec_from_file_location(
            "live_support", HERE / "live_support.py"
        )
        module = importlib.util.module_from_spec(spec)
        sys.modules["live_support"] = module
        spec.loader.exec_module(module)
    return sys.modules["live_support"]


support = _load()

LISTING = """\
  101 /usr/bin/python3 -m nanoapp_sdk worker NANOAPP_T=1 HOME=/Users/a
  102 /bin/zsh HOME=/Users/a
 2003 /usr/bin/python3 worker.py NANOAPP_T=1
   77 ps -axwwE -o pid=,command= NANOAPP_T=1
garbage line
"""


def test_a_ps_listing_gives_the_pids_whose_line_holds_the_token() -> None:
    assert support.ps_with(LISTING, "NANOAPP_T=1", skip={77}) == [101, 2003]
    assert support.ps_with(LISTING, "NANOAPP_T=1", skip={77, 101}) == [2003]
    assert support.ps_with(LISTING, "NO_SUCH") == []


def test_a_process_this_one_started_is_seen_while_it_lives_and_not_after(
    monkeypatch,
) -> None:
    token = "NANOAPP_PROCESSES_TEST_TOKEN"
    monkeypatch.setenv(token, "1")
    child = subprocess.Popen(
        [sys.executable, "-c", "import sys; sys.stdin.read()"],
        stdin=subprocess.PIPE,
    )
    try:
        seen = support.processes_with(token)
        assert seen is not None, "this system cannot be checked"
        assert child.pid in seen and os.getpid() not in seen
    finally:
        child.stdin.close()
        child.wait(30)
    deadline = time.monotonic() + 15
    while support.processes_with(token) and time.monotonic() < deadline:
        time.sleep(0.05)
    assert not support.processes_with(token)
