"""Scope rules for delivery records, and the P scope ("assigned projects", USER_ROLES §6) of other contexts.

Projects: P = the projects one manages or belongs to; T and D = projects owned by a unit below one's leadership
(the manager's home unit), plus P; C = projects of one's client accounts, plus P. Tasks: O = assigned to oneself;
P, T, D and C = the tasks of those projects and one's own; T and D also reach the tasks of people placed below one's
leadership. Deliverables and campaigns follow their project (campaigns also their client account under C).

P scope elsewhere is defined here because only delivery knows project membership: the clients, agreements and
change orders of one's projects, and the profiles of the people one works with on them.
"""

from collections.abc import Callable

from django.db.models import Q

from contexts.iam.policy import Actor, register_scope
from contexts.org.application.queries import coverage, members_of

from .infrastructure.models import Campaign, Deliverable, Project, ProjectMember, Task

PROJECTS_READ = "delivery.projects:read"
PROJECTS_MANAGE = "delivery.projects:manage"
TASKS_READ = "delivery.tasks:read"
TASKS_ASSIGN = "delivery.tasks:assign"
TASKS_WORK = "delivery.tasks:work"
CLIENT_APPROVALS = "portal.approvals:manage"


def my_projects(actor: Actor) -> Q:
    """P for projects: managed by, or with, the actor."""
    member_of = ProjectMember.objects.filter(membership_id=actor.membership_id).values("project_id")
    return Q(manager_id=actor.membership_id) | Q(id__in=member_of)


def project_rule(scope: str) -> Callable[[Actor], Q]:
    def rule(actor: Actor) -> Q:
        if scope == "P":
            return my_projects(actor)
        if scope == "C":
            return Q(company__account_manager_id=actor.membership_id) | my_projects(actor)
        return Q(owning_unit_id__in=coverage(actor, scope).unit_ids) | my_projects(actor)

    return rule


def _tasks(scope: str) -> Callable[[Actor], Q]:
    def rule(actor: Actor) -> Q:
        mine = Q(assignee_id=actor.membership_id)
        if scope == "O":
            return mine
        query = mine | Q(project_id__in=Project.objects.filter(project_rule(scope)(actor)).values("id"))
        if scope in ("T", "D"):
            units = coverage(actor, scope).unit_ids
            query |= Q(team_id__in=units) | Q(assignee_id__in=members_of(units))
        return query

    return rule


def _deliverables(scope: str) -> Callable[[Actor], Q]:
    def rule(actor: Actor) -> Q:
        return Q(project_id__in=Project.objects.filter(project_rule(scope)(actor)).values("id"))

    return rule


def _campaigns(scope: str) -> Callable[[Actor], Q]:
    def rule(actor: Actor) -> Q:
        query = Q(project_id__in=Project.objects.filter(project_rule(scope)(actor)).values("id"))
        if scope == "C":
            query |= Q(company__account_manager_id=actor.membership_id)
        return query

    return rule


for _scope in ("P", "T", "D", "C"):
    register_scope(Project, _scope, project_rule(_scope))
    register_scope(Deliverable, _scope, _deliverables(_scope))
    register_scope(Campaign, _scope, _campaigns(_scope))
for _scope in ("O", "P", "T", "D", "C"):
    register_scope(Task, _scope, _tasks(_scope))


# P in other contexts -----------------------------------------------------------------------------------------


def _companies(actor: Actor) -> Q:
    return Q(id__in=Project.objects.filter(my_projects(actor)).values("company_id"))


def _agreements(actor: Actor) -> Q:
    return Q(id__in=Project.objects.filter(my_projects(actor)).values("agreement_id"))


def _change_orders(actor: Actor) -> Q:
    return Q(agreement_id__in=Project.objects.filter(my_projects(actor)).values("agreement_id"))


def _colleagues(actor: Actor) -> Q:
    """Profiles of oneself and the people on one's projects (managers and members)."""
    projects = Project.objects.filter(my_projects(actor))
    people = ProjectMember.objects.filter(project__in=projects).values("membership_id")
    return (
        Q(membership_id=actor.membership_id)
        | Q(membership_id__in=people)
        | Q(membership_id__in=projects.values("manager_id"))
    )


# By label: delivery defines these scopes without importing the other contexts' persistence.
register_scope("crm.company", "P", _companies)
register_scope("commercial.agreement", "P", _agreements)
register_scope("commercial.changeorder", "P", _change_orders)
register_scope("people.employeeprofile", "P", _colleagues)
