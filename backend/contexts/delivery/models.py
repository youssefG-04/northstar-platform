"""Django discovers models in `<app>.models`; they live in the infrastructure layer (BACKEND_ARCHITECTURE §2)."""

from .infrastructure.models import (
    BudgetLine,
    Campaign,
    ClientReview,
    Deliverable,
    DeliverableComment,
    DeliverableType,
    DeliverableVersion,
    Milestone,
    Phase,
    Project,
    ProjectMember,
    ProjectTemplate,
    Risk,
    Task,
    TaskDependency,
    TaskSkill,
)

__all__ = [
    "BudgetLine",
    "Campaign",
    "ClientReview",
    "Deliverable",
    "DeliverableComment",
    "DeliverableType",
    "DeliverableVersion",
    "Milestone",
    "Phase",
    "Project",
    "ProjectMember",
    "ProjectTemplate",
    "Risk",
    "Task",
    "TaskDependency",
    "TaskSkill",
]
