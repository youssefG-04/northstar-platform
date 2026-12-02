"""Sales settings: pipelines and stages, lead sources, custom fields (S1.3; capability `crm.settings`).

An organization gets a default pipeline and sources on first use, in Arabic and English, so selling can start
without configuration. Stages and fields are archived, never deleted, so history keeps its meaning.
"""

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from django.db import IntegrityError, transaction

from contexts.iam.policy import Actor
from kernel import audit, clock
from kernel.problems import Problem

from ..domain.custom_fields import MAX_PER_ENTITY, FieldSpec, check_definition, clean_values
from ..domain.pipeline import StageSpec, check_stages
from ..domain.records import FieldError
from ..infrastructure.models import CustomFieldDefinition, LeadSource, Opportunity, Pipeline, Stage
from .common import invalid

DEFAULT_STAGES = (
    StageSpec("Qualification", "التأهيل", 10, "open"),
    StageSpec("Discovery", "الاستكشاف", 25, "open"),
    StageSpec("Proposal", "العرض", 50, "open"),
    StageSpec("Negotiation", "التفاوض", 75, "open"),
    StageSpec("Won", "مكسوبة", 100, "won"),
    StageSpec("Lost", "خاسرة", 0, "lost"),
)
DEFAULT_SOURCES = (
    ("Website", "الموقع الإلكتروني"),
    ("Referral", "ترشيح"),
    ("Social media", "وسائل التواصل الاجتماعي"),
    ("Event", "فعالية"),
    ("Outbound", "تواصل مباشر"),
    ("Partner", "شريك"),
)


def ensure_defaults() -> None:
    """Idempotent: the default pipeline and sources of an organization that has none."""
    if not Pipeline.objects.exists():
        try:
            with transaction.atomic():
                pipeline = Pipeline(name_en="Sales pipeline", name_ar="مسار المبيعات", is_default=True)
                pipeline.save(force_insert=True)
                Stage.objects.bulk_create(
                    [
                        Stage(pipeline=pipeline, name_en=s.name_en, name_ar=s.name_ar, position=i,
                              probability=s.probability, outcome=s.outcome)
                        for i, s in enumerate(DEFAULT_STAGES)
                    ]
                )  # fmt: skip
        except IntegrityError:
            pass  # created concurrently
    if not LeadSource.objects.exists():
        LeadSource.objects.bulk_create([LeadSource(name_en=en, name_ar=ar) for en, ar in DEFAULT_SOURCES])


# pipelines ---------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class StageView:
    id: uuid.UUID
    name_en: str
    name_ar: str
    position: int
    probability: int
    outcome: str
    archived: bool


@dataclass(frozen=True)
class PipelineView:
    id: uuid.UUID
    name_en: str
    name_ar: str
    is_default: bool
    archived: bool
    stages: list[StageView]


def list_pipelines() -> list[PipelineView]:
    ensure_defaults()
    pipelines = list(Pipeline.objects.order_by("-is_default", "position", "id"))
    stages = list(Stage.objects.filter(pipeline__in=pipelines).order_by("position", "id"))
    return [
        PipelineView(
            p.id, p.name_en, p.name_ar, p.is_default, p.archived_at is not None,
            [StageView(s.id, s.name_en, s.name_ar, s.position, s.probability, s.outcome, s.archived_at is not None)
             for s in stages if s.pipeline_id == p.id],
        )
        for p in pipelines
    ]  # fmt: skip


def _stage_specs(stages: Sequence[Mapping[str, Any]]) -> list[StageSpec]:
    specs = []
    for raw in stages:
        try:
            probability = int(raw.get("probability", 0))
        except (TypeError, ValueError):
            probability = -1
        specs.append(
            StageSpec(
                str(raw.get("name_en") or ""), str(raw.get("name_ar") or ""), probability, str(raw.get("outcome"))
            )
        )
    return specs


