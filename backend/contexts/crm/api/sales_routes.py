"""Sales API (S1.3): settings, leads, opportunities and the board, activities, targets and performance, company
archive and merge. Registered on the CRM router; thin, the application layer holds the rules."""

import uuid
from dataclasses import asdict
from typing import Any, Literal

from django.http import HttpRequest, HttpResponse
from ninja import Schema
from ninja.params import HeaderEx, P, QueryEx
from ninja.responses import Status

from contexts.iam import directory, policy
from contexts.iam.policy import Actor
from contexts.org.application import queries as org
from kernel import clock
from kernel.pagination import DEFAULT_LIMIT

from ..application import activities, companies, leads, opportunities, settings, targets, transfer
from ..policies import EXPORT, MANAGE, PIPELINE_MANAGE, PIPELINE_READ, SETTINGS
from .routes import CSV_RESPONSE, Language, _csv, _etag, _expected_version, _import, _language, router
from .sales_schemas import (
    ActivityIn,
    ActivityOut,
    ActivityPage,
    ActivityPatch,
    BoardOut,
    ConversionPlanOut,
    ConvertIn,
    ConvertOut,
    CustomFieldIn,
    CustomFieldOut,
    FinishIn,
    LeadIn,
    LeadOut,
    LeadPage,
    LeadPatch,
    MergeIn,
    MoveStageIn,
    OpportunityIn,
    OpportunityOut,
    OpportunityPage,
    OpportunityPatch,
    PerformanceLineOut,
    PipelineIn,
    PipelineOut,
    SourceIn,
    SourceOut,
    TargetIn,
)
from .schemas import CompanyOut, ImportIn, ImportOut

OPPORTUNITY_FIELDS = {"name", "value_minor", "currency", "expected_close", "services", "competitors", "notes"}


def _sales_reader(actor: Actor) -> bool:
    """Settings are readable by anyone who works with clients or the pipeline (others get an empty list)."""
    return bool(actor.scopes("crm.companies:read") or actor.scopes(PIPELINE_READ))


def _out[T: Schema](model: type[T], value: Any) -> T:
    return model.model_validate(asdict(value))


# settings ----------------------------------------------------------------------------------------------------------


@router.get("/crm/pipelines", response=list[PipelineOut])
@policy.member()
def list_pipelines(request: HttpRequest) -> list[PipelineOut]:
    if not _sales_reader(policy.current_actor(request)):
        return []
    return [_out(PipelineOut, p) for p in settings.list_pipelines()]


@router.post("/crm/pipelines", response={201: PipelineOut})
@policy.permission(SETTINGS)
def create_pipeline(request: HttpRequest, payload: PipelineIn) -> Status[PipelineOut]:
    view = settings.save_pipeline(
        policy.current_actor(request), None, name_en=payload.name_en, name_ar=payload.name_ar,
        stages=[s.model_dump() for s in payload.stages], is_default=payload.is_default,
    )  # fmt: skip
    return Status(201, _out(PipelineOut, view))


@router.put("/crm/pipelines/{pipeline_id}", response=PipelineOut)
@policy.permission(SETTINGS)
def update_pipeline(request: HttpRequest, pipeline_id: uuid.UUID, payload: PipelineIn) -> PipelineOut:
    view = settings.save_pipeline(
        policy.current_actor(request), pipeline_id, name_en=payload.name_en, name_ar=payload.name_ar,
        stages=[s.model_dump() for s in payload.stages], is_default=payload.is_default,
    )  # fmt: skip
    return _out(PipelineOut, view)


@router.get("/crm/sources", response=list[SourceOut])
@policy.member()
def list_sources(request: HttpRequest) -> list[SourceOut]:
    if not _sales_reader(policy.current_actor(request)):
        return []
    return [_out(SourceOut, s) for s in settings.list_sources()]


@router.post("/crm/sources", response={201: SourceOut})
@policy.permission(SETTINGS)
def create_source(request: HttpRequest, payload: SourceIn) -> Status[SourceOut]:
    view = settings.save_source(policy.current_actor(request), None, **payload.model_dump())
    return Status(201, _out(SourceOut, view))


@router.patch("/crm/sources/{source_id}", response=SourceOut)
@policy.permission(SETTINGS)
def update_source(request: HttpRequest, source_id: uuid.UUID, payload: SourceIn) -> SourceOut:
    return _out(SourceOut, settings.save_source(policy.current_actor(request), source_id, **payload.model_dump()))


