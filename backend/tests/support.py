"""Shared test helpers (TEST_STRATEGY §3): identities, two-tenant worlds, signed-in clients and raw role connections."""

import copy
import hashlib
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Literal

import psycopg
from allauth.account.models import EmailAddress
from allauth.mfa.totp.internal.auth import TOTP, generate_totp_secret
from django.conf import settings
from django.db import connections
from django.http import HttpRequest
from django.test import Client
from psycopg import sql

from contexts.crm.application import activities as crm_activities
from contexts.crm.application import companies, contacts
from contexts.crm.application import leads as crm_leads
from contexts.crm.application import opportunities as crm_opportunities
from contexts.crm.application import settings as crm_settings
from contexts.files.models import File
from contexts.iam import session as ns_session
from contexts.iam.catalogue import ROLES
from contexts.iam.models import Identity, Membership, MembershipRole, RoleTemplate
from contexts.iam.policy import load_actor
from contexts.iam.services import bootstrap_organization, grant_role, invite
from contexts.notifications.models import Notification
from contexts.org.application import commands as org_commands
from kernel.tenancy import tenant_context
from tests.isolation_app.models import Gadget, Widget

PASSWORD = "Nile-sunrise-2027!"
BREACHED_PASSWORD = "Pyramids-breached-1"  # what the fake range API reports as breached

# Children first, so composite and organization foreign keys never block cleanup.
TENANT_TABLES_DELETE_ORDER = (
    "migration_externalid",
    "migration_heldrecord",
    "migration_legacyimport",
    "onboarding_onboarding",
    "lifecycle_export",
    "automations_switch",
    "subscription_subscription",
    "ai_toolcalllog",
    "ai_proposal",
    "ai_turn",
    "ai_conversation",
    "ai_usage",
    "ai_aisettings",
    "analytics_projectmonth",
    "analytics_agreementmonth",
    "analytics_personweek",
    "analytics_burn",
    "analytics_refresh",
    "portal_portaluser",
    "portal_portalbrand",
    "billing_einvoice",
    "billing_einvoiceprofile",
    "billing_clienttaxaddress",
    "billing_creditdocument",
    "billing_creditline",
    "billing_creditnote",
    "billing_allocation",
    "billing_payment",
    "billing_invoicedocument",
    "billing_invoiceline",
    "billing_invoice",
    "billing_invoicerun",
    "billing_billingsettings",
    "expenses_expense",
    "resourcing_booking",
    "resourcing_runningtimer",
    "resourcing_timeentry",
    "resourcing_timesheet",
    "delivery_campaign",
    "delivery_deliverablecomment",
    "delivery_clientreview",
    "delivery_deliverableversion",
    "delivery_deliverable",
    "delivery_deliverabletype",
    "delivery_taskdependency",
    "delivery_taskskill",
    "delivery_task",
    "delivery_risk",
    "delivery_milestone",
    "delivery_phase",
    "delivery_budgetline",
    "delivery_projectmember",
    "delivery_project",
    "delivery_projecttemplate",
    "approvals_approvalstep",
    "approvals_approvalrequest",
    "approvals_approvalpolicy",
    "people_leaveledgerentry",
    "people_leaverequest",
    "people_leavepolicy",
    "people_leavetype",
    "people_compensation",
    "people_profileskill",
    "people_employeeprofile",
    "people_positionskill",
    "people_position",
    "people_seniority",
    "people_skill",
    "people_holiday",
    "people_workweekpolicy",
    "commercial_billingitem",
    "commercial_agreementline",
    "commercial_changeorderline",
    "commercial_agreementversion",  # after unlinking version.change_order (see committed_orgs)
    "commercial_changeorder",
    "commercial_agreement",
    "commercial_acceptancetoken",
    "commercial_proposalline",
    "commercial_proposal",
    "commercial_ratecardline",
    "commercial_ratecard",
    "commercial_costrate",
    "commercial_serviceeffort",
    "commercial_service",
    "commercial_jobrole",
    "commercial_commercialsettings",
    "finance_numbersequence",
    "finance_fxrate",
    "finance_taxrate",
    "finance_taxcode",
    "finance_legalentity",
    "crm_salestarget",
    "crm_activity",
    "crm_lead",  # after unlinking opportunity.lead (see committed_orgs): leads and opportunities reference each other
    "crm_opportunity",
    "crm_customfielddefinition",
    "crm_contact",
    "crm_company",
    "crm_stage",
    "crm_pipeline",
    "crm_leadsource",
    "org_unitleadership",
    "org_unitmembership",
    "org_orgunit",
    "notifications_notification",
    "files_file",
    "kernel_processedevent",
    "isolation_app_gadget",
    "isolation_app_widget",
    "kernel_outboxevent",
    "kernel_idempotencykey",
    "kernel_auditevent",
    "iam_supportaccess",
    "iam_privilegedgrantrequest",
    "iam_invitation",
    "iam_membershipclassgrant",
    "iam_membershiprole",
    "iam_roletemplategrant",
    "iam_roletemplate",
    "iam_membership",
)