def save_pipeline(
    actor: Actor,
    pipeline_id: uuid.UUID | None,
    *,
    name_en: str,
    name_ar: str,
    stages: Sequence[Mapping[str, Any]],
    is_default: bool = False,
) -> PipelineView:
    """Create a pipeline, or replace an existing pipeline's stage list. Stages are matched by `id`; a stage left out
    is archived (refused while open opportunities sit in it); new stages have no id."""
    ensure_defaults()
    if not (name_en.strip() or name_ar.strip()):
        raise invalid([FieldError("name_en", "name_required")])
    specs = _stage_specs(stages)
    if errors := check_stages(specs):
        raise invalid(errors)
    if pipeline_id is None:
        pipeline = Pipeline(name_en=name_en.strip(), name_ar=name_ar.strip(), position=Pipeline.objects.count())
        pipeline.save(force_insert=True)
        existing: dict[uuid.UUID, Stage] = {}
    else:
        found = Pipeline.objects.select_for_update().filter(id=pipeline_id).first()
        if found is None:
            raise Problem("not_found")
        pipeline = found
        pipeline.name_en, pipeline.name_ar = name_en.strip(), name_ar.strip()
        pipeline.save(update_fields=["name_en", "name_ar"])
        existing = {
            s.id: s for s in Stage.objects.select_for_update().filter(pipeline=pipeline, archived_at__isnull=True)
        }
    kept: set[uuid.UUID] = set()
    for position, (raw, spec) in enumerate(zip(stages, specs, strict=True)):
        stage_id = raw.get("id")
        stage = existing.get(uuid.UUID(str(stage_id))) if stage_id else None
        if stage_id and stage is None:
            raise invalid([FieldError(f"stages[{position}].id", "not_found")])
        if stage is None:
            stage = Stage(pipeline=pipeline)
        elif stage.outcome != spec.outcome and Opportunity.objects.filter(stage=stage).exists():
            raise invalid([FieldError(f"stages[{position}].outcome", "in_use")])  # history would change meaning
        stage.name_en, stage.name_ar, stage.position = spec.name_en.strip(), spec.name_ar.strip(), position
        stage.probability, stage.outcome = spec.probability, spec.outcome
        stage.save()
        kept.add(stage.id)
    for stage in existing.values():
        if stage.id in kept:
            continue
        if Opportunity.objects.filter(stage=stage, stage__outcome="open").exists():
            raise Problem("conflict.in_use", "Move the open opportunities out of this stage first.")
        stage.archived_at = clock.now()
        stage.save(update_fields=["archived_at"])
    if is_default and not pipeline.is_default:
        Pipeline.objects.filter(is_default=True).update(is_default=False)
        pipeline.is_default = True
        pipeline.save(update_fields=["is_default"])
    audit.record(
        "crm.pipeline.saved", "pipeline", pipeline.id,
        {"name_en": pipeline.name_en, "stages": [s.name_en or s.name_ar for s in specs]}, actor_id=actor.identity_id,
    )  # fmt: skip
    return next(p for p in list_pipelines() if p.id == pipeline.id)


# sources -----------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class SourceView:
    id: uuid.UUID
    name_en: str
    name_ar: str
    archived: bool


def list_sources() -> list[SourceView]:
    ensure_defaults()
    return [
        SourceView(s.id, s.name_en, s.name_ar, s.archived_at is not None)
        for s in LeadSource.objects.order_by("name_en", "id")
    ]


def save_source(
    actor: Actor, source_id: uuid.UUID | None, *, name_en: str, name_ar: str, archived: bool = False
) -> SourceView:
    if not (name_en.strip() or name_ar.strip()):
        raise invalid([FieldError("name_en", "name_required")])
    source = LeadSource() if source_id is None else LeadSource.objects.filter(id=source_id).first()
    if source is None:
        raise Problem("not_found")
    source.name_en, source.name_ar = name_en.strip(), name_ar.strip()
    source.archived_at = (source.archived_at or clock.now()) if archived else None
    source.save()
    audit.record("crm.source.saved", "lead_source", source.id, {"name_en": source.name_en}, actor_id=actor.identity_id)
    return SourceView(source.id, source.name_en, source.name_ar, source.archived_at is not None)


