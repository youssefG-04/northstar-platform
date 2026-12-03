"""People's part in the approvals engine: the "manager" relation, and leave requests as a subject (S1.2)."""

import uuid

from contexts.approvals.application.registry import Subject, register_relation, register_subject
from contexts.iam.policy import Actor

from .application import leave
from .infrastructure.models import EmployeeProfile, LeaveRequest

# A-8: two stages by default: the line manager (else the team lead), then HR for leave over five days.
DEFAULT_LEAVE_CHAIN = [
    {"rules": ["manager", "team_lead"], "sla_hours": 48},
    {"rules": ["role:hr_manager"], "when": [{"field": "days", "op": "gt", "value": 5}], "sla_hours": 72},
]


def _manager(person: uuid.UUID) -> list[uuid.UUID]:
    manager = EmployeeProfile.objects.filter(membership_id=person).values_list("manager_id", flat=True).first()
    return [manager] if manager else []


def _version(request_id: uuid.UUID) -> int | None:
    return LeaveRequest.objects.filter(id=request_id).values_list("version", flat=True).first()


def _on_decided(actor: Actor, request_id: uuid.UUID, decision: str, comment: str) -> None:
    leave.on_decided(actor, request_id, decision, comment)


def register() -> None:
    register_relation("manager", _manager)
    register_subject(Subject(
        request_type=leave.REQUEST_TYPE, title_en="Leave", title_ar="إجازة", decisions=("approve", "reject"),
        comment_required=("reject",), default_steps=DEFAULT_LEAVE_CHAIN, current_version=_version,
        on_decided=_on_decided, link=lambda request_id: f"/leave?request={request_id}",
        attributes_doc={"days": "counted days", "paid": "1 when paid"},
    ))  # fmt: skip