def fake_pwned_range(prefix: str) -> str:
    """Stand-in for the Have I Been Pwned range API: knows exactly one breached password."""
    digest = hashlib.sha1(BREACHED_PASSWORD.encode(), usedforsecurity=False).hexdigest().upper()
    lines = [f"{'0' * 35}:0"]
    if digest.startswith(prefix):
        lines.append(f"{digest[5:]}:4821")
    return "\r\n".join(lines)


def header_resolver(request: HttpRequest) -> uuid.UUID | None:
    """Used only by the kernel middleware unit test, to exercise the kernel without the identity module."""
    value = request.headers.get("X-Test-Org")
    return uuid.UUID(value) if value else None


def make_identity(email: str | None = None, *, mfa: bool = True, password: str = PASSWORD) -> Identity:
    email = email or f"user-{uuid.uuid4().hex[:12]}@example.test"
    identity = Identity.objects.create_user(email, password)
    EmailAddress.objects.create(user=identity, email=identity.email, verified=True, primary=True)
    if mfa:
        TOTP.activate(identity, generate_totp_secret())
    return identity


def add_member(organization_id: uuid.UUID, role: str | None, *, mfa: bool = True) -> tuple[Identity, uuid.UUID]:
    identity = make_identity(mfa=mfa)
    with tenant_context(organization_id):
        member_type = ROLES[role].member_type if role else "staff"
        membership = Membership.objects.create(identity=identity, type=member_type)
        if role:
            MembershipRole.objects.create(membership=membership, template=RoleTemplate.objects.get(key=role))
    return identity, membership.id


