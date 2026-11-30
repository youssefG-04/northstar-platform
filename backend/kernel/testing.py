"""Test helpers shared by every module (TEST_STRATEGY §2): query budgets (G-PR-9 / DoD-8)."""

from collections.abc import Iterator
from contextlib import contextmanager

from django.db import connections
from django.test.utils import CaptureQueriesContext


class QueryBudgetExceeded(AssertionError):
    pass


@contextmanager
def query_budget(max_queries: int, using: str = "default") -> Iterator[CaptureQueriesContext]:
    with CaptureQueriesContext(connections[using]) as captured:
        yield captured
    if len(captured) > max_queries:
        statements = "\n".join(q["sql"] for q in captured.captured_queries)
        raise QueryBudgetExceeded(f"{len(captured)} queries > budget {max_queries}:\n{statements}")