@router.get("/crm/custom-fields", response=list[CustomFieldOut])
@policy.member()
def list_custom_fields(
    request: HttpRequest, entity: Literal["companies", "contacts", "leads", "opportunities"] | None = None
) -> list[CustomFieldOut]:
    if not _sales_reader(policy.current_actor(request)):
        return []
    return [_out(CustomFieldOut, f) for f in settings.list_fields(entity)]


@router.post("/crm/custom-fields", response={201: CustomFieldOut})
@policy.permission(SETTINGS)
def create_custom_field(request: HttpRequest, payload: CustomFieldIn) -> Status[CustomFieldOut]:
    view = settings.save_field(policy.current_actor(request), None, payload.model_dump())
    return Status(201, _out(CustomFieldOut, view))


@router.patch("/crm/custom-fields/{field_id}", response=CustomFieldOut)
@policy.permission(SETTINGS)
def update_custom_field(request: HttpRequest, field_id: uuid.UUID, payload: CustomFieldIn) -> CustomFieldOut:
    data = payload.model_dump(exclude_unset=True)
    return _out(CustomFieldOut, settings.save_field(policy.current_actor(request), field_id, data))


# companies: archive and merge (FR-CRM-01) --------------------------------------------------------------------------


@router.post("/companies/{company_id}/archive", response=CompanyOut)
@policy.permission(MANAGE)
def archive_company(
    request: HttpRequest, response: HttpResponse, company_id: uuid.UUID,
    if_match: HeaderEx[str | None, P(alias="If-Match")] = None,
) -> CompanyOut:  # fmt: skip
    view = companies.set_archived(
        policy.current_actor(request), company_id, True, expected_version=_expected_version(if_match)
    )
    _etag(response, view.version)
    return _out(CompanyOut, view)


@router.post("/companies/{company_id}/restore", response=CompanyOut)
@policy.permission(MANAGE)
def restore_company(
    request: HttpRequest, response: HttpResponse, company_id: uuid.UUID,
    if_match: HeaderEx[str | None, P(alias="If-Match")] = None,
) -> CompanyOut:  # fmt: skip
    view = companies.set_archived(
        policy.current_actor(request), company_id, False, expected_version=_expected_version(if_match)
    )
    _etag(response, view.version)
    return _out(CompanyOut, view)


@router.post("/companies/{company_id}/merge", response=CompanyOut)
@policy.permission(MANAGE)
def merge_company(request: HttpRequest, company_id: uuid.UUID, payload: MergeIn) -> CompanyOut:
    """Merge this company (the duplicate) into `survivor_id`."""
    return _out(CompanyOut, companies.merge_companies(policy.current_actor(request), company_id, payload.survivor_id))


# leads -------------------------------------------------------------------------------------------------------------


@router.get("/leads", response=LeadPage)
@policy.permission(PIPELINE_READ)
def list_leads(
    request: HttpRequest, q: str = "", status: QueryEx[str, P(alias="filter[status]")] = "",
    owner_id: QueryEx[uuid.UUID | None, P(alias="filter[owner_id]")] = None, cursor: str | None = None,
    limit: int = DEFAULT_LIMIT,
) -> LeadPage:  # fmt: skip
    items, next_cursor = leads.list_leads(
        policy.current_actor(request), q=q, status=status, owner_id=owner_id, cursor=cursor, limit=limit
    )
    return LeadPage(items=[_out(LeadOut, i) for i in items], next_cursor=next_cursor)


@router.post("/leads", response={201: LeadOut})
@policy.permission(PIPELINE_MANAGE)
def create_lead(request: HttpRequest, response: HttpResponse, payload: LeadIn) -> Status[LeadOut]:
    fields = payload.model_dump(exclude={"source_id", "owner_id", "custom"})
    view = leads.create_lead(
        policy.current_actor(request), fields, owner_id=payload.owner_id, source_id=payload.source_id,
        custom=payload.custom,
    )  # fmt: skip
    response["Location"] = f"/api/v1/leads/{view.id}"
    _etag(response, view.version)
    return Status(201, _out(LeadOut, view))


@router.get("/leads/export", openapi_extra=CSV_RESPONSE)
@policy.permission(EXPORT)
def export_leads(
    request: HttpRequest,
    q: str = "",
    status: QueryEx[str, P(alias="filter[status]")] = "",
    lang: Language | None = None,
) -> HttpResponse:
    body, _ = transfer.export_leads(
        policy.current_actor(request), q=q, status=status, language=_language(request, lang)
    )
    return _csv(body, "leads")


