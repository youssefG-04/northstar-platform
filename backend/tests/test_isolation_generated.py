"""Generated cross-tenant suite: routes x methods x roles (G-PR-5; ACCEPTANCE_CRITERIA Tenancy 1; ST-ISO-01).

For every operation in the OpenAPI document and every role, a member of tenant B calls it while pointing at tenant A's
data. Whatever the route and role:
  1. the response contains none of tenant A's identifiers or member emails;
  2. tenant A's data is unchanged;
  3. no existence oracle: the answer is the same as for random identifiers;
  4. for B's Owner, routes that address one of A's records answer 404;
and, as a control, the same call by B's Owner on B's own data succeeds (so a 404 is isolation, not a broken route).
"""

import json
import uuid
from typing import Any

import pytest
from django.apps import apps
from django.db import connection
from django.test import Client
from psycopg import sql

from contexts.iam.catalogue import ROLES
from kernel.models import TenantModel
from kernel.tenancy import tenant_context
from tests.routes import PUBLIC, ROUTES, Case, operations
from tests.support import World, build_world, problem_code, sign_in_as

pytestmark = pytest.mark.django_db


def _tenant_models() -> list[Any]:
    return [m for m in apps.get_models() if issubclass(m, TenantModel) and m.app_role_can_select]


def tenant_snapshot(organization_id: uuid.UUID) -> dict[str, list[dict[str, Any]]]:
    with tenant_context(organization_id):
        return {
            m._meta.label: sorted((dict(r) for r in m._default_manager.order_by("id").values()), key=str)
            for m in _tenant_models()
        }


def tenant_digest(organization_id: uuid.UUID) -> dict[str, str]:
    """Hash of every row of the tenant, per table, computed by PostgreSQL (same coverage as the snapshot, cheaper)."""
    statement = sql.SQL("SELECT md5(coalesce(string_agg(t::text, '|' ORDER BY t.id), '')) FROM {} t")
    digests = {}
    with tenant_context(organization_id), connection.cursor() as cursor:
        for model in _tenant_models():
            cursor.execute(statement.format(sql.Identifier(model._meta.db_table)))
            row = cursor.fetchone()
            digests[model._meta.label] = str(row[0] if row else "")
    return digests


def secrets_of(world: World, snapshot: dict[str, list[dict[str, Any]]]) -> set[str]:
    values = {str(world.organization_id), world.invitation_token, world.owner.email, world.member.email}
    values |= set(world.crm_secrets)
    for rows in snapshot.values():
        for row in rows:
            values |= {str(v) for v in row.values() if isinstance(v, uuid.UUID)}
    return values


def call(
    client: Client,
    method: str,
    path: str,
    params: dict[str, str],
    body: dict[str, Any] | None,
    headers: dict[str, str] | None = None,
) -> Any:
    return client.generic(
        method,
        path.format(**params),
        json.dumps(body) if body is not None else "",
        content_type="application/json",
        headers=headers,
    )


def randomized(value: Any, secrets: set[str]) -> Any:
    if isinstance(value, dict):
        return {k: randomized(v, secrets) for k, v in value.items()}
    if isinstance(value, str) and value in secrets:
        return str(uuid.uuid4())
    return value


def test_every_route_is_public_or_registered() -> None:
    ops = set(operations())
    assert ops - PUBLIC - set(ROUTES) == set(), "routes without an isolation/matrix entry in tests/routes.py"
    assert set(ROUTES) - ops == set(), "stale entries in tests/routes.py (route no longer exists)"


@pytest.mark.parametrize(("method", "path"), [op for op in operations() if op not in PUBLIC])
def test_cross_tenant_access_is_impossible_for_every_role(method: str, path: str) -> None:
    case: Case | None = ROUTES.get((method, path))
    if case is None:
        pytest.fail(f"{method} {path} has no entry in tests/routes.py")
    a, b = build_world("Tenant A"), build_world("Tenant B")
    secrets = secrets_of(a, tenant_snapshot(a.organization_id))
    before = tenant_digest(a.organization_id)
    params, body = case.params(a), case.body(a) if case.body else None
    for role in ROLES:
        client, _ = sign_in_as(b, role)
        response = call(client, method, path, params, body, case.headers(a))
        text = response.content.decode()
        leaked = sorted(s for s in secrets if s in text)
        assert leaked == [], f"{role}: {method} {path} leaked tenant A data: {leaked}"
        assert tenant_digest(a.organization_id) == before, f"{role}: {method} {path} changed tenant A data"
        if role == "owner" and case.cross_tenant_status is not None:
            assert response.status_code == case.cross_tenant_status, (role, response.content)
        probe = call(client, method, path, randomized(params, secrets), randomized(body, secrets), case.headers(a))
        same = (probe.status_code, problem_code(probe)) == (response.status_code, problem_code(response))
        if params or (body and randomized(body, secrets) != body):
            assert same, f"{role}: {method} {path} answers differently for A's ids and random ids (existence oracle)"
    if case.control:
        client, _ = sign_in_as(b, "owner")
        control = call(client, method, path, case.params(b), case.body(b) if case.body else None, case.headers(b))
        assert control.status_code < 400, (method, path, control.content)
