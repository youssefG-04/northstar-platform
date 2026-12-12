"""The legacy interchange format (docs/migration/MIGRATION_STRATEGY.md §3; format_version 1.0) and what the importer
does with each of its entities. Pure Python: reading files and the database happen elsewhere.

An interchange directory holds `manifest.json` (every file's SHA-256), `reconciliation.json` (the validator's 25
checks and its reconciliation), `entities/<entity>.ndjson`, `archive/<legacy table>.ndjson`, `external_ids.ndjson`,
`review.ndjson` and `rejects.ndjson`.
"""

import hashlib
import json
import re
import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

FORMAT_VERSION = "1.0"
CHECKS = 25  # N-24: the validator passes all 25 checks on the agency's copy

# Entities the importer reads (part 5a: the organization and its people). Their rows are loaded into Northstar's own
# records, or kept aside one by one when Northstar has nowhere for them yet; every other entity is kept aside whole.
HANDLED = frozenset(
    {
        "iam.organizations", "iam.legal_entities", "tenancy.policies", "iam.identities", "iam.memberships",
        "iam.membership_roles", "people.departments", "people.teams", "people.positions", "people.position_skills",
        "people.seniorities", "people.employee_profiles", "people.compensation_records", "people.personal_details",
        "people.skill_assessments", "people.leave_types", "people.leave_requests", "people.leave_request_days",
        "people.leave_ledger_entries", "people.holidays",
        # part 5b: CRM and commercial
        "crm.lead_sources", "crm.lead_statuses", "crm.stages", "crm.companies", "crm.contacts", "crm.leads",
        "crm.opportunities", "crm.activities", "crm.sales_targets", "commercial.services", "commercial.proposals",
        "commercial.proposal_lines", "commercial.agreements",
        # part 5c: delivery and time (legacy deliverable reviews are kept aside whole; each decided deliverable shows
        # its last one)
        "delivery.project_templates", "delivery.deliverable_types", "delivery.projects", "delivery.project_members",
        "delivery.milestones", "delivery.risks", "delivery.tasks", "delivery.task_dependencies",
        "delivery.deliverables", "results.campaigns", "resourcing.timesheets", "resourcing.time_entries",
        # part 5d: invoices, payments and billing schedules (legacy project costs are kept aside whole until vendor
        # bills, R2)
        "finance.invoices", "finance.invoice_lines", "finance.payments", "finance.payment_allocations",
        "commercial.billing_schedule_items",
    }
)  # fmt: skip
# Loaded entities whose every record is loaded or kept aside, counted after loading (part 5b).
ACCOUNTED = (
    "crm.lead_sources", "crm.companies", "crm.contacts", "crm.leads", "crm.opportunities", "crm.activities",
    "crm.sales_targets", "commercial.services", "commercial.proposals", "commercial.proposal_lines",
    "commercial.agreements",
)  # fmt: skip
# Part 5c: delivery and time records, each found in Northstar by its interchange id or kept aside.
WORK_ACCOUNTED = (
    "delivery.project_templates", "delivery.deliverable_types", "delivery.projects", "delivery.project_members",
    "delivery.milestones", "delivery.risks", "delivery.tasks", "delivery.task_dependencies", "delivery.deliverables",
    "results.campaigns", "resourcing.timesheets", "resourcing.time_entries",
)  # fmt: skip
# Part 5d: invoices, payments, billing schedules and project costs, each found by its interchange id or kept aside.
MONEY_ACCOUNTED = (
    "finance.invoices", "finance.invoice_lines", "finance.payments", "finance.payment_allocations",
    "commercial.billing_schedule_items", "finance.project_costs",
)  # fmt: skip
AGREEMENTS_ITEM = "agreement value by currency"
SCHEDULES_ITEM = "billing schedules sum to agreement value"
PAYMENTS_ITEM = "payments by currency"
INVOICES_ITEM = "invoices by currency"
TIME_ITEM = "time logged (minutes)"
BUDGETS_ITEM = "project budgets total"
MEDIA_ITEM = "client media spend total (kept out of revenue)"
# The validator's reconciliation items checked again after loading: the post-load value must equal its source.
PROFILES_ITEM = "employee profiles (excluding legacy admin placeholder rows)"
LOGINS_ITEM = "login identities"
PAY_ITEM = "monthly compensation total (minor units)"
SENSITIVE_CLASSES = frozenset({"COMP", "PERS", "HLTH", "PERF"})
# Archives of these legacy tables hold restricted data (payroll, cases, candidates, attendance, HR history, audit):
# they are kept encrypted (MIGRATION_STRATEGY §5).
RESTRICTED_ARCHIVES = frozenset(
    {
        "payroll", "salary_components", "attendance", "attendance_reviews", "attendance_corrections", "complaints",
        "case_history", "case_access", "jobs", "candidates", "interviews", "employee_history", "resignations",
        "termination_requests", "performance_notes", "review_discussions", "audit_logs",
    }
)  # fmt: skip
# Entities kept aside whose records are sensitive (performance, personal details) are kept encrypted too.
RESTRICTED_ENTITIES = frozenset(
    {"people.kpis", "people.kpi_templates", "people.evaluation_cycles", "people.personal_details"}
)