@dataclass
class World:
    """One tenant's mirrored data set: two Owners, a team member, records, an invitation, a pending grant."""

    organization_id: uuid.UUID
    owner: Identity
    owner_membership_id: uuid.UUID
    co_owner_membership_id: uuid.UUID
    member: Identity
    member_membership_id: uuid.UUID
    widget_id: uuid.UUID
    gadget_id: uuid.UUID
    spare_widget_id: uuid.UUID  # unreferenced, so it can be deleted
    invitation_token: str
    pending_grant_id: uuid.UUID
    file_id: uuid.UUID
    notification_id: uuid.UUID
    company_id: uuid.UUID
    contact_id: uuid.UUID
    crm_secrets: tuple[str, ...]  # distinctive CRM values the isolation suite must never see in another tenant
    sales_unit_id: uuid.UUID  # a Sales department
    team_unit_id: uuid.UUID  # a team in it; the team member is placed there and the co-owner leads it
    leadership_id: uuid.UUID
    lead_id: uuid.UUID
    opportunity_id: uuid.UUID
    activity_id: uuid.UUID
    pipeline_id: uuid.UUID
    won_stage_id: uuid.UUID
    source_id: uuid.UUID
    field_id: uuid.UUID
    # S1.4 commercial: a legal entity with VAT, a priced service, a draft proposal, an approved agreement (from a
    # second, won opportunity) and a draft change order on it
    legal_entity_id: uuid.UUID
    tax_code_id: uuid.UUID
    job_role_id: uuid.UUID
    service_id: uuid.UUID
    rate_card_id: uuid.UUID
    proposal_id: uuid.UUID
    agreement_id: uuid.UUID
    change_order_id: uuid.UUID
    # S1.1 people: taxonomy and future-dated calendar entries (past ones are immutable)
    skill_id: uuid.UUID
    position_id: uuid.UUID
    seniority_id: uuid.UUID
    work_week_id: uuid.UUID
    holiday_id: uuid.UUID
    # S1.2 leave and approvals: the annual type, and a pending request of the team member (team lead approves)
    leave_type_id: uuid.UUID
    leave_request_id: uuid.UUID
    leave_approval_id: uuid.UUID
    # S1.5a delivery: a billable project on the approved agreement (from a template, the owner manages it, the team
    # member works on it), two tasks (the first assigned to the member), a risk, a deliverable and a campaign
    client_id: uuid.UUID
    project_template_id: uuid.UUID
    deliverable_type_id: uuid.UUID
    project_id: uuid.UUID
    milestone_id: uuid.UUID
    risk_id: uuid.UUID
    task_id: uuid.UUID
    second_task_id: uuid.UUID
    deliverable_id: uuid.UUID
    campaign_id: uuid.UUID
    # S1.6a time: the project manager (the Owner) logged 90 minutes today for the team member on their task, so
    # the member's week exists (open)
    timesheet_id: uuid.UUID
    # S1.6b schedule: eight hours of the team member on the project, two weeks ahead
    booking_id: uuid.UUID
    # S1.7a billing: an invoice run up to today (nothing is due yet) and a draft with one manual line
    invoice_run_id: uuid.UUID
    invoice_id: uuid.UUID
    # S1.7b: another invoice of 114.00, issued, with 14.00 credited and 50.00 paid
    issued_invoice_id: uuid.UUID
    issued_line_id: uuid.UUID
    credit_note_id: uuid.UUID
    einvoice_id: uuid.UUID
    payment_id: uuid.UUID
    # S1.7c: the Owner's draft expense of 120.00 on the client project, to be paid back by the client
    expense_id: uuid.UUID
    # S1.9 portal: two deliverables approved internally, the first waiting for the client with a file and a comment;
    # a sent proposal; the issued invoice was sent; and someone invited at the client
    shared_deliverable_id: uuid.UUID
    ready_deliverable_id: uuid.UUID
    client_review_id: uuid.UUID
    sent_proposal_id: uuid.UUID
    portal_user_id: uuid.UUID
    # S1.11 AI: a conversation of the Owner, with one answered question and a proposal (part 2) waiting
    ai_conversation_id: uuid.UUID
    ai_proposal_id: uuid.UUID
    extra: dict[str, Any] = field(default_factory=dict)


