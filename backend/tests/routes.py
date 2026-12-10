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

PUBLIC: set[tuple[str, str]] = {
    ("GET", "/api/v1/health"),
    # the client's decision link: the token is the credential (tests/test_commercial.py covers it)
    ("GET", "/api/v1/public/decisions/{token}"),
    ("GET", "/api/v1/public/decisions/{token}/pdf"),
    ("POST", "/api/v1/public/decisions/{token}"),
    ("GET", "/api/v1/public/invoices/{token}"),  # the client's invoice link (tests/test_billing.py)
    ("POST", "/api/v1/invitations/claim"),  # a client user's first visit: the token (tests/test_portal.py)
}


@dataclass(frozen=True)
class Case:
    params: Callable[[World], dict[str, str]] = lambda w: {}
    body: Callable[[World], dict[str, Any]] | None = None
    cross_tenant_status: int | None = None  # what B's Owner must get when pointing at A's data
    control: bool = True  # the same call on B's own data succeeds for B's Owner
    headers: Callable[[World], dict[str, str]] = lambda w: {}  # request headers, e.g. {"If-Match": '"1"'}
    caller: str = "owner"  # whose control call succeeds; "client_user" for the portal


def _member(w: World) -> dict[str, str]:
    return {"membership_id": str(w.member_membership_id)}


def _company(w: World) -> dict[str, str]:
    return {"company_id": str(w.company_id)}


def _contact(w: World) -> dict[str, str]:
    return {"contact_id": str(w.contact_id)}


def _lead(w: World) -> dict[str, str]:
    return {"lead_id": str(w.lead_id)}


def _opportunity(w: World) -> dict[str, str]:
    return {"opportunity_id": str(w.opportunity_id)}


def _activity(w: World) -> dict[str, str]:
    return {"activity_id": str(w.activity_id)}


def _pipeline_body(name: str) -> dict[str, Any]:
    stages = [("Open", 10, "open"), ("Won", 100, "won"), ("Lost", 0, "lost")]
    return {"name_en": name, "stages": [{"name_en": n, "probability": p, "outcome": o} for n, p, o in stages]}


def _team(w: World) -> dict[str, str]:
    return {"unit_id": str(w.team_unit_id)}


def _in_a_week() -> str:
    from kernel import clock

    return (clock.now() + timedelta(days=7)).isoformat()


def _proposal(w: World) -> dict[str, str]:
    return {"proposal_id": str(w.proposal_id)}


def _ai_conversation(w: World) -> dict[str, str]:
    return {"conversation_id": str(w.ai_conversation_id)}


def _ai_proposal(w: World) -> dict[str, str]:
    return {"proposal_id": str(w.ai_proposal_id)}


def _agreement(w: World) -> dict[str, str]:
    return {"agreement_id": str(w.agreement_id)}


def _change(w: World) -> dict[str, str]:
    return {"change_order_id": str(w.change_order_id)}


def _service_line(w: World) -> dict[str, Any]:
    return {"lines": [{"service_id": str(w.service_id), "quantity": "2", "tax_code_id": str(w.tax_code_id)}]}


def _one_day_card(w: World) -> dict[str, Any]:
    """A rate card valid for one random far-future day, so repeated calls never overlap."""
    from datetime import date

    day = (date(2200, 1, 1) + timedelta(days=uuid.uuid4().int % 300_000)).isoformat()
    return {
        "currency": "EGP",
        "valid_from": day,
        "valid_to": day,
        "lines": [{"service_id": str(w.service_id), "price_minor": 100}],
    }


def _person(w: World) -> dict[str, str]:
    return {"membership_id": str(w.member_membership_id)}


def _random_future(days_from: int = 500) -> str:
    from kernel import clock

    return (clock.now().date() + timedelta(days=days_from + uuid.uuid4().int % 20_000)).isoformat()


def _project(w: World) -> dict[str, str]:
    return {"project_id": str(w.project_id)}


def _task(w: World) -> dict[str, str]:
    return {"task_id": str(w.task_id)}


def _booking(w: World) -> dict[str, str]:
    return {"booking_id": str(w.booking_id)}


def _invoice(w: World) -> dict[str, str]:
    return {"invoice_id": str(w.invoice_id)}


def _expense(w: World) -> dict[str, str]:
    return {"expense_id": str(w.expense_id)}


def _expense_body(w: World) -> dict[str, Any]:
    return {"category": "travel", "description": "Taxi", "spent_on": "2026-01-05", "currency": "EGP",
            "amount_minor": 500, "project_id": str(w.project_id)}  # fmt: skip


def _portal_user(w: World) -> dict[str, str]:
    return {"company_id": str(w.client_id), "user_id": str(w.portal_user_id)}


def _review(w: World) -> dict[str, str]:
    return {"item_id": str(w.client_review_id)}


def _portal(**options: Any) -> Case:
    return Case(**{"caller": "client_user", **options})


def _einvoice(w: World) -> dict[str, str]:
    return {"einvoice_id": str(w.einvoice_id)}


def _address(w: World) -> dict[str, str]:
    return {"governorate": "Cairo", "city": "Maadi", "street": "Road 9", "building": "12"}


def _version_1(w: World) -> dict[str, str]:
    return {"If-Match": '"1"'}


def _payment(w: World) -> dict[str, str]:
    return {"payment_id": str(w.payment_id)}


def _version_2(w: World) -> dict[str, str]:
    return {"If-Match": '"2"'}


def _issue_headers(w: World) -> dict[str, str]:
    return {"If-Match": '"2"', "Idempotency-Key": uuid.uuid4().hex}


def _timesheet(w: World) -> dict[str, str]:
    return {"timesheet_id": str(w.timesheet_id)}


def _today() -> str:
    from kernel import clock

    return clock.now().date().isoformat()


def _version_0(w: World) -> dict[str, str]:
    return {"If-Match": '"0"'}


