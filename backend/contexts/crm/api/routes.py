"""Companies and contacts API (API_SPECIFICATION §5: `R/C/U /companies`, `/contacts`). Thin: no business logic."""

import re
import uuid
from dataclasses import asdict
from typing import Any, Literal

from django.http import HttpRequest, HttpResponse
from ninja import Router
from ninja.params import HeaderEx, P, QueryEx
from ninja.responses import Status

from contexts.iam import policy
from kernel import clock
from kernel.idempotency import IdempotencyConflict, run_idempotent
from kernel.pagination import DEFAULT_LIMIT
from kernel.problems import Problem

from ..application import companies, contacts, transfer
from ..policies import EXPORT, MANAGE, READ, REASSIGN, REPORTS
from .schemas import (
    CompanyIn,
    CompanyOut,
    CompanyPage,
    CompanyPatch,
    ContactIn,
    ContactOut,
    ContactPage,
    ContactPatch,
    ImportIn,
    ImportOut,
    MemberOut,
    ReassignIn,
    ReassignOut,
    UnitCountsOut,
)

router = Router(tags=["crm"])

CSV_RESPONSE: dict[str, Any] = {
    "responses": {
        200: {"description": "CSV file (UTF-8 with BOM)", "content": {"text/csv": {"schema": {"type": "string"}}}}
    }
}
Language = Literal["en", "ar"]


def _expected_version(if_match: str | None) -> int | None:
    """`If-Match: "3"` (or W/"3") -> 3. Anything else is a version that cannot match."""
    if if_match is None:
        return None
    match = re.fullmatch(r'\s*(?:W/)?"?(\d{1,9})"?\s*', if_match)
    return int(match.group(1)) if match else -1


def _etag(response: HttpResponse, version: int) -> None:
    response["ETag"] = f'"{version}"'


def _language(request: HttpRequest, lang: Language | None) -> str:
    if lang:
        return lang
    return "ar" if request.headers.get("Accept-Language", "").strip().lower().startswith("ar") else "en"


