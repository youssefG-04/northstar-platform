"""Celery discovers tasks only in each app's ``tasks`` module. The kernel's tasks live beside the code they
serve, so this module imports them for a worker process, which never imports them otherwise. KernelConfig.ready
imports it too: on macOS a worker's pool processes start fresh (billiard 4.3) and never run Celery's discovery."""

from kernel.events import dispatch_event
from kernel.mail import send_email

__all__ = ["dispatch_event", "send_email"]
