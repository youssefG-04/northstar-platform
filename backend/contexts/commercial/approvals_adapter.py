"""Commercial approvals on the shared engine (S1.2): discount approval of proposals (L-7), agreement approval
(L-10) and the internal approval of change orders. The default chains keep S1.4's rule: anyone with the approve
permission over the record, never its submitter or author (SOD-1)."""

import uuid

from contexts.approvals.application.registry import Subject, register_subject
from contexts.iam.policy import Actor, can

from .application import agreements, proposals
from .infrastructure.models import Agreement, ChangeOrder, Proposal


def _can(model: type[Proposal] | type[Agreement] | type[ChangeOrder]):  # type: ignore[no-untyped-def]
    def decide(actor: Actor, permission: str, subject_id: uuid.UUID) -> bool:
        record = model.objects.filter(id=subject_id).first()
        return record is not None and can(actor, permission, record)

    return decide


def _version(model: type[Proposal] | type[Agreement] | type[ChangeOrder]):  # type: ignore[no-untyped-def]
    def version(subject_id: uuid.UUID) -> int | None:
        return model.objects.filter(id=subject_id).values_list("version_lock", flat=True).first()

    return version


def _change_order_link(change_order_id: uuid.UUID) -> str:
    agreement = ChangeOrder.objects.filter(id=change_order_id).values_list("agreement_id", flat=True).first()
    return f"/agreements/{agreement}" if agreement else "/agreements"


def register() -> None:
    register_subject(Subject(
        request_type=proposals.DISCOUNT_REQUEST, title_en="Proposal discount", title_ar="خصم عرض سعر",
        decisions=("approve", "return"), comment_required=("approve", "return"),  # L-7: a comment either way
        default_steps=[{"rules": [f"permission:{proposals.APPROVE}"], "sla_hours": 48}],
        current_version=_version(Proposal), on_decided=proposals.apply_review, can_decide=_can(Proposal),
        link=lambda i: f"/proposals/{i}", attributes_doc={"discount_bp": "overall discount (basis points)"},
    ))  # fmt: skip
    register_subject(Subject(
        request_type=agreements.AGREEMENT_REQUEST, title_en="Agreement", title_ar="اتفاقية",
        decisions=("approve", "return"), comment_required=("return",),
        default_steps=[{"rules": [f"permission:{agreements.APPROVE}"], "sla_hours": 72}],
        current_version=_version(Agreement), on_decided=agreements.apply_review, can_decide=_can(Agreement),
        link=lambda i: f"/agreements/{i}", attributes_doc={"total_minor": "agreement total"},
    ))  # fmt: skip
    register_subject(Subject(
        request_type=agreements.CHANGE_ORDER_REQUEST, title_en="Change order", title_ar="أمر تغيير",
        decisions=("approve", "reject"), comment_required=("reject",),
        default_steps=[{"rules": [f"permission:{agreements.APPROVE}"], "sla_hours": 48}],
        current_version=_version(ChangeOrder), on_decided=agreements.apply_change_review,
        can_decide=_can(ChangeOrder), link=_change_order_link,
        attributes_doc={"delta_total_minor": "change amount"},
    ))  # fmt: skip