# Legacy role templates (ENTITY_AND_FIELD_MAPPING §2) -> Northstar role templates (USER_ROLES §3).
ROLES = {
    "organization_owner": "owner",
    "agency_admin": "agency_admin",
    "executive": "executive",
    "hr_manager": "hr_manager",
    "department_head": "department_head",
    "team_lead": "team_lead",
    "team_member": "team_member",
    "sales_representative": "sales_rep",
    "sales_manager": "sales_manager",
    "finance_staff": "finance_staff",
    "project_manager": "project_manager",
}
TEAM_ACCESS = "team_supervision_grant"  # legacy team access: the person leads the team in Northstar
LEADING_ROLES = frozenset({"department_head", "team_lead", "sales_manager"})  # lead the unit their scope names
CLASSES = frozenset({"COMP", "PERS", "HLTH", "PERF", "COST"})
EMPLOYMENT_TYPES = {"full time": "full_time", "part time": "part_time", "contractor": "contractor", "intern": "intern"}
WORK_MODES = {"office": "office", "remote": "remote", "hybrid": "hybrid", "flexible": "hybrid"}
PROFILE_STATUSES = {"active": "active", "onboarding": "active", "notice": "active", "ended": "left"}
LEAVE_STATUSES = {"pending": "pending", "approved": "approved", "rejected": "rejected"}
LEDGER_KINDS = {"entitlement": "accrual", "usage": "usage", "legacy_adjustment": "adjustment"}
LEAVE_COUNTS = {"calendar": "calendar", "workdays": "working"}
# CRM and commercial (ENTITY_AND_FIELD_MAPPING §4-§5). Legacy lead statuses were the agency's own list: every one past
# first contact is "qualified" until the lead becomes an opportunity, which makes it "converted".
LIFECYCLES = {
    "client": "client",
    "prospect": "prospect",
    "former": "former",
    "inactive": "former",
    "archived": "former",
}
LEAD_STATUSES = {
    "new": "new", "contacted": "contacted", "qualified": "qualified", "meeting scheduled": "qualified",
    "proposal sent": "qualified", "negotiation": "qualified", "won": "qualified", "lost": "disqualified",
    "disqualified": "disqualified", "unqualified": "disqualified",
}  # fmt: skip
PRIORITIES = {"low": "low", "medium": "medium", "normal": "medium", "high": "high", "urgent": "high"}
ACTIVITY_KINDS = {"call": "call", "meeting": "meeting", "email": "email", "task": "task"}  # anything else: a task
ACTIVITY_STATUSES = {
    "planned": "open", "open": "open", "pending": "open", "scheduled": "open", "done": "done", "completed": "done",
    "cancelled": "cancelled", "canceled": "cancelled",
}  # fmt: skip
PROPOSAL_STATUSES = {
    "draft": "draft", "submitted": "submitted", "approved": "approved", "returned": "returned", "rejected": "returned",
    "sent": "sent",
}  # fmt: skip
CLIENT_DECISIONS = {"accepted": "accepted", "declined": "declined", "rejected": "declined"}  # the client's answer wins
# Delivery and time (ENTITY_AND_FIELD_MAPPING §6). The toolkit has already lowercased the legacy values.
PROJECT_STATUSES = {
    "planning": "planning", "planned": "planning", "not_started": "planning", "active": "active",
    "in_progress": "active", "on_hold": "on_hold", "paused": "on_hold", "completed": "closed", "closed": "closed",
    "done": "closed", "cancelled": "cancelled", "canceled": "cancelled",
}  # fmt: skip
TASK_STATUSES = {
    "todo": "to_do", "in_progress": "in_progress", "in_review": "in_review", "changes_requested": "in_progress",
    "blocked": "in_progress", "done": "done", "cancelled": "cancelled",
}  # fmt: skip
MILESTONE_DONE = frozenset({"completed", "done", "achieved"})
RISK_CLOSED = frozenset({"closed", "mitigated", "resolved"})
SEVERITIES = {"low": "low", "medium": "medium", "high": "high", "critical": "high"}
DELIVERABLE_STATUSES = {
    "draft": "draft", "in_review": "in_review", "changes_requested": "changes_requested",
    "approved_internal": "approved", "approved": "approved",
}  # fmt: skip
CAMPAIGN_STATUSES = {
    "planned": "planned", "active": "active", "paused": "paused", "ended": "ended", "completed": "ended",
}  # fmt: skip


