"""Service: a named daemon thread that is started and joined the same way everywhere."""

import threading

from nanoapp_core.service import Service


def test_it_runs_the_target_with_its_arguments_as_a_named_daemon():
    seen = []
    done = threading.Event()

    def target(a, b):
        thread = threading.current_thread()
        seen.append((a, b, thread.name, thread.daemon))
        done.set()

    service = Service(target, 1, 2, name="svc-test")
    service.start()
    assert done.wait(5)
    assert service.join(5)
    assert seen == [(1, 2, "svc-test", True)]
    assert not service.alive


def test_join_says_false_while_the_thread_still_runs():
    release = threading.Event()
    service = Service(release.wait, name="svc-hold")
    service.start()
    assert service.alive
    assert service.join(0.05) is False
    release.set()
    assert service.join(5) is True


def test_a_service_never_started_counts_as_ended():
    assert Service(lambda: None, name="svc-idle").join(0.01) is True


def test_a_service_does_not_wait_for_itself():
    answer = []
    service = None

    def target():
        answer.append(service.join(5))

    service = Service(target, name="svc-self")
    service.start()
    assert service.join(5)
    assert answer == [True]
