"""`processes_with`, the check that no worker is left, must see something on every system."""

from __future__ import annotations

import os
import subprocess
import sys
import time

from core_support import live

LISTING = """\
  101 /usr/bin/python3 -m nanoapp_sdk worker NANOAPP_T=1 HOME=/Users/a
  102 /bin/zsh HOME=/Users/a
 2003 /usr/bin/python3 worker.py NANOAPP_T=1
   77 ps -axwwE -o pid=,command= NANOAPP_T=1
garbage line
"""


def test_a_ps_listing_gives_the_pids_whose_line_holds_the_token() -> None:
    assert live.ps_with(LISTING, "NANOAPP_T=1", skip={77}) == [101, 2003]
    assert live.ps_with(LISTING, "NANOAPP_T=1", skip={77, 101}) == [2003]
    assert live.ps_with(LISTING, "NO_SUCH") == []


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
        seen = live.processes_with(token)
        assert seen is not None, "this system cannot be checked"
        assert child.pid in seen and os.getpid() not in seen
    finally:
        child.stdin.close()
        child.wait(30)
    deadline = time.monotonic() + 15
    while live.processes_with(token) and time.monotonic() < deadline:
        time.sleep(0.05)
    assert not live.processes_with(token)
