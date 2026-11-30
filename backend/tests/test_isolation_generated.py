"""Generated cross-tenant suite (G-PR-5; TEST_STRATEGY "Isolation"; ACCEPTANCE_CRITERIA Tenancy 1).

Every operation in the OpenAPI document is either PUBLIC or has an entry in FIXTURES, so a new route without an
isolation fixture fails CI. For each operation, tenant B calls it while pointing at tenant A's data. Generic
invariants, whatever the route:
  1. the response never contains any of tenant A's identifiers;
  2. tenant A's data is byte-for-byte unchanged afterwards;
  3. routes addressing one of A's records answer 404 (no existence oracle).
Role dimension (routes x methods x roles) is added in S0.4 when roles exist.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import pytest
from django.apps import apps
from django.test import Client

from kernel.models import TenantModel
from kernel.tenancy import tenant_context
from northstar.api import api
from tests.support import World, build_world

pytestmark = pytest.mark.django_db

PUBLIC: set[tuple[str, str]] = {("GET", "/api/v1/health")}


@dataclass(frozen=True)
class Case:
    params: Callable[[World], dict[str, str]] = lambda a: {}
    body: Callable[[World], dict[str, Any]] | None = None
    expect: int | None = None  # None: any status, the generic invariants still apply


FIXTURES: dict[tuple[str, str], Case] = {
    ("GET", "/api/v1/isolation/widgets"): Case(),
    ("POST", "/api/v1/isolation/widgets"): Case(body=lambda a: {"name": "from B"}),
    ("GET", "/api/v1/isolation/widgets/{widget_id}"): Case(lambda a: {"widget_id": str(a.widget_id)}, expect=404),
    ("PATCH", "/api/v1/isolation/widgets/{widget_id}"): Case(
        lambda a: {"widget_id": str(a.widget_id)}, body=lambda a: {"name": "hijacked"}, expect=404
    ),
    ("DELETE", "/api/v1/isolation/widgets/{widget_id}"): Case(
        lambda a: {"widget_id": str(a.spare_widget_id)}, expect=404
    ),
    ("GET", "/api/v1/isolation/gadgets"): Case(),
    ("POST", "/api/v1/isolation/gadgets"): Case(
        body=lambda a: {"widget_id": str(a.widget_id), "label": "attached to A"}, expect=404
    ),
    ("GET", "/api/v1/isolation/gadgets/{gadget_id}"): Case(lambda a: {"gadget_id": str(a.gadget_id)}, expect=404),
}


def operations() -> list[tuple[str, str]]:
    schema = api.get_openapi_schema()
    return sorted(
        (method.upper(), path)
        for path, item in schema["paths"].items()
        for method in item
        if method in {"get", "post", "put", "patch", "delete"}
    )


def tenant_snapshot(organization_id: Any) -> dict[str, list[dict[str, Any]]]:
    tenant_models = [m for m in apps.get_models() if issubclass(m, TenantModel) and m.app_role_can_select]
    with tenant_context(organization_id):
        return {
            m._meta.label: sorted((dict(r) for r in m._default_manager.order_by("id").values()), key=str)
            for m in tenant_models
        }


def tenant_ids(snapshot: dict[str, list[dict[str, Any]]]) -> set[str]:
    return {str(row["id"]) for rows in snapshot.values() for row in rows}


def test_every_route_is_public_or_has_an_isolation_fixture() -> None:
    ops = set(operations())
    assert ops - PUBLIC - set(FIXTURES) == set(), "routes without an isolation fixture"
    assert set(FIXTURES) - ops == set(), "stale isolation fixtures (route no longer exists)"


@pytest.mark.parametrize(("method", "path"), [op for op in operations() if op not in PUBLIC])
def test_cross_tenant_access_is_impossible(client: Client, method: str, path: str) -> None:
    case = FIXTURES.get((method, path))
    if case is None:
        pytest.fail(f"{method} {path} has no isolation fixture")
    a, b = build_world("Tenant A"), build_world("Tenant B")
    before = tenant_snapshot(a.organization_id)
    forbidden = {*tenant_ids(before), str(a.organization_id)}

    def call(world: World) -> Any:
        body = json.dumps(case.body(world)) if case.body else ""
        return client.generic(
            method,
            path.format(**case.params(world)),
            body,
            content_type="application/json",
            headers={"X-Test-Org": str(b.organization_id)},
        )

    response = call(a)

    text = response.content.decode()
    leaked = sorted(i for i in forbidden if i in text)
    assert leaked == [], f"{method} {path} leaked tenant A identifiers: {leaked}"
    assert tenant_snapshot(a.organization_id) == before, f"{method} {path} changed tenant A data"
    if case.expect is not None:
        assert response.status_code == case.expect, response.content
    # Control: the same route works for B's own data, so a 404 above is isolation, not a broken route.
    control = call(b)
    assert control.status_code < 400, control.content