class InterchangeError(ValueError):
    """The interchange cannot be imported; the message says why."""


@dataclass(frozen=True)
class Manifest:
    format_version: str
    tenant_slug: str
    organization_id: str
    migration_date: str
    source_sha256: str
    entity_counts: dict[str, int]
    files: dict[str, str]


def manifest(raw: Mapping[str, Any]) -> Manifest:
    if raw.get("format_version") != FORMAT_VERSION:
        raise InterchangeError(f"format_version {raw.get('format_version')!r}; this importer reads {FORMAT_VERSION}")
    try:
        return Manifest(
            FORMAT_VERSION, str(raw["tenant_slug"]), str(raw["organization_id"]), str(raw["migration_date"]),
            str(raw["source_sha256"]), {str(k): int(v) for k, v in raw["entity_counts"].items()},
            {str(k): str(v) for k, v in raw["files"].items()},
        )  # fmt: skip
    except (KeyError, TypeError, ValueError, AttributeError) as error:
        raise InterchangeError(f"manifest: {error}") from None


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def validated(report: Mapping[str, Any]) -> None:
    """N-24: every check of the validator passed on this very output."""
    summary = report.get("summary") or {}
    checks = report.get("checks") or []
    failed = [c.get("check") for c in checks if c.get("status") != "PASS"]
    if summary.get("failed") != 0 or summary.get("passed") != CHECKS or len(checks) != CHECKS or failed:
        raise InterchangeError(f"the validator did not pass all {CHECKS} checks: {failed or summary}")


def lines(data: bytes) -> list[dict[str, Any]]:
    try:
        return [json.loads(line) for line in data.decode().splitlines() if line.strip()]
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise InterchangeError(f"not NDJSON: {error}") from None


def by_id(rows: Iterable[Mapping[str, Any]]) -> dict[str, Mapping[str, Any]]:
    return {str(r["id"]): r for r in rows}


def source_value(report: Mapping[str, Any], item: str) -> Any:
    """The validator's source value for a reconciliation item."""
    for row in report.get("reconciliation") or []:
        if row.get("item") == item:
            return row.get("source")
    raise InterchangeError(f"the validator's reconciliation has no item {item!r}")


def restricted(entity: str, row: Mapping[str, Any]) -> bool:
    """Kept encrypted: restricted archives, sensitive entities, and any record of a sensitive class."""
    if entity.startswith("archive:"):
        return entity.removeprefix("archive:") in RESTRICTED_ARCHIVES
    return entity in RESTRICTED_ENTITIES or row.get("class") in SENSITIVE_CLASSES


def code_for(name: str, taken: set[str]) -> str:
    """A leave type's code from its name: lower-case ASCII words joined by "_", unique in the organization."""
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    base = re.sub(r"[^a-z0-9]+", "_", ascii_name.lower()).strip("_")[:26] or "leave"
    code, n = base, 2
    while code in taken:
        code, n = f"{base}_{n}", n + 1
    taken.add(code)
    return code


def prefix_for(name: str) -> str:
    """Document numbers' prefix from the company's name: its initials ("Nile Creative" -> "NC")."""
    letters = "".join(w[0] for w in re.findall(r"[A-Za-z]+", name)).upper()[:6]
    return letters if len(letters) >= 2 else "ORG"