def build_world(name: str) -> World:
    owner = make_identity()
    organization, owner_membership = bootstrap_organization(name, owner)
    org = organization.id
    _, co_owner_id = add_member(org, "owner")
    member, member_id = add_member(org, "team_member")
    with tenant_context(org):
        actor = load_actor(owner_membership, mfa_enabled=True)
        widget = Widget.objects.create(name=f"{name} widget", owner_membership_id=owner_membership.id)
        gadget = Gadget.objects.create(widget=widget, label=f"{name} gadget")
        spare = Widget.objects.create(name=f"{name} spare widget", owner_membership_id=owner_membership.id)
        _, token = invite(actor, f"invitee-{uuid.uuid4().hex[:8]}@example.test", ["team_member"], "staff")
        pending = grant_role(actor, member_id, "finance_manager", stepped_up=True)
        file = File(
            context="personal",
            original_name=f"{name} brief.pdf",
            extension="pdf",
            declared_type="application/pdf",
            detected_type="application/pdf",
            max_bytes=1000,
            size_bytes=900,
            storage_key=f"org/{org}/personal/{uuid.uuid4()}",
            status=File.Status.AVAILABLE,
            uploaded_by_id=owner_membership.id,
        )
        file.save(force_insert=True)
        note = Notification(
            recipient_id=owner_membership.id, kind="iam.privileged_grant_requested", params={}, event_id=uuid.uuid4()
        )
        note.save(force_insert=True)
        marker = uuid.uuid4().hex[:10]
        company = companies.create_company(
            actor,
            {"name_en": f"Nile Foods {marker}", "name_ar": f"النيل للأغذية {marker}", "website": f"{marker}.example"},
        )
        contact = contacts.create_contact(
            actor, company.id, {"name": f"Salma {marker}", "email": f"salma-{marker}@{marker}.example"}
        )
        sales = org_commands.create_unit(
            actor, kind="department", name_en=f"Sales {marker}", name_ar="", parent_id=None, function="sales"
        )
        team = org_commands.create_unit(actor, kind="team", name_en=f"Team {marker}", name_ar="", parent_id=sales.id)
        org_commands.place_member(actor, team.id, member_id, "follow")
        leadership = org_commands.appoint_leader(actor, team.id, co_owner_id)
        pipelines = crm_settings.list_pipelines()
        pipeline = pipelines[0]
        won = next(st for st in pipeline.stages if st.outcome == "won")
        source = crm_settings.list_sources()[0]
        field = crm_settings.save_field(
            actor, None, {"entity": "leads", "key": f"budget_{marker}", "kind": "number", "label_en": "Budget"}
        )
        lead = crm_leads.create_lead(
            actor,
            {"name": f"Lead {marker}", "company_name": f"Prospect {marker}", "email": f"lead-{marker}@{marker}.example",
             "currency": "EGP", "value_minor": 100_000},
            source_id=source.id,
        )  # fmt: skip
        opportunity = crm_opportunities.create_opportunity(
            actor, {"name": f"Deal {marker}", "currency": "EGP", "value_minor": 500_000}, company_id=company.id
        )
        activity = crm_activities.create_activity(
            actor, {"kind": "call", "subject": f"Call {marker}"}, links={"company_id": company.id}
        )
        commercial = _commercial(actor, co_owner_id, marker)
        people = _people(actor, marker)
        people |= _leave(member_id)
        delivery = _delivery(actor, member_id, commercial, marker)
        delivery |= _time(actor, delivery["task_id"])
        delivery |= _booking(actor, delivery["project_id"], member_id)
        delivery |= _billing(actor, commercial)
        delivery |= _expense(actor, delivery["project_id"])
        delivery |= _portal(actor, delivery, commercial["client_id"], file.id)
        delivery |= _ai(owner_membership.id, marker)
    assert pending.request_id is not None
    return World(
        org,
        owner,
        owner_membership.id,
        co_owner_id,
        member,
        member_id,
        widget.id,
        gadget.id,
        spare.id,
        token,
        pending.request_id,
        file.id,
        note.id,
        company.id,
        contact.id,
        (f"Nile Foods {marker}", f"النيل للأغذية {marker}", contact.email, f"{marker}.example", f"Team {marker}"),
        sales.id,
        team.id,
        leadership.id,
        lead.id,
        opportunity.id,
        activity.id,
        pipeline.id,
        won.id,
        source.id,
        field.id,
        **commercial,
        **people,
        **delivery,
    )


def next_working_days(count: int, after_days: int = 7) -> tuple[Any, Any]:
    """`count` consecutive Sunday-to-Thursday days starting at least `after_days` from today (no holidays)."""
    from datetime import timedelta

    from kernel import clock

    day = clock.now().date() + timedelta(days=after_days)
    while day.weekday() != 6:  # Sunday
        day += timedelta(days=1)
    return day, day + timedelta(days=count - 1)


def _leave(member_id: uuid.UUID) -> dict[str, Any]:
    from contexts.approvals.application import engine
    from contexts.people.application import leave

    member = load_actor(Membership.objects.get(id=member_id), mfa_enabled=True)
    annual = next(t for t in leave.list_types() if t.code == "annual")
    start, end = next_working_days(2)
    request_id = leave.request_leave(member, {"leave_type_id": str(annual.id), "start_date": start.isoformat(),
                                              "end_date": end.isoformat(), "units": "2"})  # fmt: skip
    approval = engine.history(leave.REQUEST_TYPE, request_id)[0]
    return {"leave_type_id": annual.id, "leave_request_id": request_id, "leave_approval_id": approval.id}


def _people(actor: Any, marker: str) -> dict[str, Any]:
    from datetime import timedelta

    from contexts.people.application import calendar, taxonomy
    from kernel import clock

    skill = taxonomy.save_skill(actor, None, {"name_en": f"Motion design {marker}", "category": "Design"})
    position = taxonomy.save_position(
        actor, None, {"name_en": f"Designer {marker}", "required_skill_ids": [str(skill.id)]}
    )
    seniority = taxonomy.save_seniority(actor, None, {"name_en": f"Senior {marker}", "rank": 3})
    later = clock.now().date() + timedelta(days=400)
    week = calendar.add_work_week(
        actor, {"valid_from": later.isoformat(), "days": [6, 0, 1, 2], "minutes_per_day": 480}
    )
    holiday = calendar.add_holiday(actor, {"date": (later + timedelta(days=10)).isoformat(), "name_en": "Founders day"})
    return {"skill_id": skill.id, "position_id": position.id, "seniority_id": seniority.id, "work_week_id": week.id,
            "holiday_id": holiday.id}  # fmt: skip


