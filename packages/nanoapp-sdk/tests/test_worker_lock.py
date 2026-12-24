"""One worker at a time on an instrument: the lock the driver worker holds (M10, J2)."""

import threading

import pytest
from nanoapp_sdk._lock import lock_file, unlock
from nanoapp_sdk.wire import LOCK_WAIT, RemoteError
from test_worker import WAIT, folder, start  # noqa: F401  (fixtures)


@pytest.fixture
def worker(start):  # noqa: F811
    def make():
        core = start("file_meter:FileMeter")
        core.hello()
        return core

    return make


def connect(core, folder, lock):  # noqa: F811
    address = str(folder / "v.jsonl")
    return core.request(
        "connect", address=address, lock=None if lock is None else str(lock)
    )


def refusal(core, folder, lock):  # noqa: F811
    with pytest.raises(RemoteError) as caught:
        connect(core, folder, lock)
    with pytest.raises(RemoteError) as after:  # the driver's connect never ran
        core.request("identify")
    assert after.value.type == "NotConnected"
    return caught.value.type


def test_a_held_instrument_is_refused_and_a_killed_worker_frees_it(worker, folder):  # noqa: F811
    lock = folder / "lock"
    first, second = worker(), worker()
    connect(first, folder, lock)
    assert refusal(second, folder, lock) == "InstrumentHeld"
    first.proc.kill()
    first.proc.wait(WAIT)
    assert connect(second, folder, lock) == {"identity": "fake,file-meter"}


def test_the_lock_is_kept_through_disconnect_and_taken_once(worker, folder):  # noqa: F811
    lock = folder / "lock"
    core = worker()
    for _ in range(3):
        connect(core, folder, lock)
        core.request("disconnect")
    assert lock_file(lock) is None  # still held: the process has not ended


def test_no_lock_asked_takes_none(worker, folder):  # noqa: F811
    for core in (worker(), worker()):
        assert connect(core, folder, None)


def test_a_holder_that_lets_go_in_time_is_waited_for(worker, folder):  # noqa: F811
    lock = folder / "lock"
    held = lock_file(lock)
    core = worker()
    timer = threading.Timer(LOCK_WAIT / 3, unlock, (held,))
    timer.start()
    try:
        assert connect(core, folder, lock)
    finally:
        timer.join()


def test_a_lock_that_cannot_be_taken_fails_the_connect(worker, folder):  # noqa: F811
    assert refusal(worker(), folder, folder / "none" / "lock") == "LockFailed"


def test_a_worker_waiting_for_the_lock_leaves_when_its_input_ends(worker, folder):  # noqa: F811
    lock = folder / "lock"
    held = lock_file(lock)
    core = worker()
    waiting = threading.Thread(
        target=lambda: pytest.raises(Exception, connect, core, folder, lock)
    )
    waiting.start()
    core.proc.stdin.close()
    assert core.exit_code() == 0
    waiting.join(WAIT)
    unlock(held)
    assert not (folder / "v.jsonl").exists()  # nothing was ever written by a connect
