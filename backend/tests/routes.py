"""Registry of every API operation, for the generated isolation (G-PR-5) and policy-matrix (ST-AUTHZ-01) suites.

A new route without an entry here fails CI. `params` and `body` build the call from a World: called with tenant A's
world they point at A's data (cross-tenant attempt); called with the caller's own world they exercise the route.
"""

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from tests.support import World

PUBLIC: set[tuple[str, str]] = {("GET", "/api/v1/health")}


@dataclass(frozen=True)
class Case:
    params: Callable[[World], dict[str, str]] = lambda w: {}
    body: Callable[[World], dict[str, Any]] | None = None
    cross_tenant_status: int | None = None  # what B's Owner must get when pointing at A's data
    control: bool = True  # the same call on B's own data succeeds for B's Owner
    headers: Callable[[World], dict[str, str]] = lambda w: {}  # request headers, e.g. {"If-Match": '"1"'}


def _member(w: World) -> dict[str, str]:
    return {"membership_id": str(w.member_membership_id)}


def _company(w: World) -> dict[str, str]:
    return {"company_id": str(w.company_id)}


def _contact(w: World) -> dict[str, str]:
    return {"contact_id": str(w.contact_id)}


def _team(w: World) -> dict[str, str]:
    return {"unit_id": str(w.team_unit_id)}


def _in_a_week() -> str:
    from kernel import clock

    return (clock.now() + timedelta(days=7)).isoformat()


def _version_1(w: World) -> dict[str, str]:
    return {"If-Match": '"1"'}