def _delivery(actor: Any, member_id: uuid.UUID, commercial: dict[str, Any], marker: str) -> dict[str, Any]:
    from datetime import timedelta

    from contexts.delivery.application import campaigns, deliverables, projects, tasks
    from kernel import clock

    role = str(commercial["job_role_id"])
    template = projects.save_template(
        actor, None,
        {"name_en": f"Launch {marker}", "phases": [{"name_en": "Plan", "tasks": [
            {"title_en": "Kickoff", "offset_days": 0, "duration_days": 2, "estimate_minutes": 120, "job_role_id": role},
        ]}], "milestones": [{"title_en": "Go live", "offset_days": 20}]},
    )  # fmt: skip
    dtype = deliverables.save_type(
        actor, None, {"name_en": f"Social post {marker}",
                      "fields": [{"key": "caption", "label_en": "Caption", "kind": "text", "required": True}]},
    )  # fmt: skip
    today = clock.now().date()
    project = projects.create_project(
        actor, {"name": f"Launch {marker}", "company_id": str(commercial["client_id"]),
                "agreement_id": str(commercial["agreement_id"]), "template_id": str(template.id),
                "start_date": today.isoformat()},
    )  # fmt: skip
    projects.add_member(actor, project.id, member_id, "Designer")
    task = tasks.create_task(
        actor, {"project_id": str(project.id), "title": f"Hero visual {marker}", "assignee_id": str(member_id),
                "estimate_minutes": 240, "job_role_id": role},
    )  # fmt: skip
    second = tasks.create_task(actor, {"project_id": str(project.id), "title": f"Copy review {marker}"})
    view = projects.save_risk(actor, project.id, None, {"title": "Late assets", "severity": "high",
                                                        "owner_id": str(project.manager_id)})  # fmt: skip
    deliverable = deliverables.create_deliverable(
        actor, project.id, {"deliverable_type_id": str(dtype.id), "title": f"Hero post {marker}",
                            "task_id": str(task.id), "contributor_id": str(member_id), "values": {"caption": "Hi"}},
    )  # fmt: skip
    campaign = campaigns.create_campaign(
        actor, {"company_id": str(commercial["client_id"]), "project_id": str(project.id), "name": f"Eid {marker}",
                "channels": ["meta"], "start_date": today.isoformat(),
                "end_date": (today + timedelta(days=30)).isoformat()},
    )  # fmt: skip
    return {
        "project_template_id": template.id, "deliverable_type_id": dtype.id, "project_id": project.id,
        "milestone_id": view.milestones[0].id, "risk_id": view.risks[0].id, "task_id": task.id,
        "second_task_id": second.id, "deliverable_id": deliverable.id, "campaign_id": campaign.id,
    }  # fmt: skip


def _time(actor: Any, task_id: uuid.UUID) -> dict[str, Any]:
    from contexts.resourcing.application import time
    from kernel import clock

    week = time.log_time(actor, task_id=task_id, day=clock.now().date(), minutes=90, note="Moodboard")
    assert week.id is not None
    return {"timesheet_id": week.id}


def _billing(actor: Any, commercial: dict[str, Any]) -> dict[str, Any]:
    from contexts.billing.application import credits, invoices, payments, runs
    from contexts.billing.models import EInvoice
    from kernel import clock

    run = runs.start(actor, legal_entity_id=commercial["legal_entity_id"], through=clock.now().date(), kinds=[],
                     company_ids=[])  # fmt: skip
    line = {"description_en": "Courier", "reason": "Delivery", "quantity": "1", "unit_price_minor": 10_000,
            "tax_code_id": commercial["tax_code_id"]}  # fmt: skip
    draft, other = (invoices.create(actor, commercial["agreement_id"]) for _ in range(2))
    for view in (draft, other):
        invoices.update(actor, view.id, {"lines": [line]}, lock=view.version)
    issued = invoices.issue(actor, other.id, day=None, lock=2)
    part = {"line_id": issued.lines[0].id, "amount_minor": 1_400}
    issued = credits.credit(actor, other.id, reason="Agreed", lines=[part], bill_again=False, day=None, lock=3)
    paid = payments.record(actor, {
        "company_id": issued.company_id, "currency": "EGP", "amount_minor": 5_000, "received_on": clock.now().date(),
        "method": "transfer", "reference": "TRX-1",
        "allocations": [{"invoice_id": other.id, "amount_minor": 5_000}],
    })  # fmt: skip
    einvoice = EInvoice.objects.create(invoice_id=other.id, document={"internalID": issued.number})
    return {"einvoice_id": einvoice.id, "invoice_run_id": run.id, "invoice_id": draft.id, "issued_invoice_id": other.id,
            "issued_line_id": issued.lines[0].id,
            "credit_note_id": issued.credit_notes[0].id, "payment_id": paid.id}  # fmt: skip


