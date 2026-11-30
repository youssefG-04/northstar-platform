"""Spike rules R-1..R-5 as production regressions (business_rules.yaml; QUALITY_GATES G-PR-5, G-PR-6)."""

import json
import pathlib
import uuid
from typing import Any

import psycopg
import pytest
from django.db import IntegrityError, connections, transaction
from django.test import Client
from django.test.utils import CaptureQueriesContext

from kernel.maintenance import analyze_tables, bulk_load
from kernel.tenancy import current_organization_id, tenant_context
from tests.isolation_app.models import Gadget, Widget
from tests.support import build_world, committed_orgs, insert_committed_org, raw_connect, sign_in_as

pytestmark = pytest.mark.django_db
REPO = pathlib.Path(__file__).resolve().parents[2]


def _seed_committed(owner: psycopg.Cursor[Any], org: uuid.UUID, widgets: int) -> None:
    owner.execute(
        "INSERT INTO isolation_app_widget (id, organization_id, name) "
        "SELECT gen_random_uuid(), %s, 'w' || g FROM generate_series(1, %s) g",
        (org, widgets),
    )


# R-1 ---------------------------------------------------------------------------------------------------------------


def test_R_1_reset_pooled_connection_returns_zero_rows_without_error() -> None:
    with committed_orgs() as orgs:
        with raw_connect("owner") as owner, owner.cursor() as cur:
            org = insert_committed_org(cur, "R1 tenant")
            orgs.append(org)
            _seed_committed(cur, org, 5)
        with raw_connect("app") as conn:
            with conn.transaction(), conn.cursor() as cur:
                cur.execute("SELECT set_config('app.org_id', %s, true)", (str(org),))
                cur.execute("SELECT count(*) FROM isolation_app_widget")
                assert cur.fetchone() == (5,)
            # Same pooled connection, context reset by COMMIT: the setting now exists but is '' (not NULL).
            with conn.cursor() as cur:
                cur.execute("SELECT current_setting('app.org_id', true)")
                assert cur.fetchone() == ("",)
                cur.execute("SELECT count(*) FROM isolation_app_widget")
                assert cur.fetchone() == (0,)
                cur.execute("SELECT count(*) FROM tenancy_organization")
                assert cur.fetchone() == (0,)


def test_R_1_writes_without_context_are_rejected() -> None:
    with raw_connect("app") as conn, conn.cursor() as cur, pytest.raises(psycopg.errors.InsufficientPrivilege):
        cur.execute("INSERT INTO tenancy_organization (id, name, created_at) VALUES (%s, 'x', now())", (uuid.uuid4(),))


# R-2 ---------------------------------------------------------------------------------------------------------------


def test_R_2_context_does_not_survive_the_transaction() -> None:
    with committed_orgs() as orgs:
        with raw_connect("owner") as owner, owner.cursor() as cur:
            org = insert_committed_org(cur, "R2 tenant")
            orgs.append(org)
            _seed_committed(cur, org, 3)
        with raw_connect("app") as conn:
            with conn.transaction(), conn.cursor() as cur:
                cur.execute("SELECT set_config('app.org_id', %s, true)", (str(org),))
                cur.execute("SELECT count(*) FROM isolation_app_widget")
                assert cur.fetchone() == (3,)
            with conn.transaction(), conn.cursor() as cur:
                cur.execute("SELECT count(*) FROM isolation_app_widget")
                assert cur.fetchone() == (0,)


def test_R_2_nested_contexts_restore_and_errors_roll_back() -> None:
    a, b = build_world("A"), build_world("B")
    with tenant_context(a.organization_id):
        assert current_organization_id() == a.organization_id
        with tenant_context(b.organization_id):
            assert set(Widget.objects.values_list("id", flat=True)) == {b.widget_id, b.spare_widget_id}
        assert current_organization_id() == a.organization_id
        with pytest.raises(RuntimeError), tenant_context(b.organization_id):
            raise RuntimeError("boom")
        assert current_organization_id() == a.organization_id
        assert set(Widget.objects.values_list("id", flat=True)) == {a.widget_id, a.spare_widget_id}
    assert current_organization_id() is None


def test_R_2_session_level_set_is_blocked_by_lint() -> None:
    rules = (REPO / "tools/semgrep/northstar-python.yaml").read_text()
    assert "id: ns-tenant-context-session-level" in rules
    fixture = (REPO / "tools/semgrep/northstar-python.py").read_text()
    assert "ruleid: ns-tenant-context-session-level" in fixture


# R-3 ---------------------------------------------------------------------------------------------------------------


def test_R_3_reference_to_other_tenants_parent_fails_on_composite_fk() -> None:
    a, b = build_world("A"), build_world("B")
    # The widget id exists (in tenant B), so a single-column FK would have accepted this row.
    with (
        tenant_context(a.organization_id),
        pytest.raises(IntegrityError, match="isolation_app_gadget_widget_id_tfk"),
        transaction.atomic(),
    ):
        Gadget.objects.create(widget_id=b.widget_id, label="cross-tenant")


def test_R_3_no_single_column_fk_between_tenant_tables() -> None:
    with connections["default"].cursor() as cur:
        cur.execute(
            """
            SELECT c.conname, c.conrelid::regclass::text, array_length(c.conkey, 1)
            FROM pg_constraint c
            WHERE c.contype = 'f'
              AND EXISTS (SELECT 1 FROM pg_attribute a WHERE a.attrelid = c.confrelid
                          AND a.attname = 'organization_id' AND NOT a.attisdropped)
              AND EXISTS (SELECT 1 FROM pg_attribute a WHERE a.attrelid = c.conrelid
                          AND a.attname = 'organization_id' AND NOT a.attisdropped)
            """
        )
        fks = cur.fetchall()
    assert fks, "expected composite tenant FKs to exist"
    assert [fk for fk in fks if fk[2] != 2] == []


