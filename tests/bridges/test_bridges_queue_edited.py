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

OLD = 'start: float = Param(1.0, unit="V", label="Old start")'
NEW = 'begin: float = Param(1.0, unit="mV", label="New begin")'


def queued(page: Page, queue: Any) -> None:  # noqa: F811
    waiting = queue.waiting
    queue.add()
    until(lambda: queue.waiting == waiting + 1, what="the entry waiting")


def test_row_says_edited_since(page: Page, real_queue_set: QueueSet) -> None:  # noqa: F811
    queue = real_queue_set.queue
    page.save(source(OLD))
    page.startable()
    queued(page, queue)
    ((entry),) = queue.entries
    assert entry["edited"] is False
    ids = [entry["id"]]
    page.save(source(NEW))
    until(lambda: queue.entries[0]["edited"], what="edited since")
    assert queue.sharedTargets(ids) == [
        {"target": "start", "label": "Old start", "unit": "V"}
    ]


def test_edit_from_the_queue_follows_the_rule(
    page: Page,  # noqa: F811
    real_queue_set: QueueSet,
) -> None:
    queue = real_queue_set.queue
    page.run.setValue("start", "5")
    page.startable()
    queued(page, queue)
    page.save(source('start: float = Param(2.0, unit="mV")'))
    queue.edit(queue.entries[0]["id"])
    assert page.run.values == {"start": "2"}


def test_edit_of_a_gone_experiment_keeps_the_entry(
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


def test_edited_holds_for_a_gone_experiment(
    page: Page,  # noqa: F811
    real_queue_set: QueueSet,
) -> None:
    queue = real_queue_set.queue
    page.open(OTHER)
    page.startable()
    queued(page, queue)
    page.author.entries = ["exp:demo"]
    page.save(source().split('@experiment(name="Other"')[0])
    until(lambda: queue.entries[0]["edited"], what="edited since")
