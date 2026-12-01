"""Database connection policy (ADR-0023). Imported by settings, so it must not import models."""

from typing import Any


def reset_session(connection: Any) -> None:
    """psycopg_pool reset hook: clear every session-level setting when a connection returns to the pool.

    Tenant context is transaction-local by rule (R-2), so this only matters if that rule is ever broken: it is the
    second safeguard against a tenant's context reaching the next request on the same connection. RESET ALL keeps
    psycopg's prepared statements (DISCARD ALL would invalidate them).
    """
    connection.execute("RESET ALL")
    if not connection.autocommit:
        connection.commit()
