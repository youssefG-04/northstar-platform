"""Timesheets on the approvals engine (S1.6a, FR-TIM-02): decided by anyone holding `time:approve` over the week
(the person's leaders, the managers of projects they worked on, account managers of those clients, operations);
never by its owner (SOD-1). Sending a week back needs a comment."""

import uuid

from contexts.approvals.application.registry import Subject, register_subject
from contexts.iam.policy import Actor

from .application import time
from .policies import TIME_APPROVE


def _approver(actor: Actor, permission: str, subject_id: uuid.UUID) -> bool:
    return time.approver(actor, subject_id)


def register() -> None:
    register_subject(Subject(
        request_type=time.REQUEST_TYPE, title_en="Timesheet", title_ar="سجل ساعات العمل",
        decisions=("approve", "reject"), comment_required=("reject",),
        default_steps=[{"rules": [f"permission:{TIME_APPROVE}"], "sla_hours": 48}],
        current_version=time.timesheet_version, on_decided=time.on_decided, can_decide=_approver,
        link=lambda i: f"/time?timesheet={i}", attributes_doc={"hours": "hours logged in the week"},
    ))  # fmt: skip
