"""Celery application (ADR-0007): SQS in cells, ElasticMQ locally. Configuration comes from Django settings
(CELERY_* names). Only JSON crosses the broker (no pickle)."""

import os

from celery import Celery

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "northstar.settings.dev")

app = Celery("northstar")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()