def _expense(actor: Any, project_id: uuid.UUID) -> dict[str, Any]:
    from contexts.expenses.application import expenses
    from kernel import clock

    spent = {"category": "production", "description": "Props", "spent_on": clock.now().date(), "currency": "EGP",
             "amount_minor": 12_000, "project_id": project_id, "rebill": True,
             "no_receipt_reason": "Street market"}  # fmt: skip
    return {"expense_id": expenses.create(actor, spent).id}


def _portal(actor: Any, made: dict[str, Any], client_id: uuid.UUID, file_id: uuid.UUID) -> dict[str, Any]:
    from contexts.billing.models import Invoice
    from contexts.commercial.application import proposals
    from contexts.commercial.models import Proposal
    from contexts.delivery.application import client_reviews, deliverables
    from contexts.delivery.models import Deliverable, DeliverableVersion
    from contexts.portal.application import access
    from contexts.portal.infrastructure.models import PortalBrand
    from kernel import clock

    ids = [
        deliverables.create_deliverable(
            actor, made["project_id"], {"deliverable_type_id": str(made["deliverable_type_id"]), "title": title},
        ).id for title in ("Reel", "Story")
    ]  # fmt: skip
    Deliverable.objects.filter(id__in=ids).update(status="approved")
    DeliverableVersion.objects.filter(deliverable_id__in=ids).update(file_id=file_id)
    side = client_reviews.request_review(actor, ids[0], {"number": 1, "message": "Please check the colours"})
    client_reviews.comment(actor, ids[0], "Visible to the client", client_visible=True)
    client_reviews.comment(actor, ids[0], "Margin is thin on this one")
    deal = crm_opportunities.create_opportunity(
        actor, {"name": "Next campaign", "currency": "EGP", "value_minor": 100_000}, company_id=client_id
    )
    proposal = proposals.create_proposal(actor, deal.id)
    Proposal.objects.filter(id=proposal.id).update(status="sent", sent_at=clock.now())
    Invoice.objects.filter(id=made["issued_invoice_id"]).update(sent_at=clock.now())
    PortalBrand(logo_id=file_id, accent="#ff8800").save(force_insert=True)
    users = access.invite(actor, client_id, f"client-{uuid.uuid4().hex[:8]}@example.test")
    return {"shared_deliverable_id": ids[0], "ready_deliverable_id": ids[1], "client_review_id": side.reviews[0].id,
            "sent_proposal_id": proposal.id, "portal_user_id": users[0].id}  # fmt: skip


def _ai(owner_id: uuid.UUID, marker: str) -> dict[str, Any]:
    from contexts.ai.models import Conversation, Proposal, Turn, Usage

    conversation = Conversation.objects.create(membership_id=owner_id, title=f"Margins of {marker}")
    turn = Turn.objects.create(conversation=conversation, question=f"Margins of {marker}?", outcome="answered",
                        answer={"facts": [{"text": f"Fact {marker}", "sources": ["S1"]}]}, provider="local",
                        model="scripted", sources={"S1": {"tool": "profitability", "link": "/insights"}})  # fmt: skip
    Usage.objects.create(membership_id=owner_id, provider="local", model="scripted", calls=2, outcome="answered")
    proposal = Proposal.objects.create(
        turn=turn, membership_id=owner_id, tool="change_task", subject=f"Task {marker}",
        arguments={"task_id": str(uuid.uuid4()), "assignee_id": "", "priority": "high", "due_date": ""},
        changes=[{"field": "priority", "kind": "priority", "before": "medium", "after": "high"}], lock=1,
    )  # fmt: skip
    return {"ai_conversation_id": conversation.id, "ai_proposal_id": proposal.id}


