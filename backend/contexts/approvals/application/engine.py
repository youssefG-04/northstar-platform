"""The approvals engine (S1.2; A-7, A-8, SOD-1).

A request snapshots the chain in force for its type, keeps the steps that apply to its attributes, and runs them in
order. Each step resolves its approvers when it becomes pending (the first rule of the step that finds anyone other
than the requester and the excluded); permission rules are evaluated live against the subject. A step with nobody
falls back to the policy's fallback rule; with nobody at all the request cannot be submitted. The decision is bound
to the subject version that was submitted. Self-decision is refused here and by a database constraint.
"""

import uuid
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from django.db import IntegrityError, transaction
from django.db.models import Q

from contexts.iam import directory
from contexts.iam.policy import Actor
from contexts.org.application import queries as org
from kernel import audit, clock, outbox
from kernel.problems import Problem

from ..domain.chains import ChainError, StepSpec, applicable, check_decision, check_rule, parse_steps, serialize
from ..infrastructure.models import ApprovalPolicy, ApprovalRequest, ApprovalStep
from . import registry

EPOCH = datetime(2000, 1, 1, tzinfo=UTC)
OUTCOME = {"approve": "approved", "reject": "rejected", "return": "returned"}


def invalid(field: str, code: str) -> Problem:
    return Problem("validation.invalid", errors=[{"field": field, "code": code}])


# policies ----------------------------------------------------------------------------------------------------------


def policy_in_force(request_type: str, at: datetime | None = None) -> ApprovalPolicy:
    """The chain in force for a request type; the subject's default chain is installed on first use."""
    moment = at or clock.now()
    policy = (
        ApprovalPolicy.objects.filter(request_type=request_type, valid_from__lte=moment).order_by("-valid_from").first()
    )
    if policy is not None:
        return policy
    default = registry.subject(request_type).default_steps
    try:
        with transaction.atomic():
            return ApprovalPolicy.objects.create(request_type=request_type, valid_from=EPOCH, steps=list(default))
    except IntegrityError:
        found = ApprovalPolicy.objects.filter(request_type=request_type, valid_from=EPOCH).first()
        if found is None:
            raise
        return found


@dataclass(frozen=True)
class PolicyView:
    id: uuid.UUID
    request_type: str
    title_en: str
    title_ar: str
    valid_from: datetime
    steps: list[dict[str, Any]]
    fallback: str
    in_force: bool


def list_policies() -> list[PolicyView]:
    now = clock.now()
    out = []
    for request_type, subject in sorted(registry.subjects().items()):
        current = policy_in_force(request_type)
        for p in ApprovalPolicy.objects.filter(request_type=request_type).order_by("valid_from"):
            out.append(PolicyView(p.id, request_type, subject.title_en, subject.title_ar, p.valid_from, p.steps,
                                  p.fallback, p.id == current.id or p.valid_from > now))  # fmt: skip
    return out


def add_policy(actor: Actor, request_type: str, valid_from: datetime, steps: list[Mapping[str, Any]],
               fallback: str) -> PolicyView:  # fmt: skip
    """A new chain from a future moment. Requests already submitted keep the chain they started with."""
    if request_type not in registry.subjects():
        raise invalid("request_type", "invalid_choice")
    if valid_from <= clock.now():
        raise invalid("valid_from", "must_be_future")
    try:
        parsed = parse_steps(steps)
        check_rule(fallback)
    except ChainError as exc:
        raise invalid("steps", str(exc)) from None
    try:
        with transaction.atomic():
            policy = ApprovalPolicy.objects.create(request_type=request_type, valid_from=valid_from,
                                                   steps=serialize(parsed), fallback=fallback,
                                                   created_by_id=actor.membership_id)  # fmt: skip
    except IntegrityError:
        raise Problem("conflict.duplicate", errors=[{"field": "valid_from", "code": "duplicate"}]) from None
    audit.record("approvals.policy.added", "approval_policy", policy.id,
                 {"request_type": request_type, "valid_from": valid_from.isoformat(), "steps": policy.steps},
                 actor_id=actor.identity_id)  # fmt: skip
    return next(p for p in list_policies() if p.id == policy.id)


# resolving approvers -------------------------------------------------------------------------------------------


def _home_unit(person: uuid.UUID) -> uuid.UUID | None:
    return org.home_units([person]).get(person)