def _deliverable(w: World) -> dict[str, str]:
    return {"deliverable_id": str(w.deliverable_id)}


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
    # break-glass support access (S1.12 part 3): no request exists in these worlds, so any id is not found
    ("GET", "/api/v1/support-access-requests"): Case(),
    ("GET", "/api/v1/support-access-requests/{access_id}/reads"): Case(
        params=lambda w: {"access_id": str(uuid.uuid4())}, cross_tenant_status=404, control=False
    ),
    ("POST", "/api/v1/support-access-requests/{access_id}/approve"): Case(
        params=lambda w: {"access_id": str(uuid.uuid4())}, cross_tenant_status=404, control=False
    ),
    ("POST", "/api/v1/support-access-requests/{access_id}/revoke"): Case(
        params=lambda w: {"access_id": str(uuid.uuid4())}, cross_tenant_status=404, control=False
    ),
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
    # S1.3 sales: settings, leads, opportunities, activities, targets, company archive and merge
    ("GET", "/api/v1/crm/pipelines"): Case(),
    ("POST", "/api/v1/crm/pipelines"): Case(body=lambda w: _pipeline_body(f"Pipeline {uuid.uuid4().hex[:6]}")),
    ("PUT", "/api/v1/crm/pipelines/{pipeline_id}"): Case(
        lambda w: {"pipeline_id": str(w.pipeline_id)},
        body=lambda w: _pipeline_body("Renamed"),
        cross_tenant_status=404,
        control=False,  # replacing the default stages archives the ones that the world's opportunity sits in
    ),
    ("GET", "/api/v1/crm/sources"): Case(),
    ("POST", "/api/v1/crm/sources"): Case(body=lambda w: {"name_en": "Podcast"}),
    ("PATCH", "/api/v1/crm/sources/{source_id}"): Case(
        lambda w: {"source_id": str(w.source_id)}, body=lambda w: {"name_en": "Web"}, cross_tenant_status=404
    ),
    ("GET", "/api/v1/crm/custom-fields"): Case(),
    ("POST", "/api/v1/crm/custom-fields"): Case(
        body=lambda w: {
            "entity": "companies",
            "key": f"tier_{uuid.uuid4().hex[:6]}",
            "kind": "text",
            "label_en": "Tier",
        }
    ),
    ("PATCH", "/api/v1/crm/custom-fields/{field_id}"): Case(
        lambda w: {"field_id": str(w.field_id)}, body=lambda w: {"label_en": "Budget (EGP)"}, cross_tenant_status=404
    ),
    ("POST", "/api/v1/companies/{company_id}/archive"): Case(_company, headers=_version_1, cross_tenant_status=404),
    ("POST", "/api/v1/companies/{company_id}/restore"): Case(_company, headers=_version_1, cross_tenant_status=404),
    ("POST", "/api/v1/companies/{company_id}/merge"): Case(
        _company, body=lambda w: {"survivor_id": str(w.company_id)}, cross_tenant_status=404, control=False
    ),
    ("GET", "/api/v1/leads"): Case(),
    ("POST", "/api/v1/leads"): Case(body=lambda w: {"name": f"Lead {uuid.uuid4().hex[:8]}", "currency": "EGP"}),
    ("GET", "/api/v1/leads/export"): Case(),
    ("POST", "/api/v1/leads/import"): Case(
        body=lambda w: {"csv": f"name,currency\nImported {uuid.uuid4().hex[:8]},EGP\n"}
    ),
    ("GET", "/api/v1/leads/{lead_id}"): Case(_lead, cross_tenant_status=404),
    ("PATCH", "/api/v1/leads/{lead_id}"): Case(
        _lead, body=lambda w: {"industry": "Retail"}, headers=_version_1, cross_tenant_status=404
    ),
    ("GET", "/api/v1/leads/{lead_id}/conversion"): Case(_lead, cross_tenant_status=404),
    ("POST", "/api/v1/leads/{lead_id}/convert"): Case(
        _lead, body=lambda w: {"confirmed": True}, cross_tenant_status=404, control=False
    ),
    ("GET", "/api/v1/pipeline/board"): Case(),
    ("GET", "/api/v1/opportunities"): Case(),
    ("POST", "/api/v1/opportunities"): Case(
        body=lambda w: {"name": "New deal", "company_id": str(w.company_id), "currency": "EGP"}, cross_tenant_status=404
    ),
    ("GET", "/api/v1/opportunities/export"): Case(),
    ("GET", "/api/v1/opportunities/{opportunity_id}"): Case(_opportunity, cross_tenant_status=404),
    ("PATCH", "/api/v1/opportunities/{opportunity_id}"): Case(
        _opportunity, body=lambda w: {"competitors": "Agency X"}, headers=_version_1, cross_tenant_status=404
    ),
    ("POST", "/api/v1/opportunities/{opportunity_id}/move-stage"): Case(
        _opportunity,
        body=lambda w: {"stage_id": str(w.won_stage_id), "confirmed": True},
        headers=_version_1,
        cross_tenant_status=404,
    ),
    ("GET", "/api/v1/activities"): Case(),
    ("POST", "/api/v1/activities"): Case(
        body=lambda w: {"kind": "task", "subject": "Follow up", "company_id": str(w.company_id)},
        cross_tenant_status=404,
    ),
    ("GET", "/api/v1/activities/{activity_id}"): Case(_activity, cross_tenant_status=404),
    ("PATCH", "/api/v1/activities/{activity_id}"): Case(
        _activity, body=lambda w: {"subject": "Call back"}, headers=_version_1, cross_tenant_status=404
    ),
    ("POST", "/api/v1/activities/{activity_id}/finish"): Case(
        _activity, body=lambda w: {"status": "done", "outcome": "Booked"}, headers=_version_1, cross_tenant_status=404
    ),
    ("PUT", "/api/v1/sales/targets"): Case(
        body=lambda w: {
            "month": "2027-03",
            "unit_id": str(w.team_unit_id),
            "amount_minor": 1_000_000,
            "currency": "EGP",
        },
        cross_tenant_status=404,
    ),
    ("GET", "/api/v1/sales/reports/performance"): Case(),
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
    # S1.4 finance foundation and commercial
    ("GET", "/api/v1/finance/legal-entities"): Case(),
    ("POST", "/api/v1/finance/legal-entities"): Case(
        body=lambda w: {
            "name_en": "Second entity",
            "country": "AE",
            "base_currency": "AED",
            "prefix": f"E{uuid.uuid4().hex[:6].upper()}",
        }
    ),
    ("PATCH", "/api/v1/finance/legal-entities/{entity_id}"): Case(
        lambda w: {"entity_id": str(w.legal_entity_id)},
        body=lambda w: {"name_en": "Renamed entity", "country": "EG", "base_currency": "EGP", "prefix": "NA"},
        cross_tenant_status=404,
    ),
    ("GET", "/api/v1/finance/tax-codes"): Case(),
    ("POST", "/api/v1/finance/tax-codes"): Case(
        body=lambda w: {
            "code": f"T{uuid.uuid4().hex[:6].upper()}",
            "rates": [{"rate_bp": 500, "valid_from": "2021-01-01"}],
        }
    ),
    ("PUT", "/api/v1/finance/tax-codes/{tax_code_id}"): Case(
        lambda w: {"tax_code_id": str(w.tax_code_id)},
        body=lambda w: {"code": "VAT", "name_en": "VAT", "rates": [{"rate_bp": 1400, "valid_from": "2020-01-01"}]},
        cross_tenant_status=404,
    ),
    ("GET", "/api/v1/commercial/job-roles"): Case(),
    ("POST", "/api/v1/commercial/job-roles"): Case(body=lambda w: {"name_en": "Copywriter"}),
    ("PATCH", "/api/v1/commercial/job-roles/{role_id}"): Case(
        lambda w: {"role_id": str(w.job_role_id)},
        body=lambda w: {"name_en": "Senior designer"},
        cross_tenant_status=404,
    ),
    ("GET", "/api/v1/commercial/services"): Case(),
    ("POST", "/api/v1/commercial/services"): Case(body=lambda w: {"name_en": "Copywriting", "unit": "deliverable"}),
    ("PUT", "/api/v1/commercial/services/{service_id}"): Case(
        lambda w: {"service_id": str(w.service_id)},
        body=lambda w: {"name_en": "Design", "unit": "hour"},
        cross_tenant_status=404,
    ),
    ("GET", "/api/v1/commercial/rate-cards"): Case(),
    ("POST", "/api/v1/commercial/rate-cards"): Case(body=_one_day_card, cross_tenant_status=422),
    ("PUT", "/api/v1/commercial/rate-cards/{card_id}"): Case(
        lambda w: {"card_id": str(w.rate_card_id)},
        body=lambda w: {
            "currency": "EGP",
            "valid_from": "2020-01-01",
            "valid_to": "2099-12-31",
            "lines": [{"service_id": str(w.service_id), "price_minor": 160_000}],
        },
        cross_tenant_status=404,
    ),
    ("GET", "/api/v1/commercial/cost-rates"): Case(),
    ("POST", "/api/v1/commercial/cost-rates"): Case(
        body=lambda w: {
            "job_role_id": str(w.job_role_id),
            "currency": "EGP",
            "cost_minor": 40_000,
            "valid_from": "2021-01-01",
        },
        cross_tenant_status=422,
    ),
    ("GET", "/api/v1/commercial/settings"): Case(),
    ("PUT", "/api/v1/commercial/settings"): Case(body=lambda w: {"discount_threshold_bp": 500}),
    ("GET", "/api/v1/proposals"): Case(),
    ("POST", "/api/v1/proposals"): Case(
        body=lambda w: {"opportunity_id": str(w.opportunity_id)}, cross_tenant_status=404
    ),
    ("GET", "/api/v1/proposals/{proposal_id}"): Case(_proposal, cross_tenant_status=404),
    ("PATCH", "/api/v1/proposals/{proposal_id}"): Case(
        _proposal, body=lambda w: {"terms_en": "Net 30"}, headers=_version_1, cross_tenant_status=404
    ),
    ("POST", "/api/v1/proposals/{proposal_id}/preview"): Case(_proposal, body=_service_line, cross_tenant_status=404),
    ("PUT", "/api/v1/proposals/{proposal_id}/lines"): Case(
        _proposal, body=_service_line, headers=_version_1, cross_tenant_status=404
    ),
    ("POST", "/api/v1/proposals/{proposal_id}/submit"): Case(
        _proposal,
        headers=_version_1,
        cross_tenant_status=404,
        control=False,  # a proposal without lines is refused
    ),
    ("POST", "/api/v1/proposals/{proposal_id}/review"): Case(
        _proposal, body=lambda w: {"decision": "approve"}, headers=_version_1, cross_tenant_status=404, control=False
    ),
    ("POST", "/api/v1/proposals/{proposal_id}/new-version"): Case(_proposal, cross_tenant_status=404, control=False),
    ("POST", "/api/v1/proposals/{proposal_id}/send"): Case(
        _proposal,
        body=lambda w: {"email": "client@example.test"},
        headers=_version_1,
        cross_tenant_status=404,
        control=False,  # only an approved proposal is sent
    ),
    ("GET", "/api/v1/proposals/{proposal_id}/pdf"): Case(_proposal, cross_tenant_status=404),
    ("GET", "/api/v1/agreements"): Case(),
    ("POST", "/api/v1/agreements"): Case(
        body=lambda w: {"opportunity_id": str(w.opportunity_id), "kind": "tm", "confirm_won": True},
        cross_tenant_status=404,
    ),
    ("GET", "/api/v1/agreements/{agreement_id}"): Case(_agreement, cross_tenant_status=404),
    ("PATCH", "/api/v1/agreements/{agreement_id}"): Case(
        _agreement,
        body=lambda w: {"terms_en": "x"},
        headers=_version_1,
        cross_tenant_status=404,
        control=False,  # the world's agreement is approved: its terms are frozen (L-10)
    ),
    ("POST", "/api/v1/agreements/{agreement_id}/submit"): Case(
        _agreement, headers=_version_1, cross_tenant_status=404, control=False
    ),
    ("POST", "/api/v1/agreements/{agreement_id}/review"): Case(
        _agreement, body=lambda w: {"decision": "approve"}, headers=_version_1, cross_tenant_status=404, control=False
    ),
    ("POST", "/api/v1/agreements/{agreement_id}/activate"): Case(
        _agreement, headers=lambda w: {"If-Match": '"4"'}, cross_tenant_status=404
    ),
    ("GET", "/api/v1/agreements/{agreement_id}/change-orders"): Case(_agreement),
    ("POST", "/api/v1/agreements/{agreement_id}/change-orders"): Case(
        _agreement, body=lambda w: {"title": "More scope"}, cross_tenant_status=404
    ),
    ("GET", "/api/v1/change-orders/{change_order_id}"): Case(_change, cross_tenant_status=404),
    ("PUT", "/api/v1/change-orders/{change_order_id}/lines"): Case(
        _change,
        body=lambda w: {"lines": [{"service_id": str(w.service_id), "quantity_delta": "5"}]},
        headers=_version_1,
        cross_tenant_status=404,
    ),
    ("POST", "/api/v1/change-orders/{change_order_id}/submit"): Case(
        _change, headers=_version_1, cross_tenant_status=404, control=False
    ),
    ("POST", "/api/v1/change-orders/{change_order_id}/review"): Case(
        _change, body=lambda w: {"decision": "approve"}, headers=_version_1, cross_tenant_status=404, control=False
    ),
    ("POST", "/api/v1/change-orders/{change_order_id}/send"): Case(
        _change,
        body=lambda w: {"email": "client@example.test"},
        headers=_version_1,
        cross_tenant_status=404,
        control=False,
    ),
    ("POST", "/api/v1/change-orders/{change_order_id}/apply"): Case(
        _change, headers=_version_1, cross_tenant_status=404, control=False
    ),
    ("GET", "/api/v1/change-orders/{change_order_id}/pdf"): Case(_change, cross_tenant_status=404),
    # S1.1 people: directory, profiles (masked), skills, capacity, compensation, taxonomy, working calendar.
    # control=False: the Owner reads profiles organization-wide but does not manage them (HR does; tested by hand).
    ("GET", "/api/v1/people"): Case(),
    ("GET", "/api/v1/people/{membership_id}"): Case(_person, cross_tenant_status=404),
    ("PATCH", "/api/v1/people/{membership_id}"): Case(
        _person,
        body=lambda w: {"work_phone": "+20 2 1234 5678"},
        headers=_version_1,
        control=False,
    ),
    ("PUT", "/api/v1/people/{membership_id}/skills"): Case(
        _person,
        body=lambda w: {"skills": [{"skill_id": str(w.skill_id), "level": 3}]},
        control=False,
    ),
    ("GET", "/api/v1/people/{membership_id}/capacity"): Case(_person, cross_tenant_status=404),
    ("GET", "/api/v1/people/{membership_id}/compensation"): Case(_person, cross_tenant_status=404),
    ("POST", "/api/v1/people/{membership_id}/compensation"): Case(
        _person,
        body=lambda w: {
            "amount_minor": 2_500_000,
            "currency": "EGP",
            "period": "monthly",
            "effective_from": _random_future(0),
        },
        cross_tenant_status=404,
    ),
    ("GET", "/api/v1/people-settings/skills"): Case(),
    ("POST", "/api/v1/people-settings/skills"): Case(body=lambda w: {"name_en": "Copywriting"}, control=False),
    ("PATCH", "/api/v1/people-settings/skills/{skill_id}"): Case(
        lambda w: {"skill_id": str(w.skill_id)},
        body=lambda w: {"name_en": "Motion"},
        control=False,
    ),
    ("GET", "/api/v1/people-settings/positions"): Case(),
    ("POST", "/api/v1/people-settings/positions"): Case(body=lambda w: {"name_en": "Editor"}, control=False),
    ("PUT", "/api/v1/people-settings/positions/{position_id}"): Case(
        lambda w: {"position_id": str(w.position_id)},
        body=lambda w: {"name_en": "Lead designer"},
        control=False,
    ),
    ("GET", "/api/v1/people-settings/seniorities"): Case(),
    ("POST", "/api/v1/people-settings/seniorities"): Case(body=lambda w: {"name_en": "Junior"}, control=False),
    ("PATCH", "/api/v1/people-settings/seniorities/{seniority_id}"): Case(
        lambda w: {"seniority_id": str(w.seniority_id)},
        body=lambda w: {"name_en": "Principal"},
        control=False,
    ),
    ("GET", "/api/v1/calendar/work-weeks"): Case(),
    ("POST", "/api/v1/calendar/work-weeks"): Case(
        body=lambda w: {"valid_from": _random_future(), "days": [6, 0, 1, 2, 3], "minutes_per_day": 450}
    ),
    ("DELETE", "/api/v1/calendar/work-weeks/{policy_id}"): Case(
        lambda w: {"policy_id": str(w.work_week_id)}, cross_tenant_status=404
    ),
    ("GET", "/api/v1/calendar/holidays"): Case(),
    ("POST", "/api/v1/calendar/holidays"): Case(body=lambda w: {"date": _random_future(), "name_en": "Agency day"}),
    ("DELETE", "/api/v1/calendar/holidays/{holiday_id}"): Case(
        lambda w: {"holiday_id": str(w.holiday_id)}, cross_tenant_status=404
    ),
    # S1.2 approvals engine and leave. control=False where the Owner is not a participant (approvals) or does not
    # request leave (the Owner approves leave organization-wide); those paths are tested by hand.
    ("GET", "/api/v1/approvals/inbox"): Case(),
    ("GET", "/api/v1/approvals/mine"): Case(),
    ("GET", "/api/v1/approvals/chains"): Case(),
    ("POST", "/api/v1/approvals/chains"): Case(
        body=lambda w: {
            "request_type": "leave",
            "valid_from": _random_future() + "T00:00:00Z",
            "steps": [{"rules": ["team_lead"]}],
        }
    ),
    ("GET", "/api/v1/approvals/{request_id}"): Case(
        lambda w: {"request_id": str(w.leave_approval_id)}, cross_tenant_status=404, control=False
    ),
    ("POST", "/api/v1/approvals/{request_id}/decide"): Case(
        lambda w: {"request_id": str(w.leave_approval_id)},
        body=lambda w: {"decision": "approve"},
        cross_tenant_status=404,
        control=False,
    ),
    ("GET", "/api/v1/leave/types"): Case(),
    ("POST", "/api/v1/leave/types"): Case(
        body=lambda w: {"code": f"study_{uuid.uuid4().hex[:6]}", "name_en": "Study leave", "needs_balance": False}
    ),
    ("PATCH", "/api/v1/leave/types/{type_id}"): Case(
        lambda w: {"type_id": str(w.leave_type_id)},
        body=lambda w: {"name_en": "Annual leave"},
        cross_tenant_status=404,
    ),
    ("POST", "/api/v1/leave/types/{type_id}/policies"): Case(
        lambda w: {"type_id": str(w.leave_type_id)},
        body=lambda w: {"valid_from": _random_future(), "tiers": [{"days": 21, "years": 0}]},
        cross_tenant_status=404,
    ),
    ("GET", "/api/v1/leave/balances"): Case(),
    ("POST", "/api/v1/leave/preview"): Case(
        body=lambda w: {
            "leave_type_id": str(w.leave_type_id),
            "start_date": _random_future(),
            "end_date": _random_future(30_000),
        },
        control=False,
    ),
    ("GET", "/api/v1/leave/requests"): Case(),
    ("POST", "/api/v1/leave/requests"): Case(
        body=lambda w: {
            "leave_type_id": str(w.leave_type_id),
            "start_date": _random_future(),
            "end_date": _random_future(30_000),
            "units": "1",
        },
        control=False,
    ),
    ("GET", "/api/v1/leave/team"): Case(),
    ("GET", "/api/v1/leave/requests/{request_id}"): Case(
        lambda w: {"request_id": str(w.leave_request_id)}, cross_tenant_status=404
    ),
    ("POST", "/api/v1/leave/requests/{request_id}/cancel"): Case(
        lambda w: {"request_id": str(w.leave_request_id)},
        body=lambda w: {"reason": "Plans changed"},
        cross_tenant_status=404,
    ),
    ("POST", "/api/v1/leave/adjustments/{membership_id}"): Case(
        _person,
        body=lambda w: {"leave_type_id": str(w.leave_type_id), "year": 2026, "units": "1", "note": "Correction"},
        cross_tenant_status=404,
    ),
    # S1.5a delivery
    ("GET", "/api/v1/project-templates"): Case(),
    ("POST", "/api/v1/project-templates"): Case(body=lambda w: {"name_en": "Retainer", "phases": []}),
    ("PUT", "/api/v1/project-templates/{template_id}"): Case(
        lambda w: {"template_id": str(w.project_template_id)},
        body=lambda w: {"name_en": "Launch"},
        cross_tenant_status=404,
    ),
    ("GET", "/api/v1/projects"): Case(),
    ("POST", "/api/v1/projects"): Case(body=lambda w: {"name": "Internal tools", "start_date": "2027-01-03"}),
    ("GET", "/api/v1/projects/{project_id}"): Case(_project, cross_tenant_status=404),
    ("PATCH", "/api/v1/projects/{project_id}"): Case(
        _project, body=lambda w: {"description": "Brief"}, headers=_version_1, cross_tenant_status=404
    ),
    # the world's project still has open work, so closing it is refused (L-12); tests/test_delivery.py closes one
    ("POST", "/api/v1/projects/{project_id}/close"): Case(
        _project, headers=_version_1, cross_tenant_status=404, control=False
    ),
    ("POST", "/api/v1/projects/{project_id}/members"): Case(
        _project, body=lambda w: {"membership_id": str(w.member_membership_id)}, cross_tenant_status=404
    ),
    ("DELETE", "/api/v1/projects/{project_id}/members/{membership_id}"): Case(
        lambda w: {"project_id": str(w.project_id), "membership_id": str(w.co_owner_membership_id)},
        cross_tenant_status=404,
    ),
    ("PUT", "/api/v1/projects/{project_id}/budget"): Case(
        _project,
        body=lambda w: {"lines": [{"job_role_id": str(w.job_role_id), "minutes": 600}]},
        cross_tenant_status=404,
    ),
    ("POST", "/api/v1/projects/{project_id}/milestones"): Case(
        _project, body=lambda w: {"title": "Beta", "due_date": "2027-06-01"}, cross_tenant_status=404
    ),
    ("PATCH", "/api/v1/projects/{project_id}/milestones/{milestone_id}"): Case(
        lambda w: {"project_id": str(w.project_id), "milestone_id": str(w.milestone_id)},
        body=lambda w: {"done": True},
        cross_tenant_status=404,
    ),
    ("POST", "/api/v1/projects/{project_id}/risks"): Case(
        _project,
        body=lambda w: {"title": "Budget overrun", "owner_id": str(w.owner_membership_id)},
        cross_tenant_status=404,
    ),
    ("PATCH", "/api/v1/projects/{project_id}/risks/{risk_id}"): Case(
        lambda w: {"project_id": str(w.project_id), "risk_id": str(w.risk_id)},
        body=lambda w: {"mitigation": "Review early"},
        cross_tenant_status=404,
    ),
    ("GET", "/api/v1/delivery/people"): Case(),
    ("GET", "/api/v1/delivery/calendar"): Case(),
    # S1.6a time. The Owner keeps no timesheet (time "— / A"), so routes about one's own week have no control call.
    ("GET", "/api/v1/time/week"): Case(control=False),
    ("PUT", "/api/v1/time/entries"): Case(
        body=lambda w: {"task_id": str(w.task_id), "date": _today(), "minutes": 30}, control=False
    ),
    ("POST", "/api/v1/time/week/submit"): Case(
        body=lambda w: {"week_start": _today()}, headers=_version_0, control=False
    ),
    ("GET", "/api/v1/time/tasks/{task_id}"): Case(_task, cross_tenant_status=404),
    ("GET", "/api/v1/time/timer"): Case(control=False),
    ("POST", "/api/v1/time/timer"): Case(body=lambda w: {"task_id": str(w.task_id)}, control=False),
    ("POST", "/api/v1/time/timer/stop"): Case(body=lambda w: {"discard": True}, control=False),
    ("GET", "/api/v1/timesheets"): Case(),
    ("GET", "/api/v1/timesheets/{timesheet_id}"): Case(_timesheet, cross_tenant_status=404),
    ("POST", "/api/v1/timesheets/{timesheet_id}/recall"): Case(_timesheet, headers=_version_1, control=False),
    ("POST", "/api/v1/timesheets/{timesheet_id}/reopen"): Case(
        _timesheet,
        body=lambda w: {"reason": "Logged on the wrong project"},
        headers=_version_1,
        cross_tenant_status=404,
        control=False,
    ),
    # S1.6b schedule
    ("GET", "/api/v1/capacity"): Case(),
    ("GET", "/api/v1/bookings"): Case(),
    ("GET", "/api/v1/bookings/options"): Case(),
    ("POST", "/api/v1/bookings"): Case(
        body=lambda w: {
            "membership_id": str(w.member_membership_id),
            "project_id": str(w.project_id),
            "week_start": _today(),
            "minutes": 240,
        },
        cross_tenant_status=422,
    ),
    ("POST", "/api/v1/bookings/confirm"): Case(
        body=lambda w: {"opportunity_id": str(w.opportunity_id), "project_id": str(w.project_id)},
        cross_tenant_status=404,
        control=False,
    ),
    ("PATCH", "/api/v1/bookings/{booking_id}"): Case(
        _booking, body=lambda w: {"minutes": 300}, headers=_version_1, cross_tenant_status=404
    ),
    ("POST", "/api/v1/bookings/{booking_id}/split"): Case(
        _booking,
        body=lambda w: {"minutes": 60, "membership_id": str(w.owner_membership_id)},
        headers=_version_1,
        cross_tenant_status=404,
    ),
    ("DELETE", "/api/v1/bookings/{booking_id}"): Case(_booking, headers=_version_1, cross_tenant_status=404),
    ("GET", "/api/v1/finance/fx-rates"): Case(),
    ("POST", "/api/v1/finance/fx-rates"): Case(
        body=lambda w: {
            "currency": "USD",
            "base_currency": "EGP",
            "rate": "48.5",
            "date": "2026-11-01",
            "source": "CBE",
        }
    ),
    ("GET", "/api/v1/invoice-runs"): Case(),
    ("POST", "/api/v1/invoice-runs"): Case(
        body=lambda w: {"legal_entity_id": str(w.legal_entity_id), "through": _in_a_week()[:10]},
        cross_tenant_status=422,
    ),
    ("GET", "/api/v1/invoice-runs/{run_id}"): Case(
        lambda w: {"run_id": str(w.invoice_run_id)}, cross_tenant_status=404
    ),
    ("GET", "/api/v1/invoices"): Case(),
    ("POST", "/api/v1/invoices"): Case(body=lambda w: {"agreement_id": str(w.agreement_id)}, cross_tenant_status=422),
    ("GET", "/api/v1/invoices/settings"): Case(),
    ("PUT", "/api/v1/invoices/settings"): Case(body=lambda w: {"approval_threshold_minor": None}),
    ("GET", "/api/v1/invoices/{invoice_id}"): Case(_invoice, cross_tenant_status=404),
    ("PATCH", "/api/v1/invoices/{invoice_id}"): Case(
        _invoice, body=lambda w: {"payment_terms_days": 15}, headers=_version_2, cross_tenant_status=404
    ),
    ("POST", "/api/v1/invoices/{invoice_id}/void-draft"): Case(_invoice, headers=_version_2, cross_tenant_status=404),
    ("POST", "/api/v1/invoices/{invoice_id}/request-approval"): Case(
        _invoice,
        headers=_version_2,
        cross_tenant_status=404,
        control=False,  # no threshold: none is needed
    ),
    ("POST", "/api/v1/invoices/{invoice_id}/issue"): Case(
        _invoice, body=lambda w: {}, headers=_issue_headers, cross_tenant_status=404
    ),
    ("POST", "/api/v1/invoices/{invoice_id}/send"): Case(
        _invoice,
        body=lambda w: {"email": "ap@client.example"},
        headers=_version_2,
        cross_tenant_status=404,
        control=False,  # a draft is not sent
    ),
    ("GET", "/api/v1/invoices/{invoice_id}/pdf"): Case(_invoice, cross_tenant_status=404),
    ("POST", "/api/v1/invoices/{invoice_id}/credit-notes"): Case(
        lambda w: {"invoice_id": str(w.issued_invoice_id)},
        body=lambda w: {"reason": "Wrong client", "lines": [{"line_id": str(w.issued_line_id), "amount_minor": 100}]},
        headers=lambda w: {"If-Match": '"4"'},
        cross_tenant_status=404,
    ),
    ("GET", "/api/v1/credit-notes/{credit_note_id}/pdf"): Case(
        lambda w: {"credit_note_id": str(w.credit_note_id)}, cross_tenant_status=404
    ),
    ("GET", "/api/v1/finance/e-invoicing"): Case(),
    ("PUT", "/api/v1/finance/e-invoicing/{legal_entity_id}"): Case(
        lambda w: {"legal_entity_id": str(w.legal_entity_id)},
        body=lambda w: {"activity_code": "7310", "item_code": "EG-1", **_address(w)},
        cross_tenant_status=422,
    ),
    ("GET", "/api/v1/invoices/{invoice_id}/e-invoices"): Case(_invoice, cross_tenant_status=404),
    ("PUT", "/api/v1/invoices/{invoice_id}/client-tax-details"): Case(
        _invoice, body=lambda w: _address(w), cross_tenant_status=404
    ),
    ("GET", "/api/v1/e-invoices/{einvoice_id}/document"): Case(_einvoice, cross_tenant_status=404),
    ("POST", "/api/v1/e-invoices/{einvoice_id}/answer"): Case(
        _einvoice, body=lambda w: {"errors": "Unknown buyer"}, cross_tenant_status=404
    ),
    ("POST", "/api/v1/e-invoices/{einvoice_id}/retry"): Case(
        _einvoice,
        cross_tenant_status=404,
        control=False,  # it was not rejected
    ),
    ("GET", "/api/v1/analytics/profitability"): Case(),
    ("GET", "/api/v1/analytics/burn"): Case(),
    ("GET", "/api/v1/analytics/utilization"): Case(),
    ("GET", "/api/v1/home"): Case(),  # every member; the figures are filtered by permission (tests/test_home.py)
    # S1.11 AI (tests/test_ai.py): asking needs the assistant turned on, which these worlds are not
    ("GET", "/api/v1/ai/status"): Case(),
    ("GET", "/api/v1/ai/settings"): Case(),
    ("PUT", "/api/v1/ai/settings"): Case(body=lambda w: {"enabled": False, "provider": "local"}),
    ("GET", "/api/v1/ai/usage"): Case(),
    ("GET", "/api/v1/ai/conversations"): Case(),
    ("POST", "/api/v1/ai/conversations"): Case(body=lambda w: {"question": "What is late?"}, control=False),
    ("GET", "/api/v1/ai/conversations/{conversation_id}"): Case(params=_ai_conversation, cross_tenant_status=404),
    ("POST", "/api/v1/ai/conversations/{conversation_id}/messages"): Case(
        params=_ai_conversation, body=lambda w: {"question": "And now?"}, control=False
    ),
    ("DELETE", "/api/v1/ai/conversations/{conversation_id}"): Case(params=_ai_conversation, control=False),
    # confirming needs the assistant on (off in these worlds); dismissing works while it is off
    ("POST", "/api/v1/ai/proposals/{proposal_id}/confirm"): Case(params=_ai_proposal, control=False),
    ("POST", "/api/v1/ai/proposals/{proposal_id}/dismiss"): Case(params=_ai_proposal, control=False),
    ("POST", "/api/v1/ai/receipts/read"): Case(body=lambda w: {"file_id": str(w.file_id)}, control=False),
    ("GET", "/api/v1/automations"): Case(),
    ("GET", "/api/v1/subscription"): Case(),
    ("GET", "/api/v1/organization/exports"): Case(),
    ("POST", "/api/v1/organization/export"): Case(),
    # no export exists in these worlds: any id is not found, for B's Owner as for A's
    ("POST", "/api/v1/organization/exports/{export_id}/download"): Case(
        params=lambda w: {"export_id": str(uuid.uuid4())}, cross_tenant_status=404, control=False
    ),
    # the onboarding wizard (S1.12 part 4): a pack is applied once per organization, so after the first allowed caller
    # applied it to its own world, later calls are refused; finishing is refused while steps are open
    ("GET", "/api/v1/onboarding"): Case(),
    ("POST", "/api/v1/onboarding/pack"): Case(body=lambda w: {"pack": "social"}, control=False),
    ("PUT", "/api/v1/onboarding/steps/{step}"): Case(
        params=lambda w: {"step": "import"}, body=lambda w: {"mark": "skipped"}
    ),
    ("POST", "/api/v1/onboarding/finish"): Case(control=False),
    ("PUT", "/api/v1/automations/{key}"): Case(
        params=lambda w: {"key": "stale_deals"}, body=lambda w: {"enabled": True}
    ),
    ("GET", "/api/v1/expenses"): Case(),
    ("GET", "/api/v1/expenses/options"): Case(),
    ("POST", "/api/v1/expenses"): Case(body=_expense_body, cross_tenant_status=422),
    ("GET", "/api/v1/expenses/{expense_id}"): Case(_expense, cross_tenant_status=404),
    ("PUT", "/api/v1/expenses/{expense_id}"): Case(
        _expense, body=_expense_body, headers=_version_1, cross_tenant_status=404
    ),
    ("DELETE", "/api/v1/expenses/{expense_id}"): Case(_expense, headers=_version_1, cross_tenant_status=404),
    ("POST", "/api/v1/expenses/{expense_id}/submit"): Case(_expense, headers=_version_1, cross_tenant_status=404),
    ("POST", "/api/v1/expenses/{expense_id}/recall"): Case(
        _expense,
        headers=_version_1,
        cross_tenant_status=404,
        control=False,  # a draft
    ),
    ("GET", "/api/v1/receivables"): Case(),
    ("GET", "/api/v1/payments"): Case(),
    ("POST", "/api/v1/payments"): Case(
        body=lambda w: {
            "company_id": str(w.company_id),
            "currency": "EGP",
            "amount_minor": 100,
            "received_on": "2026-01-01",
            "reference": "TRX-2",
        },
        cross_tenant_status=422,
    ),
    ("GET", "/api/v1/payments/{payment_id}"): Case(_payment, cross_tenant_status=404),
    ("PUT", "/api/v1/payments/{payment_id}/allocations"): Case(
        _payment, body=lambda w: {"allocations": []}, headers=lambda w: {"If-Match": '"1"'}, cross_tenant_status=404
    ),
    ("POST", "/api/v1/payments/{payment_id}/cancel"): Case(
        _payment, body=lambda w: {"reason": "Returned"}, headers=lambda w: {"If-Match": '"1"'}, cross_tenant_status=404
    ),
    ("GET", "/api/v1/tasks"): Case(),
    ("GET", "/api/v1/tasks/board"): Case(),
    ("POST", "/api/v1/tasks"): Case(
        body=lambda w: {"project_id": str(w.project_id), "title": "Extra round"}, cross_tenant_status=404
    ),
    ("GET", "/api/v1/tasks/{task_id}"): Case(_task, cross_tenant_status=404),
    ("PATCH", "/api/v1/tasks/{task_id}"): Case(
        _task, body=lambda w: {"description": "Use the new palette"}, headers=_version_1, cross_tenant_status=404
    ),
    ("POST", "/api/v1/tasks/{task_id}/status"): Case(
        _task, body=lambda w: {"status": "in_progress"}, headers=_version_1, cross_tenant_status=404
    ),
    ("POST", "/api/v1/tasks/{task_id}/dependencies"): Case(
        _task, body=lambda w: {"depends_on": str(w.second_task_id)}, cross_tenant_status=404
    ),
    ("DELETE", "/api/v1/tasks/{task_id}/dependencies/{depends_on}"): Case(
        lambda w: {"task_id": str(w.task_id), "depends_on": str(w.second_task_id)}, cross_tenant_status=404
    ),
    ("GET", "/api/v1/deliverable-types"): Case(),
    ("POST", "/api/v1/deliverable-types"): Case(body=lambda w: {"name_en": "Video", "fields": []}),
    ("PUT", "/api/v1/deliverable-types/{type_id}"): Case(
        lambda w: {"type_id": str(w.deliverable_type_id)},
        body=lambda w: {"name_en": "Social post"},
        cross_tenant_status=404,
    ),
    # S1.9: the client's approval of deliverables, and the portal
    ("GET", "/api/v1/deliverables/{deliverable_id}/client"): Case(_deliverable, cross_tenant_status=404),
    ("POST", "/api/v1/deliverables/{deliverable_id}/client-reviews"): Case(
        lambda w: {"deliverable_id": str(w.ready_deliverable_id)}, body=lambda w: {"number": 1}, cross_tenant_status=404
    ),
    ("POST", "/api/v1/deliverables/{deliverable_id}/client-reviews/withdraw"): Case(
        lambda w: {"deliverable_id": str(w.shared_deliverable_id)}, cross_tenant_status=404
    ),
    ("POST", "/api/v1/deliverables/{deliverable_id}/comments"): Case(
        _deliverable, body=lambda w: {"body": "Check the logo"}, cross_tenant_status=404
    ),
    ("PUT", "/api/v1/me/locale"): Case(body=lambda w: {"locale": "ar"}),
    ("GET", "/api/v1/portal-brand"): Case(),
    ("PUT", "/api/v1/portal-brand"): Case(body=lambda w: {"accent": "#336699"}),
    ("GET", "/api/v1/companies/{company_id}/portal-users"): Case(_company, cross_tenant_status=404),
    ("POST", "/api/v1/companies/{company_id}/portal-users"): Case(
        _company, body=lambda w: {"email": f"{uuid.uuid4().hex}@example.test"}, cross_tenant_status=404
    ),
    ("DELETE", "/api/v1/companies/{company_id}/portal-users/{user_id}"): Case(_portal_user, cross_tenant_status=404),
    ("GET", "/api/v1/portal/home"): _portal(),
    ("GET", "/api/v1/portal/logo"): _portal(),
    ("GET", "/api/v1/portal/approvals"): _portal(),
    ("GET", "/api/v1/portal/approvals/{kind}/{item_id}"): _portal(
        params=lambda w: {"kind": "deliverable", **_review(w)}, cross_tenant_status=404
    ),
    ("POST", "/api/v1/portal/approvals/{kind}/{item_id}/decide"): _portal(
        params=lambda w: {"kind": "deliverable", **_review(w)},
        body=lambda w: {"version": 1, "approve": True},
        cross_tenant_status=404,
    ),
    ("POST", "/api/v1/portal/approvals/deliverable/{item_id}/comments"): _portal(
        params=_review, body=lambda w: {"comment": "Looks good"}, cross_tenant_status=404
    ),
    ("GET", "/api/v1/portal/approvals/deliverable/{item_id}/file"): _portal(params=_review, cross_tenant_status=404),
    ("GET", "/api/v1/portal/documents/{kind}/{item_id}/pdf"): _portal(
        params=lambda w: {"kind": "proposal", "item_id": str(w.sent_proposal_id)}, cross_tenant_status=404
    ),
    ("GET", "/api/v1/portal/invoices"): _portal(),
    ("GET", "/api/v1/portal/statements"): _portal(),
    ("GET", "/api/v1/portal/invoices/{invoice_id}/pdf"): _portal(
        params=lambda w: {"invoice_id": str(w.issued_invoice_id)}, cross_tenant_status=404
    ),
    ("GET", "/api/v1/deliverables"): Case(),
    ("POST", "/api/v1/projects/{project_id}/deliverables"): Case(
        _project,
        body=lambda w: {
            "deliverable_type_id": str(w.deliverable_type_id),
            "title": "Story",
            "values": {"caption": "x"},
        },
        cross_tenant_status=404,
    ),
    ("GET", "/api/v1/deliverables/{deliverable_id}"): Case(_deliverable, cross_tenant_status=404),
    ("PATCH", "/api/v1/deliverables/{deliverable_id}"): Case(
        _deliverable, body=lambda w: {"title": "Hero post, final"}, headers=_version_1, cross_tenant_status=404
    ),
    ("POST", "/api/v1/deliverables/{deliverable_id}/submit"): Case(
        _deliverable,
        body=lambda w: {"link": "https://assets.example.test/hero"},
        headers=_version_1,
        cross_tenant_status=404,
    ),
    ("GET", "/api/v1/campaigns"): Case(),
    ("POST", "/api/v1/campaigns"): Case(
        body=lambda w: {
            "company_id": str(w.client_id),
            "name": "Summer",
            "start_date": "2027-06-01",
            "end_date": "2027-07-01",
        },
        cross_tenant_status=404,
    ),
    ("PATCH", "/api/v1/campaigns/{campaign_id}"): Case(
        lambda w: {"campaign_id": str(w.campaign_id)},
        body=lambda w: {"objective": "Awareness"},
        headers=_version_1,
        cross_tenant_status=404,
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
