"""Skills, positions (with required skills) and seniorities (FR-PPL-01). Archived, never deleted."""

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from contexts.iam.policy import Actor
from kernel import audit, clock
from kernel.problems import Problem

from ..infrastructure.models import Position, PositionSkill, Seniority, Skill


def invalid(*pairs: tuple[str, str]) -> Problem:
    return Problem("validation.invalid", errors=[{"field": f, "code": c} for f, c in pairs])


def _names(data: Mapping[str, Any]) -> tuple[str, str]:
    en, ar = str(data.get("name_en") or "").strip()[:120], str(data.get("name_ar") or "").strip()[:120]
    if not (en or ar):
        raise invalid(("name_en", "name_required"))
    return en, ar


def _archive(row: Any, data: Mapping[str, Any]) -> None:
    if data.get("archived") is not None:
        row.archived_at = (row.archived_at or clock.now()) if data["archived"] else None


@dataclass(frozen=True)
class SkillView:
    id: uuid.UUID
    name_en: str
    name_ar: str
    category: str
    archived: bool


def list_skills() -> list[SkillView]:
    return [
        SkillView(s.id, s.name_en, s.name_ar, s.category, s.archived_at is not None)
        for s in Skill.objects.order_by("category", "name_en", "name_ar")
    ]


def save_skill(actor: Actor, skill_id: uuid.UUID | None, data: Mapping[str, Any]) -> SkillView:
    en, ar = _names(data)
    skill = Skill() if skill_id is None else Skill.objects.filter(id=skill_id).first()
    if skill is None:
        raise Problem("not_found")
    skill.name_en, skill.name_ar, skill.category = en, ar, str(data.get("category") or "").strip()[:80]
    _archive(skill, data)
    skill.save()
    audit.record("people.skill.saved", "skill", skill.id, {"name_en": en}, actor_id=actor.identity_id)
    return SkillView(skill.id, skill.name_en, skill.name_ar, skill.category, skill.archived_at is not None)


@dataclass(frozen=True)
class PositionView:
    id: uuid.UUID
    name_en: str
    name_ar: str
    required_skill_ids: list[uuid.UUID]
    archived: bool


def list_positions() -> list[PositionView]:
    links: dict[uuid.UUID, list[uuid.UUID]] = {}
    for link in PositionSkill.objects.all():
        links.setdefault(link.position_id, []).append(link.skill_id)
    return [
        PositionView(p.id, p.name_en, p.name_ar, links.get(p.id, []), p.archived_at is not None)
        for p in Position.objects.order_by("name_en", "name_ar")
    ]


def save_position(actor: Actor, position_id: uuid.UUID | None, data: Mapping[str, Any]) -> PositionView:
    en, ar = _names(data)
    raw: Sequence[Any] = data.get("required_skill_ids") or []
    try:
        skill_ids = list(dict.fromkeys(uuid.UUID(str(s)) for s in raw))
    except ValueError:
        raise invalid(("required_skill_ids", "invalid")) from None
    if Skill.objects.filter(id__in=skill_ids).count() != len(skill_ids):
        raise invalid(("required_skill_ids", "unknown_skill"))
    position = (
        Position() if position_id is None else Position.objects.select_for_update().filter(id=position_id).first()
    )
    if position is None:
        raise Problem("not_found")
    position.name_en, position.name_ar = en, ar
    _archive(position, data)
    position.save()
    PositionSkill.objects.filter(position=position).delete()
    PositionSkill.objects.bulk_create([PositionSkill(position=position, skill_id=s) for s in skill_ids])
    audit.record("people.position.saved", "position", position.id, {"name_en": en, "skills": len(skill_ids)},
                 actor_id=actor.identity_id)  # fmt: skip
    return next(p for p in list_positions() if p.id == position.id)


@dataclass(frozen=True)
class SeniorityView:
    id: uuid.UUID
    name_en: str
    name_ar: str
    rank: int
    archived: bool


def list_seniorities() -> list[SeniorityView]:
    return [
        SeniorityView(s.id, s.name_en, s.name_ar, s.rank, s.archived_at is not None)
        for s in Seniority.objects.order_by("rank", "name_en")
    ]


def save_seniority(actor: Actor, seniority_id: uuid.UUID | None, data: Mapping[str, Any]) -> SeniorityView:
    en, ar = _names(data)
    try:
        rank = int(data.get("rank") or 0)
    except (TypeError, ValueError):
        raise invalid(("rank", "invalid")) from None
    if not 0 <= rank <= 100:
        raise invalid(("rank", "invalid"))
    row = Seniority() if seniority_id is None else Seniority.objects.filter(id=seniority_id).first()
    if row is None:
        raise Problem("not_found")
    row.name_en, row.name_ar, row.rank = en, ar, rank
    _archive(row, data)
    row.save()
    audit.record("people.seniority.saved", "seniority", row.id, {"name_en": en}, actor_id=actor.identity_id)
    return SeniorityView(row.id, row.name_en, row.name_ar, row.rank, row.archived_at is not None)
