"""The onboarding wizard and template packs (S1.12 part 4; S-02, workflow 2.5, journey J1; ADR-0050).

The wizard keeps which steps the person marked done or skipped; some steps are found done from the organization's
records (a legal entity, a pack applied, someone invited). A pack is copied through each context's own use cases,
so every record is validated and audited as if typed in, and anything with the same English name already there is
kept and reused instead of duplicated.
"""

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from contexts.billing.application import invoices
from contexts.commercial.application import catalogue
from contexts.delivery.application import client_reviews, deliverables, projects
from contexts.finance.application import setup
from contexts.iam import directory
from contexts.iam.policy import Actor
from contexts.people.application import taxonomy
from contexts.resourcing.application import time
from kernel import audit, clock
from kernel.problems import Problem

from ..domain.packs import DELIVERABLE_TYPES, PACKS, ROLES, SERVICES, SKILLS, contents, template_phases
from ..domain.steps import ACTIVATION, MARKS, STEPS, complete
from ..infrastructure.models import Onboarding


@dataclass(frozen=True)
class PackView:
    key: str
    name_en: str
    name_ar: str
    description_en: str
    description_ar: str
    services: list[tuple[str, str]]
    roles: list[tuple[str, str]]
    deliverable_types: list[tuple[str, str]]
    templates: int


@dataclass(frozen=True)
class StateView:
    steps: dict[str, str]  # step -> "done" | "skipped" | "open"
    pack: str
    pack_applied_at: datetime | None
    created: dict[str, int]
    finished_at: datetime | None
    activation: dict[str, bool]
    packs: list[PackView] = field(default_factory=list)


def packs() -> list[PackView]:
    views = []
    for key, pack in PACKS.items():
        c = contents(key)
        views.append(
            PackView(
                key, pack.name_en, pack.name_ar, pack.description_en, pack.description_ar,
                [(SERVICES[s].name_en, SERVICES[s].name_ar) for s in c.services],
                [(ROLES[r][0], ROLES[r][1]) for r in c.roles],
                [(DELIVERABLE_TYPES[d][0], DELIVERABLE_TYPES[d][1]) for d in c.deliverable_types],
                len(c.services),
            )
        )  # fmt: skip
    return views


def _row(*, lock: bool = False) -> Onboarding:
    rows = Onboarding.objects.select_for_update() if lock else Onboarding.objects.all()
    row = rows.first()
    if row is None:
        row = Onboarding()
        row.save(force_insert=True)
    return row


def state() -> StateView:
    row = Onboarding.objects.first() or Onboarding()
    found = {"entity": bool(setup.list_entities()), "pack": bool(row.pack), "invites": directory.anyone_invited()}
    steps = {s: "done" if found.get(s) else str(row.marks.get(s) or "open") for s in STEPS}
    activation = {
        "approved_week": time.any_week_approved(),
        "agreement_invoice": invoices.any_issued_from_agreement(),
        "client_approval": client_reviews.any_client_approval(),
    }
    assert tuple(activation) == ACTIVATION
    return StateView(steps, row.pack, row.pack_applied_at, dict(row.created), row.finished_at, activation, packs())


def mark(actor: Actor, step: str, value: str) -> StateView:
    """Mark a step done or skipped, or open it again."""
    if step not in STEPS or value not in (*MARKS, "open"):
        raise Problem("validation.invalid", errors=[{"field": "step", "code": "onboarding.unknown_step"}])
    row = _row(lock=True)
    marks = dict(row.marks)
    if value == "open":
        marks.pop(step, None)
    else:
        marks[step] = value
    row.marks = marks
    row.save(update_fields=["marks"])
    audit.record("onboarding.step_marked", "onboarding", row.id, {"step": step, "mark": value},
                 actor_id=actor.identity_id)  # fmt: skip
    return state()


def finish(actor: Actor) -> StateView:
    found = state().steps
    if not complete(found):
        raise Problem("state.invalid_transition", "Mark every step done or skipped first.")
    row = _row(lock=True)
    if row.finished_at is None:
        row.finished_at, row.finished_by_id = clock.now(), actor.membership_id
        row.save(update_fields=["finished_at", "finished_by"])
        audit.record("onboarding.finished", "onboarding", row.id, {}, actor_id=actor.identity_id)
    return state()


