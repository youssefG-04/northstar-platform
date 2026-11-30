"""Owner-role maintenance (spike rule R-4): statistics after bulk loads, so list queries keep using the
tenant-leading index. ANALYZE needs table ownership, so it runs on the "owner" connection after commit."""

from collections.abc import Iterable, Sequence

from django.db import connections, models, transaction
from psycopg import sql

from .migration_ops import ident


def analyze_tables(tables: Iterable[str], using: str = "owner") -> None:
    with connections[using].cursor() as cursor:
        for table in tables:
            cursor.execute(sql.SQL("ANALYZE {}").format(sql.Identifier(ident(table))))


def bulk_load(model: type[models.Model], objects: Sequence[models.Model], *, batch_size: int = 1000) -> int:
    """Insert in batches inside the caller's tenant transaction; analyze the table once the transaction commits."""
    created = model._default_manager.bulk_create(objects, batch_size=batch_size)
    table = model._meta.db_table
    transaction.on_commit(lambda: analyze_tables([table]))
    return len(created)