def join_client(organization_id: uuid.UUID, company_id: uuid.UUID, membership_id: uuid.UUID) -> None:
    """What accepting a portal invitation leaves: the membership belongs to that client."""
    from contexts.iam.models import Invitation
    from contexts.portal.models import PortalUser
    from kernel import clock

    with tenant_context(organization_id):
        owner = Membership.objects.filter(roles__template__key="owner").earliest("id")
        invitation = Invitation.objects.create(
            email=f"{membership_id}@example.test", member_type="client", role_keys=["client_user"], invited_by=owner,
            token_hash=uuid.uuid4().hex, expires_at=clock.now(), accepted_at=clock.now(), membership_id=membership_id,
        )  # fmt: skip
        PortalUser(company_id=company_id, invitation=invitation).save(force_insert=True)


def _booking(actor: Any, project_id: uuid.UUID, member_id: uuid.UUID) -> dict[str, Any]:
    from datetime import timedelta

    from contexts.resourcing.application import bookings
    from kernel import clock

    plan = {"membership_id": member_id, "project_id": project_id, "confidence": "confirmed", "minutes": 480}
    rows = bookings.create(actor, plan, day=clock.now().date() + timedelta(days=14))
    return {"booking_id": rows[0].id}


def _commercial(actor: Any, approver_id: uuid.UUID, marker: str) -> dict[str, Any]:
    """Commercial records for one world, created through the use cases (inside the tenant context). They use their
    own client, because converting an opportunity makes its company a client (a new company version)."""
    from contexts.commercial.application import agreements, catalogue, proposals
    from contexts.finance.application import setup as finance

    entity = finance.save_entity(
        actor,
        None,
        {
            "name_en": f"Nile Agency {marker}",
            "country": "EG",
            "base_currency": "EGP",
            "prefix": "NA",
            "tax_registration": "100-200-300",
        },
    )
    vat = finance.save_tax_code(
        actor, None, {"legal_entity_id": str(entity.id), "code": "VAT", "name_en": "VAT 14%",
                      "rates": [{"rate_bp": 1400, "valid_from": "2020-01-01"}]},
    )  # fmt: skip
    company_id = companies.create_company(actor, {"name_en": f"Delta Retail {marker}"}).id
    role = catalogue.save_job_role(actor, None, {"name_en": f"Designer {marker}"})
    service = catalogue.save_service(
        actor, None, {"name_en": f"Design {marker}", "unit": "hour",
                      "effort": [{"job_role_id": str(role.id), "minutes_per_unit": 60}]},
    )  # fmt: skip
    card = catalogue.save_rate_card(
        actor, None, {"currency": "EGP", "valid_from": "2020-01-01", "valid_to": "2099-12-31",
                      "lines": [{"service_id": str(service.id), "price_minor": 150_000}]},
    )  # fmt: skip
    proposal_deal = crm_opportunities.create_opportunity(
        actor, {"name": f"Proposal deal {marker}", "currency": "EGP", "value_minor": 300_000}, company_id=company_id
    )
    proposal = proposals.create_proposal(actor, proposal_deal.id)
    deal = crm_opportunities.create_opportunity(
        actor, {"name": f"Retainer deal {marker}", "currency": "EGP", "value_minor": 900_000}, company_id=company_id
    )
    agreement = agreements.from_opportunity(actor, deal.id, kind="fixed", confirm_won=True)
    agreement = agreements.update_draft(
        actor, agreement.id,
        {"lines": [{"service_id": str(service.id), "quantity": "10", "tax_code_id": str(vat.id)}],
         "billing": [{"due_date": "2027-01-31", "description": "Full fee", "amount_minor": 1_710_000}]},
        lock=agreement.lock,
    )  # fmt: skip
    agreement = agreements.submit(actor, agreement.id, lock=agreement.lock)
    approver = load_actor(Membership.objects.get(id=approver_id), mfa_enabled=True)
    agreement = agreements.review(approver, agreement.id, decision="approve", comment="", lock=agreement.lock)
    change = agreements.create_change_order(actor, agreement.id, title=f"Extra hours {marker}", reason="Scope")
    return {
        "legal_entity_id": entity.id, "tax_code_id": vat.id, "job_role_id": role.id, "service_id": service.id,
        "rate_card_id": card.id, "proposal_id": proposal.id, "agreement_id": agreement.id,
        "change_order_id": change.id, "client_id": company_id,
    }  # fmt: skip