# custom fields ---------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class FieldView:
    id: uuid.UUID
    entity: str
    key: str
    kind: str
    label_en: str
    label_ar: str
    options: list[dict[str, str]]
    required: bool
    position: int
    archived: bool


def _field_view(d: CustomFieldDefinition) -> FieldView:
    return FieldView(
        d.id, d.entity, d.key, d.kind, d.label_en, d.label_ar, list(d.options), d.required, d.position,
        d.archived_at is not None,
    )  # fmt: skip


def list_fields(entity: str | None = None) -> list[FieldView]:
    queryset = CustomFieldDefinition.objects.order_by("entity", "position", "id")
    if entity:
        queryset = queryset.filter(entity=entity)
    return [_field_view(d) for d in queryset]


def save_field(actor: Actor, field_id: uuid.UUID | None, data: Mapping[str, Any]) -> FieldView:
    """Create or edit a definition. The key and kind are fixed once created (stored values depend on them)."""
    options = [
        {"value": str(o.get("value", "")), "en": str(o.get("en", ""))[:120], "ar": str(o.get("ar", ""))[:120]}
        for o in (data.get("options") or [])
        if isinstance(o, Mapping)
    ]
    if field_id is None:
        definition = CustomFieldDefinition(
            entity=str(data.get("entity")), key=str(data.get("key")), kind=str(data.get("kind"))
        )
        if (
            CustomFieldDefinition.objects.filter(entity=definition.entity, archived_at__isnull=True).count()
            >= MAX_PER_ENTITY
        ):
            raise invalid([FieldError("entity", "too_many_fields")])
    else:
        found = CustomFieldDefinition.objects.filter(id=field_id).first()
        if found is None:
            raise Problem("not_found")
        definition = found
    label_en, label_ar = str(data.get("label_en") or "").strip(), str(data.get("label_ar") or "").strip()
    errors = check_definition(definition.entity, definition.key, definition.kind, label_en, label_ar, options)
    if errors:
        raise invalid(errors)
    if field_id is not None and definition.kind == "select":
        dropped = {o["value"] for o in definition.options} - {o["value"] for o in options}
        if dropped:
            raise invalid([FieldError("options", "option_removed")])  # stored values would lose their label
    definition.label_en, definition.label_ar, definition.options = label_en, label_ar, options
    definition.required = bool(data.get("required", definition.required))
    definition.position = int(data.get("position", definition.position) or 0)
    archived = data.get("archived")
    if archived is not None:
        definition.archived_at = (definition.archived_at or clock.now()) if archived else None
    try:
        with transaction.atomic():
            definition.save()
    except IntegrityError:
        raise Problem("conflict.duplicate", errors=[{"field": "key", "code": "duplicate"}]) from None
    audit.record(
        "crm.custom_field.saved", "custom_field", definition.id,
        {"entity": definition.entity, "key": definition.key, "kind": definition.kind}, actor_id=actor.identity_id,
    )  # fmt: skip
    return _field_view(definition)


def specs(entity: str) -> list[FieldSpec]:
    return [
        FieldSpec(d.key, d.kind, d.required, tuple(o["value"] for o in d.options))
        for d in CustomFieldDefinition.objects.filter(entity=entity, archived_at__isnull=True)
    ]


def custom_values(entity: str, current: Mapping[str, Any] | None, sent: Mapping[str, Any] | None) -> dict[str, Any]:
    """Merge sent values into the current ones (null clears a field), validate, and return the stored form. Values
    of archived fields are kept untouched."""
    active = specs(entity)
    active_keys = {s.key for s in active}
    merged = dict(current or {})
    for key, value in (sent or {}).items():
        if value is None:
            merged.pop(key, None)
        else:
            merged[key] = value
    archived = {k: v for k, v in merged.items() if k not in active_keys and k not in (sent or {})}
    cleaned, errors = clean_values(active, {k: v for k, v in merged.items() if k not in archived})
    if errors:
        raise invalid(errors)
    return cleaned | archived