def apply_pack(actor: Actor, key: str) -> StateView:
    """Copy a template pack into the organization, once. Records already there by English name are reused."""
    if key not in PACKS:
        raise Problem("validation.invalid", errors=[{"field": "pack", "code": "onboarding.unknown_pack"}])
    row = _row(lock=True)
    if row.pack:
        raise Problem("state.invalid_transition", "A template pack was already applied; edit its records instead.")
    created = _copy(actor, key)
    row.pack, row.pack_applied_at, row.pack_applied_by_id = key, clock.now(), actor.membership_id
    row.created = created
    row.save(update_fields=["pack", "pack_applied_at", "pack_applied_by", "created"])
    audit.record("onboarding.pack_applied", "onboarding", row.id, {"pack": key, **created}, actor_id=actor.identity_id)
    return state()


def _named(views: Any) -> dict[str, uuid.UUID]:
    return {str(v.name_en).strip().lower(): v.id for v in views if v.name_en}


def _copy(actor: Actor, key: str) -> dict[str, int]:
    c = contents(key)
    created = dict.fromkeys(("skills", "positions", "job_roles", "deliverable_types", "services", "templates"), 0)

    skills = _named(taxonomy.list_skills())
    for k in c.skills:
        en, ar, category = SKILLS[k]
        if en.lower() not in skills:
            skills[en.lower()] = taxonomy.save_skill(actor, None, {"name_en": en, "name_ar": ar,
                                                                   "category": category}).id  # fmt: skip
            created["skills"] += 1

    positions = _named(taxonomy.list_positions())
    roles = _named(catalogue.list_job_roles())
    for r in c.roles:
        en, ar, skill_keys = ROLES[r]
        if en.lower() not in positions:
            needed = [str(skills[SKILLS[s][0].lower()]) for s in skill_keys]
            taxonomy.save_position(actor, None, {"name_en": en, "name_ar": ar, "required_skill_ids": needed})
            created["positions"] += 1
        if en.lower() not in roles:
            roles[en.lower()] = catalogue.save_job_role(actor, None, {"name_en": en, "name_ar": ar}).id
            created["job_roles"] += 1

    def role_id(r: str) -> str:
        return str(roles[ROLES[r][0].lower()])

    types = _named(deliverables.list_types())
    for d in c.deliverable_types:
        en, ar, fields = DELIVERABLE_TYPES[d]
        if en.lower() not in types:
            specs = [{"key": k, "label_en": le, "label_ar": la, "kind": "long_text", "required": True}
                     for k, le, la in fields]  # fmt: skip
            deliverables.save_type(actor, None, {"name_en": en, "name_ar": ar, "fields": specs})
            created["deliverable_types"] += 1

    services = _named(catalogue.list_services())
    templates = _named(projects.list_templates())
    for s in c.services:
        spec = SERVICES[s]
        if spec.name_en.lower() not in services:
            services[spec.name_en.lower()] = catalogue.save_service(
                actor, None,
                {
                    "name_en": spec.name_en, "name_ar": spec.name_ar, "description_en": spec.description_en,
                    "description_ar": spec.description_ar, "category": spec.category, "unit": spec.unit,
                    "default_deliverables": [DELIVERABLE_TYPES[d][0] for d in spec.deliverables],
                    "effort": [{"job_role_id": role_id(r), "minutes_per_unit": m} for r, m in spec.effort],
                },
            ).id  # fmt: skip
            created["services"] += 1
        if spec.name_en.lower() not in templates:
            phases, milestones = template_phases(spec)
            for phase in phases:
                for task in phase["tasks"]:  # type: ignore[attr-defined]
                    task["job_role_id"] = role_id(str(task.pop("role")))
            projects.save_template(
                actor, None,
                {"name_en": spec.name_en, "name_ar": spec.name_ar, "service_id": str(services[spec.name_en.lower()]),
                 "phases": phases, "milestones": milestones},
            )  # fmt: skip
            created["templates"] += 1
    return created