# R-4 ---------------------------------------------------------------------------------------------------------------


@pytest.mark.django_db(databases=["default", "owner"])
def test_R_4_bulk_load_analyzes_affected_table(django_capture_on_commit_callbacks: Any) -> None:
    a = build_world("A")
    with connections["owner"].cursor() as cur:
        cur.execute("SELECT now()")
        row = cur.fetchone()
        assert row is not None
        before = row[0]
    with django_capture_on_commit_callbacks(execute=True), tenant_context(a.organization_id):
        assert bulk_load(Widget, [Widget(name=f"bulk {i}") for i in range(300)]) == 300
    with connections["owner"].cursor() as cur:
        cur.execute("SELECT last_analyze FROM pg_stat_user_tables WHERE relname = 'isolation_app_widget'")
        row = cur.fetchone()
    assert row is not None
    assert row[0] is not None
    assert row[0] >= before


@pytest.mark.django_db(databases=["default", "owner"])
def test_R_4_list_query_uses_tenant_leading_index() -> None:
    with committed_orgs() as orgs:
        with raw_connect("owner") as owner, owner.cursor() as cur:
            for i in range(4):
                org = insert_committed_org(cur, f"R4 tenant {i}")
                orgs.append(org)
                _seed_committed(cur, org, 5000)
        analyze_tables(["isolation_app_widget", "tenancy_organization"])
        with raw_connect("app") as conn, conn.transaction(), conn.cursor() as cur:
            cur.execute("SELECT set_config('app.org_id', %s, true)", (str(orgs[0]),))
            cur.execute("EXPLAIN (FORMAT JSON) SELECT id, name FROM isolation_app_widget ORDER BY id DESC LIMIT 50")
            row = cur.fetchone()
    assert row is not None
    plan = json.dumps(row[0])
    assert "isolation_app_widget_org_id_key" in plan, plan
    assert '"Node Type": "Seq Scan"' not in plan, plan


# R-5 ---------------------------------------------------------------------------------------------------------------


def _get(client: Client, path: str) -> dict[str, Any]:
    response = client.get(path)
    assert response.status_code == 200, response.content
    body: dict[str, Any] = response.json()
    return body


def test_R_5_query_count_constant_across_page_sizes() -> None:
    a, b = build_world("A"), build_world("B")
    client, _ = sign_in_as(a, "owner")
    for world in (a, b):
        with tenant_context(world.organization_id):
            widgets = Widget.objects.bulk_create([Widget(name=f"w{i}") for i in range(260)])
            Gadget.objects.bulk_create([Gadget(widget=w, label="g") for w in widgets])
    _get(client, "/api/v1/me")  # warm the session and the cached permissions; then every request costs the same
    for path in ("/api/v1/isolation/widgets", "/api/v1/isolation/gadgets"):
        counts = set()
        for size in (10, 50, 200):
            with CaptureQueriesContext(connections["default"]) as captured:
                body = _get(client, f"{path}?limit={size}")
            assert len(body["items"]) == size
            counts.add(len(captured))
        assert len(counts) == 1, f"{path}: query count varies with page size: {counts}"


def test_R_5_keyset_pages_are_complete_ordered_and_scoped() -> None:
    a, b = build_world("A"), build_world("B")
    client, _ = sign_in_as(a, "owner")
    with tenant_context(a.organization_id):
        Widget.objects.bulk_create([Widget(name=f"a{i}") for i in range(123)])
        expected = list(Widget.objects.order_by("-id").values_list("id", flat=True))
    with tenant_context(b.organization_id):
        b_ids = set(Widget.objects.values_list("id", flat=True))
    seen: list[uuid.UUID] = []
    cursor: str | None = None
    while True:
        suffix = f"&cursor={cursor}" if cursor else ""
        body = _get(client, f"/api/v1/isolation/widgets?limit=50{suffix}")
        seen += [uuid.UUID(item["id"]) for item in body["items"]]
        cursor = body["next_cursor"]
        if cursor is None:
            break
    assert seen == expected
    assert len(seen) == len(set(seen)) == 125  # 123 bulk + the world's 2
    assert not set(seen) & b_ids


@pytest.mark.parametrize("bad", ["limit=0", "limit=201", "cursor=not-a-cursor"])
def test_R_5_list_rejects_unbounded_or_invalid_paging(bad: str) -> None:
    client, _ = sign_in_as(build_world("A"), "owner")
    response = client.get(f"/api/v1/isolation/widgets?{bad}")
    assert response.status_code == 422
    assert response.json()["code"] == "validation.invalid"


def test_R_5_scope_filter_runs_in_sql_for_own_records() -> None:
    """Team members hold isolation.widgets at scope O: the list is filtered in SQL to their own widgets."""
    a = build_world("A")
    client, _ = sign_in_as(a, "team_member")
    created = client.post("/api/v1/isolation/widgets", {"name": "mine"}, content_type="application/json")
    assert created.status_code == 201
    body = _get(client, "/api/v1/isolation/widgets?limit=200")
    assert [item["name"] for item in body["items"]] == ["mine"]
    other = client.get(f"/api/v1/isolation/widgets/{a.widget_id}")
    assert other.status_code == 404