@router.post("/leads/import", response={200: ImportOut, 201: ImportOut})
@policy.permission(PIPELINE_MANAGE)
def import_leads(
    request: HttpRequest, payload: ImportIn, idempotency_key: HeaderEx[str | None, P(alias="Idempotency-Key")] = None
) -> Status[ImportOut]:
    return _import(request, "leads", payload, idempotency_key)


@router.get("/leads/{lead_id}", response=LeadOut)
@policy.permission(PIPELINE_READ)
def get_lead(request: HttpRequest, response: HttpResponse, lead_id: uuid.UUID) -> LeadOut:
    view = leads.get_lead(policy.current_actor(request), lead_id)
    _etag(response, view.version)
    return _out(LeadOut, view)


@router.patch("/leads/{lead_id}", response=LeadOut)
@policy.permission(PIPELINE_MANAGE)
def update_lead(
    request: HttpRequest, response: HttpResponse, lead_id: uuid.UUID, payload: LeadPatch,
    if_match: HeaderEx[str | None, P(alias="If-Match")] = None,
) -> LeadOut:  # fmt: skip
    sent = payload.model_dump(exclude_unset=True)
    special = {"source_id", "owner_id", "status", "custom"}
    view = leads.update_lead(
        policy.current_actor(request), lead_id,
        {k: v for k, v in sent.items() if k not in special and (v is not None or k == "next_followup")},
        expected_version=_expected_version(if_match), owner_id=sent.get("owner_id", companies.UNSET),
        source_id=sent.get("source_id", companies.UNSET), status=sent.get("status"), custom=sent.get("custom"),
    )  # fmt: skip
    _etag(response, view.version)
    return _out(LeadOut, view)


@router.get("/leads/{lead_id}/conversion", response=ConversionPlanOut)
@policy.permission(PIPELINE_MANAGE)
def plan_conversion(request: HttpRequest, lead_id: uuid.UUID) -> ConversionPlanOut:
    """What converting the lead will do (which company and contact are reused), for the confirmation step."""
    return _out(ConversionPlanOut, leads.plan_conversion(policy.current_actor(request), lead_id))


@router.post("/leads/{lead_id}/convert", response={201: ConvertOut})
@policy.permission(PIPELINE_MANAGE)
def convert_lead(request: HttpRequest, lead_id: uuid.UUID, payload: ConvertIn) -> Status[ConvertOut]:
    opportunity_id = leads.convert_lead(
        policy.current_actor(request), lead_id, confirmed=payload.confirmed, expected_close=payload.expected_close,
        pipeline_id=payload.pipeline_id,
    )  # fmt: skip
    return Status(201, ConvertOut(opportunity_id=opportunity_id))


# opportunities and the board ---------------------------------------------------------------------------------------


@router.get("/pipeline/board", response=BoardOut)
@policy.permission(PIPELINE_READ)
def pipeline_board(request: HttpRequest, pipeline_id: uuid.UUID | None = None, q: str = "") -> BoardOut:
    chosen, columns = opportunities.board(policy.current_actor(request), pipeline_id, q=q)
    return BoardOut.model_validate({"pipeline_id": chosen, "columns": [asdict(c) for c in columns]})


@router.get("/opportunities", response=OpportunityPage)
@policy.permission(PIPELINE_READ)
def list_opportunities(
    request: HttpRequest, q: str = "",
    company_id: QueryEx[uuid.UUID | None, P(alias="filter[company_id]")] = None,
    pipeline_id: QueryEx[uuid.UUID | None, P(alias="filter[pipeline_id]")] = None,
    outcome: QueryEx[Literal["", "open", "won", "lost"], P(alias="filter[outcome]")] = "",
    cursor: str | None = None, limit: int = DEFAULT_LIMIT,
) -> OpportunityPage:  # fmt: skip
    items, next_cursor = opportunities.list_opportunities(
        policy.current_actor(request), q=q, company_id=company_id, pipeline_id=pipeline_id, outcome=outcome,
        cursor=cursor, limit=limit,
    )  # fmt: skip
    return OpportunityPage(items=[_out(OpportunityOut, i) for i in items], next_cursor=next_cursor)


