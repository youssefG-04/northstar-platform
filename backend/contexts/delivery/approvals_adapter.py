"""Delivery on the approvals engine (S1.5a): task quality approval (D-5) and deliverable internal review (D-6).
Both are decided by the project's manager, a leader above the person who did the work, or an organization-wide
assigner; never by that person (who is excluded on every request)."""

import uuid

from contexts.approvals.application.registry import Subject, register_subject
from contexts.iam.policy import Actor

from .application import deliverables, tasks
from .policies import TASKS_ASSIGN


def _task_approver(actor: Actor, permission: str, subject_id: uuid.UUID) -> bool:
    return tasks.quality_approver(actor, subject_id)


def _deliverable_approver(actor: Actor, permission: str, subject_id: uuid.UUID) -> bool:
    return deliverables.review_approver(actor, subject_id)


def register() -> None:
    register_subject(Subject(
        request_type=tasks.QUALITY_REQUEST, title_en="Task quality", title_ar="جودة مهمة",
        decisions=("approve", "return"), comment_required=("return",),
        default_steps=[{"rules": [f"permission:{TASKS_ASSIGN}"], "sla_hours": 48}],
        current_version=tasks.task_version, on_decided=tasks.on_quality_decided, can_decide=_task_approver,
        link=lambda i: f"/tasks/{i}",
    ))  # fmt: skip
    register_subject(Subject(
        request_type=deliverables.REVIEW_REQUEST, title_en="Deliverable review", title_ar="مراجعة مُخرَج",
        decisions=("approve", "return"), comment_required=("approve", "return"),  # D-6: a comment either way
        default_steps=[{"rules": [f"permission:{TASKS_ASSIGN}"], "sla_hours": 48}],
        current_version=deliverables.deliverable_lock, on_decided=deliverables.on_review_decided,
        can_decide=_deliverable_approver, link=lambda i: f"/deliverables/{i}",
    ))  # fmt: skip