def _csv(body: str, name: str) -> HttpResponse:
    response = HttpResponse(body, content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{name}-{clock.now().date().isoformat()}.csv"'
    response["Cache-Control"] = "no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response


def _report(report: transfer.ImportReport) -> dict[str, Any]:
    return {
        "entity": report.entity,
        "rows": report.rows,
        "created": report.created,
        "committed": report.committed,
        "ignored_columns": report.ignored_columns,
        "errors": [asdict(e) for e in report.errors],
    }


def _import(request: HttpRequest, entity: str, payload: ImportIn, idempotency_key: str | None) -> Status[ImportOut]:
    actor = policy.current_actor(request)
    run = {
        "companies": transfer.import_companies,
        "contacts": transfer.import_contacts,
        "leads": transfer.import_leads,
    }[entity]
    if payload.mode == "validate":
        return Status(200, ImportOut(**_report(run(actor, payload.csv, commit=False))))
    if not idempotency_key:
        raise Problem("idempotency.key_required")

    def work() -> tuple[int, Any]:
        report = run(actor, payload.csv, commit=True)
        if not report.ok:
            # 422 rolls back the request transaction (the idempotency key too), so a corrected file can be retried.
            raise Problem(
                "validation.invalid",
                errors=[{"row": str(e.row), "field": e.field, "code": e.code} for e in report.errors],
                extra={"rows": report.rows},
            )
        return 201, _report(report)

    try:
        result = run_idempotent(idempotency_key[:200], f"POST /{entity}/import", payload.model_dump(), work)
    except IdempotencyConflict:
        raise Problem("idempotency.key_reused") from None
    return Status(result.status_code, ImportOut(**result.body))


@router.get("/crm/import-template", openapi_extra=CSV_RESPONSE)
@policy.permission(MANAGE)
def import_template(
    request: HttpRequest,
    entity: Literal["companies", "contacts", "leads"] = "companies",
    lang: Language | None = None,
) -> HttpResponse:
    return _csv(transfer.import_template(entity, _language(request, lang)), f"{entity}-template")


@router.get("/crm/assignees", response=list[MemberOut])
@policy.permission(REASSIGN)
def assignees(request: HttpRequest) -> list[MemberOut]:
    """People the caller may make owners of records: their teams' members and themselves (all staff for scope A)."""
    people = companies.assignee_list(policy.current_actor(request))
    return [MemberOut.model_validate(asdict(p)) for p in people]


@router.post("/companies/reassign", response=ReassignOut)
@policy.permission(REASSIGN)
def reassign_companies(request: HttpRequest, payload: ReassignIn) -> ReassignOut:
    count = companies.reassign_companies(policy.current_actor(request), payload.company_ids, payload.owner_id)
    return ReassignOut(reassigned=count)


@router.get("/sales/reports/clients", response=list[UnitCountsOut])
@policy.permission(REPORTS)
def clients_by_team(request: HttpRequest) -> list[UnitCountsOut]:
    rows = companies.clients_by_unit(policy.current_actor(request))
    return [UnitCountsOut.model_validate(asdict(r)) for r in rows]


# companies -------------------------------------------------------------------------------------------------------


@router.get("/companies", response=CompanyPage)
@policy.permission(READ)
def list_companies(
    request: HttpRequest,
    q: str = "",
    lifecycle: QueryEx[str, P(alias="filter[lifecycle]")] = "",
    owner_id: QueryEx[uuid.UUID | None, P(alias="filter[owner_id]")] = None,
    unit_id: QueryEx[uuid.UUID | None, P(alias="filter[team_id]")] = None,
    cursor: str | None = None,
    limit: int = DEFAULT_LIMIT,
) -> CompanyPage:
    items, next_cursor = companies.list_companies(
        policy.current_actor(request),
        q=q,
        lifecycle=lifecycle,
        owner_id=owner_id,
        unit_id=unit_id,
        cursor=cursor,
        limit=limit,
    )
    return CompanyPage(items=[CompanyOut.model_validate(asdict(i)) for i in items], next_cursor=next_cursor)


@router.post("/companies", response={201: CompanyOut})
@policy.permission(MANAGE)
def create_company(request: HttpRequest, response: HttpResponse, payload: CompanyIn) -> Status[CompanyOut]:
    sent = payload.model_fields_set
    view = companies.create_company(
        policy.current_actor(request),
        {"name_en": payload.name.en, "name_ar": payload.name.ar}
        | payload.model_dump(include={"lifecycle", "industry", "website", "email", "phone", "tax_id", "notes"}),
        owner_id=payload.owner_id,
        account_manager_id=payload.account_manager_id if "account_manager_id" in sent else companies.UNSET,
        custom=payload.custom,
    )
    response["Location"] = f"/api/v1/companies/{view.id}"
    _etag(response, view.version)
    return Status(201, CompanyOut.model_validate(asdict(view)))


@router.get("/companies/export", openapi_extra=CSV_RESPONSE)
@policy.permission(EXPORT)
def export_companies(
    request: HttpRequest,
    q: str = "",
    lifecycle: QueryEx[str, P(alias="filter[lifecycle]")] = "",
    lang: Language | None = None,
) -> HttpResponse:
    body, _ = transfer.export_companies(
        policy.current_actor(request), q=q, lifecycle=lifecycle, language=_language(request, lang)
    )
    return _csv(body, "companies")


@router.post("/companies/import", response={200: ImportOut, 201: ImportOut})
@policy.permission(MANAGE)
def import_companies(
    request: HttpRequest,
    payload: ImportIn,
    idempotency_key: HeaderEx[str | None, P(alias="Idempotency-Key")] = None,
) -> Status[ImportOut]:
    return _import(request, "companies", payload, idempotency_key)


@router.get("/companies/{company_id}", response=CompanyOut)
@policy.permission(READ)
def get_company(request: HttpRequest, response: HttpResponse, company_id: uuid.UUID) -> CompanyOut:
    view = companies.get_company(policy.current_actor(request), company_id)
    _etag(response, view.version)
    return CompanyOut.model_validate(asdict(view))


@router.patch("/companies/{company_id}", response=CompanyOut)
@policy.permission(MANAGE)
def update_company(
    request: HttpRequest,
    response: HttpResponse,
    company_id: uuid.UUID,
    payload: CompanyPatch,
    if_match: HeaderEx[str | None, P(alias="If-Match")] = None,
) -> CompanyOut:
    sent = payload.model_dump(exclude_unset=True)
    name = sent.pop("name", None) or {}
    changes = {f"name_{lang}": value for lang, value in name.items() if value is not None}
    changes |= {
        k: v for k, v in sent.items() if k not in {"owner_id", "account_manager_id", "custom"} and v is not None
    }
    view = companies.update_company(
        policy.current_actor(request),
        company_id,
        changes,
        expected_version=_expected_version(if_match),
        owner_id=sent.get("owner_id", companies.UNSET),
        account_manager_id=sent.get("account_manager_id", companies.UNSET),
        custom=sent.get("custom"),
    )
    _etag(response, view.version)
    return CompanyOut.model_validate(asdict(view))


# contacts --------------------------------------------------------------------------------------------------------


@router.get("/contacts", response=ContactPage)
@policy.permission(READ)
def list_contacts(
    request: HttpRequest,
    q: str = "",
    company_id: QueryEx[uuid.UUID | None, P(alias="filter[company_id]")] = None,
    cursor: str | None = None,
    limit: int = DEFAULT_LIMIT,
) -> ContactPage:
    items, next_cursor = contacts.list_contacts(
        policy.current_actor(request), q=q, company_id=company_id, cursor=cursor, limit=limit
    )
    return ContactPage(items=[ContactOut.model_validate(asdict(i)) for i in items], next_cursor=next_cursor)


@router.post("/contacts", response={201: ContactOut})
@policy.permission(MANAGE)
def create_contact(request: HttpRequest, response: HttpResponse, payload: ContactIn) -> Status[ContactOut]:
    view = contacts.create_contact(
        policy.current_actor(request),
        payload.company_id,
        payload.model_dump(exclude={"company_id", "custom"}),
        payload.custom,
    )
    response["Location"] = f"/api/v1/contacts/{view.id}"
    _etag(response, view.version)
    return Status(201, ContactOut.model_validate(asdict(view)))


@router.get("/contacts/export", openapi_extra=CSV_RESPONSE)
@policy.permission(EXPORT)
def export_contacts(
    request: HttpRequest,
    q: str = "",
    company_id: QueryEx[uuid.UUID | None, P(alias="filter[company_id]")] = None,
    lang: Language | None = None,
) -> HttpResponse:
    body, _ = transfer.export_contacts(
        policy.current_actor(request), q=q, company_id=company_id, language=_language(request, lang)
    )
    return _csv(body, "contacts")


@router.post("/contacts/import", response={200: ImportOut, 201: ImportOut})
@policy.permission(MANAGE)
def import_contacts(
    request: HttpRequest,
    payload: ImportIn,
    idempotency_key: HeaderEx[str | None, P(alias="Idempotency-Key")] = None,
) -> Status[ImportOut]:
    return _import(request, "contacts", payload, idempotency_key)


@router.get("/contacts/{contact_id}", response=ContactOut)
@policy.permission(READ)
def get_contact(request: HttpRequest, response: HttpResponse, contact_id: uuid.UUID) -> ContactOut:
    view = contacts.get_contact(policy.current_actor(request), contact_id)
    _etag(response, view.version)
    return ContactOut.model_validate(asdict(view))


@router.patch("/contacts/{contact_id}", response=ContactOut)
@policy.permission(MANAGE)
def update_contact(
    request: HttpRequest,
    response: HttpResponse,
    contact_id: uuid.UUID,
    payload: ContactPatch,
    if_match: HeaderEx[str | None, P(alias="If-Match")] = None,
) -> ContactOut:
    sent = payload.model_dump(exclude_unset=True)
    view = contacts.update_contact(
        policy.current_actor(request),
        contact_id,
        {k: v for k, v in sent.items() if k not in {"company_id", "custom"} and v is not None},
        expected_version=_expected_version(if_match),
        company_id=sent.get("company_id", companies.UNSET),
        custom=sent.get("custom"),
    )
    _etag(response, view.version)
    return ContactOut.model_validate(asdict(view))
