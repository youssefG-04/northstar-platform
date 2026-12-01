"""The real broker path (ADR-0007): a task crosses SQS (ElasticMQ locally) to an embedded worker, JSON only."""

import time
from typing import Any

import pytest
from celery.contrib.testing.worker import start_worker

from northstar.celery import app

received: list[Any] = []


@app.task(name="tests.worker_probe")
def worker_probe(value: Any) -> None:
    received.append(value)


@pytest.mark.django_db
def test_tasks_cross_the_broker_as_json(settings: Any) -> None:
    import uuid

    marker = {"organization_id": "0", "probe": str(uuid.uuid4())}
    app.conf.task_always_eager = False
    try:
        with start_worker(app, perform_ping_check=False, pool="solo", loglevel="WARNING"):
            worker_probe.delay(marker)
            deadline = time.monotonic() + 45
            while marker not in received and time.monotonic() < deadline:
                time.sleep(0.2)
    finally:
        app.conf.task_always_eager = True
    assert marker in received
    assert app.conf.accept_content == ["json"]
