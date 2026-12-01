"""ADR-0023: tenant isolation through a transaction-mode pooler and the pool reset hook.

The PgBouncer tests run when NS_PGBOUNCER_PORT points at a PgBouncer in transaction mode in front of the test
database (docker compose and CI provide one); otherwise they are skipped with a reason.
"""

import os
import threading
import uuid
from collections.abc import Callable

import psycopg
import pytest
from django.db import connections
from psycopg_pool import ConnectionPool

from kernel.db import reset_session
from tests.support import committed_orgs, insert_committed_org, raw_connect

pytestmark = pytest.mark.django_db
PGBOUNCER_PORT = os.environ.get("NS_PGBOUNCER_PORT")
needs_pgbouncer = pytest.mark.skipif(not PGBOUNCER_PORT, reason="set NS_PGBOUNCER_PORT to a transaction-mode PgBouncer")


def _app_dsn(port: str | None = None) -> str:
    db = connections["default"].settings_dict
    return (
        f"host={db['HOST']} port={port or db['PORT']} dbname={db['NAME']} user={db['USER']} password={db['PASSWORD']}"
    )


def _seed(cur: psycopg.Cursor[tuple[object, ...]], orgs: list[uuid.UUID]) -> None:
    for i in range(2):
        org = insert_committed_org(cur, f"pooler tenant {i}")
        orgs.append(org)
        cur.execute(
            "INSERT INTO isolation_app_widget (id, organization_id, name) "
            "SELECT gen_random_uuid(), %s, 'w' || g FROM generate_series(1, 5) g",
            (org,),
        )


def _concurrently(work: Callable[[int], None], threads: int) -> None:
    pool = [threading.Thread(target=work, args=(i,)) for i in range(threads)]
    for t in pool:
        t.start()
    for t in pool:
        t.join()


@needs_pgbouncer
def test_R_1_transaction_pooler_never_carries_tenant_context_between_clients() -> None:
    leaks: list[str] = []
    with committed_orgs() as orgs:
        with raw_connect("owner") as owner, owner.cursor() as cur:
            _seed(cur, orgs)

        def client(i: int) -> None:
            with psycopg.connect(_app_dsn(PGBOUNCER_PORT), autocommit=True) as conn:
                for n in range(100):
                    org = str(orgs[(i + n) % 2])
                    with conn.transaction():
                        conn.execute("SELECT set_config('app.org_id', %s, true)", (org,))
                        seen = {
                            str(r[0]) for r in conn.execute("SELECT DISTINCT organization_id FROM isolation_app_widget")
                        }
                        if seen != {org}:
                            leaks.append(f"in transaction: {seen}")
                    after = conn.execute("SELECT count(*) FROM isolation_app_widget").fetchone()
                    if after and after[0] != 0:
                        leaks.append("after commit, on a reused server connection")

        _concurrently(client, threads=20)
    assert leaks == []


@needs_pgbouncer
def test_session_level_context_leaks_through_the_pooler_which_is_why_R_2_bans_it() -> None:
    """Control: proves the detector above can see a leak (and why the lint rule exists)."""
    leaks = 0
    lock = threading.Lock()
    with committed_orgs() as orgs:
        with raw_connect("owner") as owner, owner.cursor() as cur:
            _seed(cur, orgs)

        def client(i: int) -> None:
            nonlocal leaks
            with psycopg.connect(_app_dsn(PGBOUNCER_PORT), autocommit=True) as conn:
                for _ in range(40):
                    if i % 2 == 0:
                        conn.execute("SELECT set_config('app.org_id', %s, false)", (str(orgs[0]),))
                    else:
                        row = conn.execute("SELECT count(*) FROM isolation_app_widget").fetchone()
                        if row and row[0]:
                            with lock:
                                leaks += 1
                # clean up our own session state before the connection is released
                conn.execute("RESET ALL")

        _concurrently(client, threads=10)
    assert leaks > 0


@needs_pgbouncer
def test_prepared_statements_work_under_concurrency_through_the_pooler() -> None:
    failures: list[str] = []
    with committed_orgs() as orgs:
        with raw_connect("owner") as owner, owner.cursor() as cur:
            _seed(cur, orgs)

        def client(i: int) -> None:
            try:
                with psycopg.connect(_app_dsn(PGBOUNCER_PORT), autocommit=True, prepare_threshold=1) as conn:
                    for n in range(30):
                        with conn.transaction():
                            conn.execute("SELECT set_config('app.org_id', %s, true)", (str(orgs[n % 2]),))
                            conn.execute(
                                "SELECT count(*) FROM isolation_app_widget WHERE name <> %s", ("x",)
                            ).fetchone()
            except psycopg.Error as exc:
                failures.append(type(exc).__name__)

        _concurrently(client, threads=12)
    assert failures == [], "set max_prepared_statements > 0 on PgBouncer (ADR-0023)"


def test_pool_reset_hook_clears_session_state_before_reuse() -> None:
    with ConnectionPool(_app_dsn(), min_size=1, max_size=1, reset=reset_session, kwargs={"autocommit": True}) as pool:
        with pool.connection() as conn:
            conn.execute("SELECT set_config('app.org_id', %s, false)", (str(uuid.uuid4()),))
        with pool.connection() as conn:
            row = conn.execute("SELECT coalesce(current_setting('app.org_id', true), '')").fetchone()
    assert row == ("",)