def _resolve(rule: str, requester: uuid.UUID) -> list[uuid.UUID]:
    kind, _, arg = rule.partition(":")
    if kind == "person":
        try:
            return [uuid.UUID(arg)]
        except ValueError:
            return []
    if kind == "role":
        return sorted(directory.holders_of_role(arg))
    if kind == "manager":
        resolver = registry.relation("manager")
        return resolver(requester) if resolver else []
    home = _home_unit(requester)
    if home is None:
        return []
    chain = org.ancestry(home)  # root department ... home unit
    if kind == "team_lead":
        # The leaders of one's own unit; a leader asks the leaders of the unit above.
        for unit in reversed(chain):
            leaders = [m for m in org.leaders_of(unit) if m != requester]
            if leaders:
                return leaders
        return []
    if kind == "department_head" and chain:
        return [m for m in org.leaders_of(chain[0]) if m != requester]
    return []


def _eligible_people(ids: Iterable[uuid.UUID], requester: uuid.UUID, excluded: set[uuid.UUID]) -> list[uuid.UUID]:
    wanted = [i for i in dict.fromkeys(ids) if i != requester and i not in excluded]
    active = directory.active_staff(wanted)
    return [i for i in wanted if i in active]


def _activate(request: ApprovalRequest, step: ApprovalStep, spec: StepSpec, fallback: str) -> None:
    """Resolve a step's approvers now and make it pending (notifying them)."""
    excluded = {uuid.UUID(str(x)) for x in request.excluded}
    chosen_rule, approvers = spec.rules[0], list[uuid.UUID]()
    for rule in spec.rules:
        if rule.startswith("permission:"):
            chosen_rule, approvers = rule, []
            break
        found = _eligible_people(_resolve(rule, request.requester_id), request.requester_id, excluded)
        if found:
            chosen_rule, approvers = rule, found
            break
    else:
        found = _eligible_people(_resolve(fallback, request.requester_id), request.requester_id, excluded)
        if not found:
            raise Problem("approvals.no_approver", "Nobody can approve this request: set up the approval chain.")
        chosen_rule, approvers = fallback, found
    step.rule, step.approvers, step.status = chosen_rule, [str(a) for a in approvers], "pending"
    step.due_at = clock.now() + timedelta(hours=spec.sla_hours) if spec.sla_hours else None
    step.save()
    outbox.emit("approvals.step_pending", {
        "request_id": str(request.id), "request_type": request.request_type, "summary": request.summary,
        "approvers": step.approvers, "link": registry.subject(request.request_type).link(request.subject_id),
    })  # fmt: skip


# requests --------------------------------------------------------------------------------------------------------


def submit(
    request_type: str, subject_id: uuid.UUID, *, version: int, requester: uuid.UUID, summary: str,
    summary_ar: str = "", attributes: Mapping[str, Any] | None = None, excluded: Iterable[uuid.UUID] = (),
) -> ApprovalRequest:  # fmt: skip
    """Open a request for a subject version (an earlier pending request for the subject is cancelled first)."""
    cancel(request_type, subject_id)
    policy = policy_in_force(request_type)
    try:
        steps = applicable(parse_steps(policy.steps), attributes or {})
    except ChainError as exc:
        raise Problem("approvals.no_approver", f"The approval chain cannot be used ({exc}).") from None
    request = ApprovalRequest.objects.create(
        request_type=request_type, subject_id=subject_id, subject_version=version, summary=summary[:300],
        summary_ar=(summary_ar or summary)[:300],
        attributes=dict(attributes or {}), requester_id=requester,
        excluded=[str(x) for x in dict.fromkeys(excluded) if x != requester], policy=policy,
    )  # fmt: skip
    rows = [ApprovalStep(request=request, position=i, rule=s.rules[0], requester_id=requester)
            for i, s in enumerate(steps)]  # fmt: skip
    ApprovalStep.objects.bulk_create(rows)
    _activate(request, rows[0], steps[0], policy.fallback)
    audit.record("approvals.request.submitted", "approval_request", request.id,
                 {"request_type": request_type, "subject_id": str(subject_id), "version": version,
                  "steps": [s.rule for s in rows]})  # fmt: skip
    return request


def cancel(request_type: str, subject_id: uuid.UUID) -> None:
    """Withdraw the pending request of a subject (the subject was withdrawn, or a new version replaces it)."""
    for request in ApprovalRequest.objects.select_for_update().filter(
        request_type=request_type, subject_id=subject_id, status="pending"
    ):
        request.status, request.decided_at = "cancelled", clock.now()
        request.save(update_fields=["status", "decided_at"])
        ApprovalStep.objects.filter(request=request, status__in=("pending", "waiting")).update(status="cancelled")
        audit.record("approvals.request.cancelled", "approval_request", request.id, {})


