"""A worker registers tasks the way this test does: a fresh process, Django set up, then Celery's default
module import. Eager tests run tasks in-process and cannot catch a task the worker never imports."""

import json
import os
import subprocess
import sys
from pathlib import Path

EXPECTED = {"files.scan", "kernel.dispatch_event", "lifecycle.export", "notify.send_email"}

SCRIPT = """
import json, django
django.setup()
from northstar.celery import app
app.loader.import_default_modules()
print(json.dumps(sorted(name for name in app.tasks if not name.startswith("celery."))))
"""


def test_worker_registers_every_task() -> None:
    backend = Path(__file__).resolve().parent.parent
    result = subprocess.run(  # noqa: S603 - fixed interpreter and script
        [sys.executable, "-c", SCRIPT],
        cwd=backend,
        env={**os.environ, "DJANGO_SETTINGS_MODULE": "northstar.settings.test"},
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    )
    registered = set(json.loads(result.stdout.strip().splitlines()[-1]))
    assert registered >= EXPECTED, f"missing: {sorted(EXPECTED - registered)}"
