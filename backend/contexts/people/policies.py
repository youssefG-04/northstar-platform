"""Scopes and sensitive classes for people records (USER_ROLES §3, §6; ADR-0029; ST-AUTHZ-05).

Profiles follow the person's place in the organization: O is oneself; T and D reach the people whose home unit is
below a unit the reader leads; P (assigned projects) for profiles is defined by delivery (oneself and colleagues on
one's projects); for pay and leave it stays oneself.
Compensation is a separate resource: `people.compensation` and the `COMP` class, both.
"""

from collections.abc import Callable

from django.db.models import Q

from contexts.iam.policy import Actor, register_field_classes, register_scope
from contexts.org.application import scopes

from .infrastructure.models import Compensation, EmployeeProfile, LeaveRequest

PROFILES_READ = "people.profiles:read"
PROFILES_MANAGE = "people.profiles:manage"
SKILLS_MANAGE = "people.development:manage"
COMP_READ = "people.compensation:read"
COMP_MANAGE = "people.compensation:manage"
CALENDAR_MANAGE = "org.settings:manage"

PERSONAL_FIELDS = (
    "birth_date", "personal_email", "personal_phone", "address", "emergency_contact_name", "emergency_contact_phone",
    "national_id", "passport_number",
)  # fmt: skip
register_field_classes("employee_profile", dict.fromkeys(PERSONAL_FIELDS, "PERS"))


def _rule(scope: str) -> Callable[[Actor], Q]:
    def rule(actor: Actor) -> Q:
        return scopes.people(actor, scope)

    return rule


for _scope in ("O", "T", "D", "P"):
    if _scope != "P":  # P for profiles (colleagues on one's projects) is defined by delivery, which knows projects
        register_scope(EmployeeProfile, _scope, _rule(_scope))
    register_scope(Compensation, _scope, _rule("O" if _scope == "P" else _scope))
    register_scope(LeaveRequest, _scope, _rule("O" if _scope == "P" else _scope))