@router.post("/opportunities", response={201: OpportunityOut})
@policy.permission(PIPELINE_MANAGE)
def create_opportunity(request: HttpRequest, response: HttpResponse, payload: OpportunityIn) -> Status[OpportunityOut]:
    view = opportunities.create_opportunity(
        policy.current_actor(request),
        payload.model_dump(include=OPPORTUNITY_FIELDS),
        company_id=payload.company_id, contact_id=payload.contact_id, pipeline_id=payload.pipeline_id,
        stage_id=payload.stage_id, owner_id=payload.owner_id, custom=payload.custom,
    )  # fmt: skip
    response["Location"] = f"/api/v1/opportunities/{view.id}"
    _etag(response, view.version)
    return Status(201, _out(OpportunityOut, view))


@router.get("/opportunities/export", openapi_extra=CSV_RESPONSE)
@policy.permission(EXPORT)
def export_opportunities(
    request: HttpRequest, q: str = "",
    pipeline_id: QueryEx[uuid.UUID | None, P(alias="filter[pipeline_id]")] = None,
    outcome: QueryEx[Literal["", "open", "won", "lost"], P(alias="filter[outcome]")] = "",
    lang: Language | None = None,
) -> HttpResponse:  # fmt: skip
    body, _ = transfer.export_opportunities(
        policy.current_actor(request), q=q, pipeline_id=pipeline_id, outcome=outcome, language=_language(request, lang)
    )
    return _csv(body, "opportunities")


@router.get("/opportunities/{opportunity_id}", response=OpportunityOut)
@policy.permission(PIPELINE_READ)
def get_opportunity(request: HttpRequest, response: HttpResponse, opportunity_id: uuid.UUID) -> OpportunityOut:
    view = opportunities.get_opportunity(policy.current_actor(request), opportunity_id)
    _etag(response, view.version)
    return _out(OpportunityOut, view)


@router.patch("/opportunities/{opportunity_id}", response=OpportunityOut)
@policy.permission(PIPELINE_MANAGE)
def update_opportunity(
    request: HttpRequest, response: HttpResponse, opportunity_id: uuid.UUID, payload: OpportunityPatch,
    if_match: HeaderEx[str | None, P(alias="If-Match")] = None,
) -> OpportunityOut:  # fmt: skip
    sent = payload.model_dump(exclude_unset=True)
    special = {"company_id", "contact_id", "owner_id", "custom"}
    view = opportunities.update_opportunity(
        policy.current_actor(request), opportunity_id,
        {k: v for k, v in sent.items() if k not in special and (v is not None or k == "expected_close")},
        expected_version=_expected_version(if_match), company_id=sent.get("company_id", companies.UNSET),
        contact_id=sent.get("contact_id", companies.UNSET), owner_id=sent.get("owner_id", companies.UNSET),
        custom=sent.get("custom"),
    )  # fmt: skip
    _etag(response, view.version)
    return _out(OpportunityOut, view)


@router.post("/opportunities/{opportunity_id}/move-stage", response=OpportunityOut)
@policy.permission(PIPELINE_MANAGE)
def move_stage(
    request: HttpRequest, response: HttpResponse, opportunity_id: uuid.UUID, payload: MoveStageIn,
    if_match: HeaderEx[str | None, P(alias="If-Match")] = None,
) -> OpportunityOut:  # fmt: skip
    """Moves between stages; Won and Lost need `confirmed`, Lost also a `lost_reason` (L-4)."""
    view = opportunities.move_stage(
        policy.current_actor(request), opportunity_id, payload.stage_id, expected_version=_expected_version(if_match),
        confirmed=payload.confirmed, lost_reason=payload.lost_reason,
    )  # fmt: skip
    _etag(response, view.version)
    return _out(OpportunityOut, view)


# activities --------------------------------------------------------------------------------------------------------


@router.get("/activities", response=ActivityPage)
@policy.permission(PIPELINE_READ)
def list_activities(
    request: HttpRequest,
    company_id: QueryEx[uuid.UUID | None, P(alias="filter[company_id]")] = None,
    contact_id: QueryEx[uuid.UUID | None, P(alias="filter[contact_id]")] = None,
    lead_id: QueryEx[uuid.UUID | None, P(alias="filter[lead_id]")] = None,
    opportunity_id: QueryEx[uuid.UUID | None, P(alias="filter[opportunity_id]")] = None,
    status: QueryEx[Literal["", "open", "done", "cancelled"], P(alias="filter[status]")] = "",
    mine: bool = False, cursor: str | None = None, limit: int = DEFAULT_LIMIT,
) -> ActivityPage:  # fmt: skip
    links = {"company_id": company_id, "contact_id": contact_id, "lead_id": lead_id, "opportunity_id": opportunity_id}
    items, next_cursor = activities.list_activities(
        policy.current_actor(request), links=links, status=status, mine=mine, cursor=cursor, limit=limit
    )
    return ActivityPage(items=[_out(ActivityOut, i) for i in items], next_cursor=next_cursor)


