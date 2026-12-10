"""The onboarding wizard (S1.12 part 4; S-02, journey J1): its steps, the template packs and the activation
checklist, for whoever manages the organization's settings (Owners and Agency Admins)."""

from dataclasses import asdict
from datetime import datetime
from typing import Any, Literal

from django.http import HttpRequest
from ninja import Router, Schema

from contexts.iam import policy

from ..application import onboarding

router = Router(tags=["onboarding"])
SETTINGS = "org.settings:manage"
StepKey = Literal["entity", "pack", "import", "invites", "integrations"]
PackKey = Literal["social", "creative", "full"]


class Named(Schema):
    en: str
    ar: str


class PackOut(Schema):
    key: PackKey
    name_en: str
    name_ar: str
    description_en: str
    description_ar: str
    services: list[Named]
    roles: list[Named]
    deliverable_types: list[Named]
    templates: int


class ActivationOut(Schema):
    approved_week: bool
    agreement_invoice: bool
    client_approval: bool


class Created(Schema):
    skills: int = 0
    positions: int = 0
    job_roles: int = 0
    deliverable_types: int = 0
    services: int = 0
    templates: int = 0


class OnboardingOut(Schema):
    steps: dict[StepKey, Literal["done", "skipped", "open"]]
    pack: PackKey | Literal[""]
    pack_applied_at: datetime | None
    created: Created
    finished_at: datetime | None
    activation: ActivationOut
    packs: list[PackOut]


class PackIn(Schema):
    pack: PackKey


class MarkIn(Schema):
    mark: Literal["done", "skipped", "open"]


def shown(view: onboarding.StateView) -> dict[str, Any]:
    out = asdict(view)
    out["packs"] = [
        {**p, **{k: [{"en": en, "ar": ar} for en, ar in p[k]] for k in ("services", "roles", "deliverable_types")}}
        for p in out["packs"]
    ]
    return out


@router.get("/onboarding", response=OnboardingOut)
@policy.permission(SETTINGS)
def get_onboarding(request: HttpRequest) -> Any:
    return shown(onboarding.state())


@router.post("/onboarding/pack", response=OnboardingOut)
@policy.permission(SETTINGS)
def apply_pack(request: HttpRequest, payload: PackIn) -> Any:
    return shown(onboarding.apply_pack(policy.current_actor(request), payload.pack))


@router.put("/onboarding/steps/{step}", response=OnboardingOut)
@policy.permission(SETTINGS)
def mark_step(request: HttpRequest, step: StepKey, payload: MarkIn) -> Any:
    return shown(onboarding.mark(policy.current_actor(request), step, payload.mark))


@router.post("/onboarding/finish", response=OnboardingOut)
@policy.permission(SETTINGS)
def finish(request: HttpRequest) -> Any:
    return shown(onboarding.finish(policy.current_actor(request)))