ROUTES: dict[tuple[str, str], Case] = {
    # identity and session
    ("GET", "/api/v1/me"): Case(),
    ("GET", "/api/v1/organizations"): Case(),
    ("POST", "/api/v1/organizations"): Case(body=lambda w: {"name": "Another agency"}),
    ("POST", "/api/v1/session/organization"): Case(
        body=lambda w: {"organization_id": str(w.organization_id)}, cross_tenant_status=404
    ),
    ("POST", "/api/v1/session/leave-organization"): Case(control=False),  # an Owner of two leaving is valid, see SOD-9
    # memberships
    ("GET", "/api/v1/memberships"): Case(),
    ("GET", "/api/v1/memberships/{membership_id}"): Case(_member, cross_tenant_status=404),
    ("POST", "/api/v1/memberships/{membership_id}/roles"): Case(
        _member, body=lambda w: {"role": "sales_rep"}, cross_tenant_status=404
    ),
    ("DELETE", "/api/v1/memberships/{membership_id}/roles/{role}"): Case(
        lambda w: {**_member(w), "role": "team_member"}, cross_tenant_status=404
    ),
    ("POST", "/api/v1/memberships/{membership_id}/classes"): Case(
        _member, body=lambda w: {"data_class": "COST"}, cross_tenant_status=404
    ),
    ("POST", "/api/v1/memberships/{membership_id}/suspend"): Case(_member, cross_tenant_status=404),
    ("POST", "/api/v1/memberships/{membership_id}/reactivate"): Case(_member, cross_tenant_status=404),
    ("GET", "/api/v1/role-templates"): Case(),
    # invitations
    ("POST", "/api/v1/invitations"): Case(
        body=lambda w: {"email": f"new-{uuid.uuid4().hex[:8]}@example.test", "roles": ["team_member"]}
    ),
    ("POST", "/api/v1/invitations/accept"): Case(
        body=lambda w: {"token": w.invitation_token}, cross_tenant_status=404, control=False
    ),
    # privileged grants and ownership
    ("GET", "/api/v1/privileged-grants"): Case(),
    ("POST", "/api/v1/privileged-grants/{request_id}/confirm"): Case(
        lambda w: {"request_id": str(w.pending_grant_id)}, cross_tenant_status=404, control=False
    ),
    ("POST", "/api/v1/privileged-grants/{request_id}/reject"): Case(
        lambda w: {"request_id": str(w.pending_grant_id)}, cross_tenant_status=404, control=False
    ),
    ("POST", "/api/v1/ownership/transfer"): Case(body=_member, cross_tenant_status=404, control=False),
    # files (S0.7)
    ("POST", "/api/v1/files/upload-intents"): Case(
        body=lambda w: {"name": "brief.pdf", "content_type": "application/pdf", "size": 1000}
    ),
    ("POST", "/api/v1/files/{file_id}/complete"): Case(
        lambda w: {"file_id": str(w.file_id)},
        cross_tenant_status=404,
        control=False,  # already scanned
    ),
    ("GET", "/api/v1/files/{file_id}"): Case(lambda w: {"file_id": str(w.file_id)}, cross_tenant_status=404),
    ("GET", "/api/v1/files/{file_id}/download"): Case(lambda w: {"file_id": str(w.file_id)}, cross_tenant_status=404),
    # notifications (S0.7)
    ("GET", "/api/v1/notifications"): Case(),
    ("POST", "/api/v1/notifications/read"): Case(body=lambda w: {"ids": [str(w.notification_id)]}),
    # CRM: companies and contacts (S0.8). PATCH bodies leave the record in a valid state for every role.
    ("GET", "/api/v1/crm/import-template"): Case(),
    ("GET", "/api/v1/companies"): Case(),
    ("POST", "/api/v1/companies"): Case(body=lambda w: {"name": {"en": f"Company {uuid.uuid4().hex[:10]}"}}),
    ("GET", "/api/v1/companies/export"): Case(),
    ("POST", "/api/v1/companies/import"): Case(body=lambda w: {"csv": f"name_en\nImported {uuid.uuid4().hex[:10]}\n"}),
    ("GET", "/api/v1/companies/{company_id}"): Case(_company, cross_tenant_status=404),
    ("PATCH", "/api/v1/companies/{company_id}"): Case(
        _company, body=lambda w: {"industry": "Food"}, headers=_version_1, cross_tenant_status=404
    ),
    ("GET", "/api/v1/contacts"): Case(),
    ("POST", "/api/v1/contacts"): Case(
        body=lambda w: {"company_id": str(w.company_id), "name": "Omar"}, cross_tenant_status=404
    ),
    ("GET", "/api/v1/contacts/export"): Case(),
    ("POST", "/api/v1/contacts/import"): Case(
        body=lambda w: {"csv": f"company,name\n{w.company_id},Imported contact\n"}
    ),
    ("GET", "/api/v1/contacts/{contact_id}"): Case(_contact, cross_tenant_status=404),
    ("PATCH", "/api/v1/contacts/{contact_id}"): Case(
        _contact, body=lambda w: {"job_title": "Marketing lead"}, headers=_version_1, cross_tenant_status=404
    ),
    ("GET", "/api/v1/crm/assignees"): Case(),
    ("POST", "/api/v1/companies/reassign"): Case(
        body=lambda w: {"company_ids": [str(w.company_id)], "owner_id": str(w.owner_membership_id)},
        cross_tenant_status=404,
    ),
    ("GET", "/api/v1/sales/reports/clients"): Case(),
    # organization structure (sales hierarchy, ADR-0029)
    ("GET", "/api/v1/org/units"): Case(),
    ("GET", "/api/v1/org/people"): Case(),
    ("POST", "/api/v1/org/units"): Case(
        body=lambda w: {
            "kind": "team",
            "name_en": f"New team {uuid.uuid4().hex[:8]}",
            "parent_id": str(w.sales_unit_id),
        },
        cross_tenant_status=404,
    ),
    ("PATCH", "/api/v1/org/units/{unit_id}"): Case(_team, body=lambda w: {"name_ar": "فريق"}, cross_tenant_status=404),
    ("GET", "/api/v1/org/units/{unit_id}/members"): Case(_team, cross_tenant_status=404),
    ("POST", "/api/v1/org/units/{unit_id}/members"): Case(
        _team, body=lambda w: {"membership_id": str(w.co_owner_membership_id)}, cross_tenant_status=404
    ),
    ("DELETE", "/api/v1/org/units/{unit_id}/members/{membership_id}"): Case(
        lambda w: {**_team(w), "membership_id": str(w.member_membership_id)}, cross_tenant_status=404
    ),
    ("POST", "/api/v1/org/units/{unit_id}/leaders"): Case(
        _team, body=lambda w: {"membership_id": str(w.member_membership_id)}, cross_tenant_status=404
    ),
    ("POST", "/api/v1/org/units/{unit_id}/delegations"): Case(
        _team,
        body=lambda w: {"membership_id": str(w.member_membership_id), "ends_at": _in_a_week()},
        cross_tenant_status=404,
    ),
    ("DELETE", "/api/v1/org/leaderships/{leadership_id}"): Case(
        lambda w: {"leadership_id": str(w.leadership_id)}, cross_tenant_status=404
    ),
    # test-only tenant module (S0.3)
    ("GET", "/api/v1/isolation/widgets"): Case(),
    ("POST", "/api/v1/isolation/widgets"): Case(body=lambda w: {"name": "from B"}),
    ("GET", "/api/v1/isolation/widgets/{widget_id}"): Case(
        lambda w: {"widget_id": str(w.widget_id)}, cross_tenant_status=404
    ),
    ("PATCH", "/api/v1/isolation/widgets/{widget_id}"): Case(
        lambda w: {"widget_id": str(w.widget_id)}, body=lambda w: {"name": "hijacked"}, cross_tenant_status=404
    ),
    ("DELETE", "/api/v1/isolation/widgets/{widget_id}"): Case(
        lambda w: {"widget_id": str(w.spare_widget_id)}, cross_tenant_status=404
    ),
    ("GET", "/api/v1/isolation/gadgets"): Case(),
    ("POST", "/api/v1/isolation/gadgets"): Case(
        body=lambda w: {"widget_id": str(w.widget_id), "label": "attached"}, cross_tenant_status=404
    ),
    ("GET", "/api/v1/isolation/gadgets/{gadget_id}"): Case(
        lambda w: {"gadget_id": str(w.gadget_id)}, cross_tenant_status=404
    ),
}


def operations() -> list[tuple[str, str]]:
    from northstar.api import api

    schema = api.get_openapi_schema()
    return sorted(
        (method.upper(), path)
        for path, item in schema["paths"].items()
        for method in item
        if method in {"get", "post", "put", "patch", "delete"}
    )


def operation_policies() -> dict[tuple[str, str], Any]:
    """(method, path) -> the EndpointPolicy declared by the policy decorator (None when missing)."""
    from contexts.iam.policy import POLICY_ATTR
    from northstar.api import api

    found: dict[tuple[str, str], Any] = {}
    for prefix, router in api._routers:
        for path, path_view in router.path_operations.items():
            for operation in path_view.operations:
                full = "/api/v1" + ("/" + prefix.strip("/") if prefix.strip("/") else "") + path
                full = full.replace("//", "/")
                for method in operation.methods:
                    found[(method.upper(), full)] = getattr(operation.view_func, POLICY_ATTR, None)
    return found