def sign_in(
    client: Client,
    identity: Identity,
    membership_id: uuid.UUID | None = None,
    organization_id: uuid.UUID | None = None,
    *,
    authenticated_ago: float = 0,
) -> Client:
    """Signed-in session as after a real login (allauth's authentication record included), bound to a membership."""
    client.force_login(identity, backend=settings.AUTHENTICATION_BACKENDS[0])
    store = client.session
    at = time.time() - authenticated_ago
    store["account_authentication_methods"] = [{"method": "password", "at": at, "email": identity.email}]
    store["account_authentication_methods_user"] = str(identity.pk)
    store[ns_session.STARTED] = at
    store[ns_session.LAST_SEEN] = time.time()
    if membership_id is not None and organization_id is not None:
        with tenant_context(organization_id):
            version = Membership.objects.values_list("authz_version", flat=True).get(id=membership_id)
        store[ns_session.MEMBERSHIP] = str(membership_id)
        store[ns_session.ORGANIZATION] = str(organization_id)
        store[ns_session.VERSION] = version
    store.save()
    return client


def sign_in_as(world: World, role: str, *, mfa: bool = True, authenticated_ago: float = 0) -> tuple[Client, uuid.UUID]:
    """A fresh client signed in to the world's organization with one role ("owner" reuses the world's Owner)."""
    if role == "owner":
        identity, membership_id = world.owner, world.owner_membership_id
    else:
        identity, membership_id = add_member(world.organization_id, role, mfa=mfa)
        if role == "client_user":
            join_client(world.organization_id, world.client_id, membership_id)
    client = sign_in(Client(), identity, membership_id, world.organization_id, authenticated_ago=authenticated_ago)
    return client, membership_id


def raw_connect(role: Literal["app", "owner"]) -> psycopg.Connection[tuple[object, ...]]:
    """A connection outside Django's test transaction, to the test database, as the given role."""
    test_db = connections["default"].settings_dict
    creds = connections["default"].settings_dict if role == "app" else settings.DATABASES["owner"]
    return psycopg.connect(
        host=test_db["HOST"],
        port=test_db["PORT"],
        dbname=test_db["NAME"],
        user=str(creds["USER"]),
        password=str(creds["PASSWORD"]),
    )


def insert_committed_org(cursor: psycopg.Cursor[tuple[object, ...]], name: str) -> uuid.UUID:
    org = uuid.uuid4()
    cursor.execute("INSERT INTO tenancy_organization (id, name, created_at) VALUES (%s, %s, now())", (org, name))
    return org


@contextmanager
def committed_orgs() -> Iterator[list[uuid.UUID]]:
    """Collects organization ids created with committed data; purges them (as owner) afterwards."""
    created: list[uuid.UUID] = []
    try:
        yield created
    finally:
        if created:
            with raw_connect("owner") as conn, conn.cursor() as cur:
                cur.execute("UPDATE crm_opportunity SET lead_id = NULL WHERE organization_id = ANY(%s)", (created,))
                cur.execute(
                    "UPDATE commercial_agreementversion SET change_order_id = NULL WHERE organization_id = ANY(%s)",
                    (created,),
                )
                for table in TENANT_TABLES_DELETE_ORDER:
                    statement = sql.SQL("DELETE FROM {} WHERE organization_id = ANY(%s)").format(sql.Identifier(table))
                    cur.execute(statement, (created,))
                cur.execute("DELETE FROM tenancy_organization WHERE id = ANY(%s)", (created,))


@contextmanager
def autocommit_owner_alias(alias: str = "owner_autocommit") -> Iterator[str]:
    """A Django alias for the owner role that is NOT wrapped in the test transaction (Django's TestCase also wraps
    mirror aliases), for code under test that must commit, e.g. the outbox relay. Pair with committed_orgs()."""
    from django.db.backends.postgresql.base import DatabaseWrapper

    settings_dict = copy.deepcopy(connections["owner"].settings_dict)
    settings_dict["TEST"] = {**settings_dict["TEST"], "MIRROR": None}
    connections[alias] = DatabaseWrapper(settings_dict, alias)
    try:
        yield alias
    finally:
        connections[alias].close()
        del connections[alias]


def problem_code(response: Any) -> str | None:
    """The Problem Details code of a response, or None for success bodies (objects or lists)."""
    if not response.content or not response["Content-Type"].startswith("application/problem+json"):
        return None
    code = response.json().get("code")
    return str(code) if code else None