def _eligible(actor: Actor, request: ApprovalRequest, step: ApprovalStep) -> bool:
    me = actor.membership_id
    if me == request.requester_id or str(me) in request.excluded:
        return False
    if step.rule.startswith("permission:"):
        decide = registry.subject(request.request_type).can_decide
        return bool(decide and decide(actor, step.rule.split(":", 1)[1], request.subject_id))
    return str(me) in step.approvers


def decide(actor: Actor, request_id: uuid.UUID, *, decision: str, comment: str) -> ApprovalRequest:
    request = ApprovalRequest.objects.select_for_update().filter(id=request_id).first()
    if request is None or not _visible(actor, request):
        raise Problem("not_found")
    return _decide(actor, request, decision=decision, comment=comment)


def decide_subject(actor: Actor, request_type: str, subject_id: uuid.UUID, *, decision: str, comment: str) -> None:
    """For a context's own review endpoint: decide the pending request of a subject."""
    request = (
        ApprovalRequest.objects.select_for_update()
        .filter(request_type=request_type, subject_id=subject_id, status="pending")
        .first()
    )
    if request is None:
        raise Problem("state.invalid_transition", "Nothing is waiting for a decision.")
    _decide(actor, request, decision=decision, comment=comment)


def _decide(actor: Actor, request: ApprovalRequest, *, decision: str, comment: str) -> ApprovalRequest:
    if request.status != "pending":
        raise Problem("state.invalid_transition", "This request has already been decided.")
    if actor.membership_id == request.requester_id or str(actor.membership_id) in request.excluded:
        raise Problem("policy.sod_violation", "You cannot decide your own request.", extra={"rule": "SOD-1"})
    step = ApprovalStep.objects.select_for_update().get(request=request, position=request.current_step)
    if not _eligible(actor, request, step):
        raise Problem("policy.forbidden", "This step is waiting for someone else.")
    subject = registry.subject(request.request_type)
    try:
        check_decision(decision, subject.decisions, comment, subject.comment_required)
    except ChainError as exc:
        raise invalid("comment" if str(exc) == "comment_required" else "decision", str(exc)) from None
    if subject.current_version(request.subject_id) != request.subject_version:
        raise Problem("conflict.version_mismatch", "The item changed after it was submitted; it needs a new request.")
    now = clock.now()
    step.status, step.decided_by_id, step.comment, step.decided_at = (
        OUTCOME[decision], actor.membership_id, comment.strip()[:5000], now,
    )  # fmt: skip
    step.save()  # the database refuses a self-decision even if a check above were bypassed
    audit.record(f"approvals.step.{step.status}", "approval_request", request.id,
                 {"position": step.position, "rule": step.rule, "comment": step.comment},
                 actor_id=actor.identity_id)  # fmt: skip
    following = ApprovalStep.objects.filter(request=request, position=step.position + 1).first()
    if decision == "approve" and following is not None:
        request.current_step = following.position
        request.save(update_fields=["current_step"])
        policy = request.policy or policy_in_force(request.request_type)
        specs = applicable(parse_steps(policy.steps), request.attributes)
        _activate(request, following, specs[following.position], policy.fallback)
        return request
    request.status, request.decided_at = OUTCOME[decision], now
    request.save(update_fields=["status", "decided_at"])
    ApprovalStep.objects.filter(request=request, status="waiting").update(status="skipped")
    subject.on_decided(actor, request.subject_id, decision, comment.strip())
    outbox.emit("approvals.decided", {
        "request_id": str(request.id), "request_type": request.request_type, "status": request.status,
        "summary": request.summary, "requester": str(request.requester_id), "link": subject.link(request.subject_id),
    })  # fmt: skip
    return request


# reading ---------------------------------------------------------------------------------------------------------


def _visible(actor: Actor, request: ApprovalRequest) -> bool:
    """Participants only: the requester, anyone who was or is an approver, anyone eligible now."""
    me = str(actor.membership_id)
    if request.requester_id == actor.membership_id:
        return True
    steps = list(ApprovalStep.objects.filter(request=request))
    if any(me in s.approvers or s.decided_by_id == actor.membership_id for s in steps):
        return True
    current = next((s for s in steps if s.position == request.current_step), None)
    return bool(request.status == "pending" and current and _eligible(actor, request, current))


