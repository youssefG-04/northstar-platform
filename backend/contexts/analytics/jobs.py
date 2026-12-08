"""The nightly reconciliation (ADR-0017), which also announces burn thresholds reached since the last rebuild."""

from datetime import date
from typing import Any

from kernel.schedule import daily

from .application.refresh import reconcile


@daily("analytics.reconcile")
def nightly(day: date) -> dict[str, Any]:
    return reconcile(day)
