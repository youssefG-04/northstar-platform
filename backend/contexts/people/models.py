"""Django discovers models in `<app>.models`; they live in the infrastructure layer (BACKEND_ARCHITECTURE §2)."""

from .infrastructure.models import (
    Compensation,
    EmployeeProfile,
    Holiday,
    Position,
    PositionSkill,
    ProfileSkill,
    Seniority,
    Skill,
    WorkWeekPolicy,
)

__all__ = [
    "Compensation",
    "EmployeeProfile",
    "Holiday",
    "Position",
    "PositionSkill",
    "ProfileSkill",
    "Seniority",
    "Skill",
    "WorkWeekPolicy",
]