@dataclass(frozen=True)
class StepView:
    position: int
    rule: str
    status: str
    approvers: list[str]
    decided_by: str
    comment: str
    decided_at: datetime | None
    due_at: datetime | None


@dataclass(frozen=True)
class RequestView:
    id: uuid.UUID
    request_type: str
    title_en: str
    title_ar: str
    subject_id: uuid.UUID
    summary: str
    summary_ar: str
    status: str
    requester: str
    created_at: datetime
    decided_at: datetime | None
    link: str
    decisions: list[str]
    comment_required: list[str]
    can_decide: bool
    steps: list[StepView]


def _views(actor: Actor, requests: list[ApprovalRequest]) -> list[RequestView]:
    steps = list(ApprovalStep.objects.filter(request__in=requests).order_by("position"))
    ids: set[uuid.UUID | None] = {r.requester_id for r in requests}
    for s in steps:
        ids |= {uuid.UUID(a) for a in s.approvers} | {s.decided_by_id}
    people = directory.members(ids)

    def name(mid: uuid.UUID | str | None) -> str:
        ref = people.get(uuid.UUID(str(mid))) if mid else None
        return ref.name if ref else ""

    out = []
    for r in requests:
        subject = registry.subject(r.request_type)
        mine = [s for s in steps if s.request_id == r.id]
        current = next((s for s in mine if s.position == r.current_step), None)
        out.append(RequestView(
            r.id, r.request_type, subject.title_en, subject.title_ar, r.subject_id, r.summary,
            r.summary_ar or r.summary, r.status,
            name(r.requester_id), r.created_at, r.decided_at, subject.link(r.subject_id), list(subject.decisions),
            list(subject.comment_required),
            bool(r.status == "pending" and current and _eligible(actor, r, current)),
            [StepView(s.position, s.rule, s.status, [name(a) for a in s.approvers], name(s.decided_by_id), s.comment,
                      s.decided_at, s.due_at) for s in mine],
        ))  # fmt: skip
    return out


def inbox(actor: Actor) -> list[RequestView]:
    """Requests waiting for this person now (named approver, or holder of the permission over the record)."""
    me = str(actor.membership_id)
    candidates = list(
        ApprovalRequest.objects.filter(status="pending")
        .filter(
            Q(steps__status="pending") & (Q(steps__approvers__contains=[me]) | Q(steps__rule__startswith="permission:"))
        )
        .exclude(requester_id=actor.membership_id)
        .distinct()
        .order_by("created_at")[:500]
    )
    current = {s.request_id: s for s in ApprovalStep.objects.filter(request__in=candidates, status="pending")}
    waiting = [r for r in candidates if r.id in current and _eligible(actor, r, current[r.id])]
    return _views(actor, waiting[:200])


def mine(actor: Actor) -> list[RequestView]:
    rows = list(ApprovalRequest.objects.filter(requester_id=actor.membership_id).order_by("-created_at")[:200])
    return _views(actor, rows)


def can_see(actor: Actor, request_id: uuid.UUID) -> bool:
    request = ApprovalRequest.objects.filter(id=request_id).first()
    return request is not None and _visible(actor, request)


def get(actor: Actor, request_id: uuid.UUID) -> RequestView:
    request = ApprovalRequest.objects.filter(id=request_id).first()
    if request is None or not _visible(actor, request):
        raise Problem("not_found")
    return _views(actor, [request])[0]


def history(request_type: str, subject_id: uuid.UUID) -> list[ApprovalRequest]:
    """A subject's requests, newest first (for the subject's own screen)."""
    return list(
        ApprovalRequest.objects.filter(request_type=request_type, subject_id=subject_id).order_by("-created_at")
    )


def pending_ids(request_type: str, subject_ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, uuid.UUID]:
    """The requests waiting for a decision, by subject."""
    rows = ApprovalRequest.objects.filter(request_type=request_type, subject_id__in=set(subject_ids), status="pending")
    return dict(rows.values_list("subject_id", "id"))


def remind_overdue(now: datetime) -> int:
    """Daily (with the platform scheduler): one reminder per overdue step."""
    count = 0
    for step in ApprovalStep.objects.filter(status="pending", due_at__lt=now, reminded_at__isnull=True).select_related(
        "request"
    ):
        outbox.emit("approvals.step_overdue", {"request_id": str(step.request_id), "approvers": step.approvers,
                                                "summary": step.request.summary})  # fmt: skip
        step.reminded_at = now
        step.save(update_fields=["reminded_at"])
        count += 1
    return count
