"""A queue row is the run's own copy's (M10 R15): its labels, units and "edited since"."""

from typing import Any

import pytest
from core_support.copies import fresh  # noqa: F401
from core_support.envs import needs_uv
from test_run_keeps_its_copy import app  # noqa: F401

from tests.bridges.test_bridges_form_keeps import (
    OTHER,
    Page,
    page,  # noqa: F401
    source,
)
from tests.bridges.test_bridges_queue import refusals
from tests.bridges_support import until
from tests.queue_support import QueueSet

pytest_plugins = ("tests.bridges_support", "tests.run_support", "tests.queue_support")

pytestmark = [needs_uv, pytest.mark.usefixtures("fresh")]


def queued(page: Page, queue: Any) -> None:  # noqa: F811
    waiting = queue.waiting
    queue.add()
    until(lambda: queue.waiting == waiting + 1, what="the entry waiting")


def test_a_gone_experiment_keeps_the_entry_and_says_edited(
    page: Page,  # noqa: F811
    real_queue_set: QueueSet,
) -> None:
    queue = real_queue_set.queue
    page.open(OTHER)
    page.startable()
    queued(page, queue)
    page.author.entries = ["exp:demo"]
    page.save(source().split('@experiment(name="Other"')[0])
    seen = refusals(queue)
    queue.edit(queue.entries[0]["id"])
    assert [code for _, code, _ in seen] == ["unknown-experiment"]
    assert queue.waiting == 1
    until(lambda: queue.entries[0]["edited"], what="edited since")