@router.post("/activities", response={201: ActivityOut})
@policy.permission(PIPELINE_MANAGE)
def create_activity(request: HttpRequest, response: HttpResponse, payload: ActivityIn) -> Status[ActivityOut]:
    sent = payload.model_dump()
    links = {k: sent[k] for k in ("company_id", "contact_id", "lead_id", "opportunity_id")}
    view = activities.create_activity(
        policy.current_actor(request), {k: sent[k] for k in ("kind", "subject", "due_at", "notes")}, links=links,
        owner_id=payload.owner_id,
    )  # fmt: skip
    response["Location"] = f"/api/v1/activities/{view.id}"
    _etag(response, view.version)
    return Status(201, _out(ActivityOut, view))


@router.get("/activities/{activity_id}", response=ActivityOut)
@policy.permission(PIPELINE_READ)
def get_activity(request: HttpRequest, response: HttpResponse, activity_id: uuid.UUID) -> ActivityOut:
    view = activities.get_activity(policy.current_actor(request), activity_id)
    _etag(response, view.version)
    return _out(ActivityOut, view)


@router.patch("/activities/{activity_id}", response=ActivityOut)
@policy.permission(PIPELINE_MANAGE)
def update_activity(
    request: HttpRequest, response: HttpResponse, activity_id: uuid.UUID, payload: ActivityPatch,
    if_match: HeaderEx[str | None, P(alias="If-Match")] = None,
) -> ActivityOut:  # fmt: skip
    sent = payload.model_dump(exclude_unset=True)
    view = activities.update_activity(
        policy.current_actor(request), activity_id, {k: v for k, v in sent.items() if k != "owner_id"},
        expected_version=_expected_version(if_match), owner_id=sent.get("owner_id", companies.UNSET),
    )  # fmt: skip
    _etag(response, view.version)
    return _out(ActivityOut, view)


@router.post("/activities/{activity_id}/finish", response=ActivityOut)
@policy.permission(PIPELINE_MANAGE)
def finish_activity(
    request: HttpRequest, response: HttpResponse, activity_id: uuid.UUID, payload: FinishIn,
    if_match: HeaderEx[str | None, P(alias="If-Match")] = None,
) -> ActivityOut:  # fmt: skip
    view = activities.finish_activity(
        policy.current_actor(request), activity_id, status=payload.status, outcome=payload.outcome,
        expected_version=_expected_version(if_match),
    )  # fmt: skip
    _etag(response, view.version)
    return _out(ActivityOut, view)


# targets and performance -------------------------------------------------------------------------------------------


@router.put("/sales/targets", response={204: None})
@policy.permission(targets.TARGETS_MANAGE)
def set_target(request: HttpRequest, payload: TargetIn) -> Status[None]:
    targets.set_target(
        policy.current_actor(request), month=payload.month, unit_id=payload.unit_id, member_id=payload.member_id,
        amount_minor=payload.amount_minor, currency=payload.currency.upper(),
    )  # fmt: skip
    return Status(204, None)


@router.get("/sales/reports/performance", response=list[PerformanceLineOut])
@policy.permission(targets.REPORTS)
def performance(
    request: HttpRequest, month: str = "", by: Literal["unit", "member"] = "unit"
) -> list[PerformanceLineOut]:
    """Won and lost results credited at closing time, open pipeline weighted by probability, and targets. The month
    defaults to the current one. (Optional on purpose: a required query parameter is validated before the permission
    check, answering 422 instead of 403 to people without access.)"""
    lines = targets.performance(policy.current_actor(request), month or clock.now().strftime("%Y-%m"), by)
    ids = [line.subject_id for line in lines]
    if by == "unit":
        refs = {k: (v.name_en, v.name_ar) for k, v in org.unit_refs(ids).items()}
    else:
        refs = {k: (v.name, v.name) for k, v in directory.members(ids).items()}
    out = []
    for line in lines:
        subject = (
            {"id": line.subject_id, "name_en": refs[line.subject_id][0], "name_ar": refs[line.subject_id][1]}
            if line.subject_id in refs
            else None
        )
        out.append(PerformanceLineOut.model_validate({**asdict(line), "subject": subject}))
    return out
