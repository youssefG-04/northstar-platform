"""The client's approval of deliverables (FR-DEL-04, J7), and the comments on them.

- Only a version approved internally goes to the client, and the decision is bound to that version (N-4): a changed
  asset needs a new request.
- Any of the client's portal users decides. Requesting changes needs a comment and opens the next version.
- Comments are internal unless their author says otherwise; what a client writes, the client can read (N-19).

Staff functions take an actor. Client functions take the company the portal resolved for the signed-in client user, and
return only what that company may see (SOD-8).
"""

import uuid
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from django.db.models import QuerySet

from contexts.files import services as files
from contexts.iam import directory
from contexts.iam.policy import Actor, scope_filter
from kernel import audit, clock, entitlements, outbox
from kernel.problems import Problem

from ..infrastructure.models import ClientReview, Deliverable, DeliverableComment, DeliverableVersion
from ..policies import CLIENT_APPROVALS
from .deliverables import open_next_version, readable
from .projects import invalid


@dataclass(frozen=True)
class CommentView:
    id: uuid.UUID
    number: int
    author_name: str
    from_client: bool
    body: str
    client_visible: bool
    created_at: datetime


@dataclass(frozen=True)
class ReviewView:
    id: uuid.UUID
    number: int
    message: str
    due_on: date | None
    status: str
    requested_by_name: str
    requested_at: datetime
    decided_by_name: str
    decided_at: datetime | None


@dataclass(frozen=True)
class ClientSide:
    """Everything between the agency and the client about one deliverable, for staff."""

    reviews: list[ReviewView]
    comments: list[CommentView]
    can_request: bool
    can_withdraw: bool


def _comments(rows: Iterable[DeliverableComment], *, staff_email: bool) -> list[CommentView]:
    found = list(rows)
    people = directory.members(c.author_id for c in found)
    clients = directory.clients(c.author_id for c in found)
    out = []
    for c in found:
        person = people.get(c.author_id)
        from_client = c.author_id in clients
        name = "" if person is None else person.name
        if person is not None and not from_client and not staff_email and name == person.email:
            name = ""  # a colleague without a name is shown by their address, which clients never see
        out.append(CommentView(c.id, c.number, name, from_client, c.body, c.client_visible, c.created_at))
    return out


# staff -------------------------------------------------------------------------------------------------------------


def _deliverable(actor: Actor, deliverable_id: uuid.UUID, *, lock: bool = False) -> Deliverable:
    rows = readable(actor).select_related("project")
    if lock:
        rows = rows.select_for_update(of=("self",))
    found: Deliverable | None = rows.filter(id=deliverable_id).first()
    if found is None:
        raise Problem("not_found")
    return found


def _may_request(actor: Actor, d: Deliverable) -> bool:
    return Deliverable.objects.filter(scope_filter(actor, CLIENT_APPROVALS, Deliverable), id=d.id).exists()


def client_side(actor: Actor, deliverable_id: uuid.UUID) -> ClientSide:
    d = _deliverable(actor, deliverable_id)
    reviews = list(ClientReview.objects.filter(deliverable=d).order_by("-requested_at"))
    people = directory.members([i for r in reviews for i in (r.requested_by_id, r.decided_by_id)])

    def name(i: uuid.UUID | None) -> str:
        return people[i].name if i in people else ""

    may = _may_request(actor, d)
    sent = any(r.number == d.current_version and r.status != "withdrawn" for r in reviews)
    return ClientSide(
        [ReviewView(r.id, r.number, r.message, r.due_on, r.status, name(r.requested_by_id), r.requested_at,
                    name(r.decided_by_id), r.decided_at) for r in reviews],
        _comments(DeliverableComment.objects.filter(deliverable=d).order_by("created_at"), staff_email=True),
        may and d.status == "approved" and d.project.company_id is not None and not sent and entitlements.has("portal"),
        may and any(r.status == "open" for r in reviews),
    )  # fmt: skip


def request_review(actor: Actor, deliverable_id: uuid.UUID, data: Mapping[str, Any]) -> ClientSide:
    """Send the current version to the client. It names the version the sender looked at (N-4)."""
    d = _deliverable(actor, deliverable_id, lock=True)
    if not _may_request(actor, d):
        raise Problem("policy.forbidden")
    if data["number"] != d.current_version:
        raise Problem("conflict.version_mismatch", extra={"current_version": d.current_version})
    if d.status != "approved":
        raise Problem("state.invalid_transition", "Only a version approved internally goes to the client.")
    if d.project.company_id is None:
        raise Problem("state.invalid_transition", "An internal project has no client.")
    if ClientReview.objects.filter(deliverable=d, number=d.current_version).exclude(status="withdrawn").exists():
        raise Problem("state.invalid_transition", "The client already has this version.")
    due: date | None = data.get("due_on")
    if due is not None and due < clock.now().date():
        raise invalid(("due_on", "in_the_past"))
    review = ClientReview(
        deliverable=d, number=d.current_version, message=str(data.get("message") or "").strip()[:5000], due_on=due,
        requested_by_id=actor.membership_id,
    )  # fmt: skip
    review.save(force_insert=True)
    audit.record("delivery.client_review.requested", "deliverable", d.id, {"version": d.current_version},
                 actor_id=actor.identity_id)  # fmt: skip
    outbox.emit("delivery.client_review_requested", {
        "company_id": str(d.project.company_id), "review_id": str(review.id), "title": d.title,
    })  # fmt: skip
    return client_side(actor, d.id)


def withdraw(actor: Actor, deliverable_id: uuid.UUID) -> ClientSide:
    d = _deliverable(actor, deliverable_id, lock=True)
    if not _may_request(actor, d):
        raise Problem("policy.forbidden")
    if not ClientReview.objects.filter(deliverable=d, status="open").update(status="withdrawn"):
        raise Problem("state.invalid_transition", "Nothing is waiting for the client.")
    audit.record("delivery.client_review.withdrawn", "deliverable", d.id, {}, actor_id=actor.identity_id)
    return client_side(actor, d.id)


def comment(actor: Actor, deliverable_id: uuid.UUID, body: str, *, client_visible: bool = False) -> ClientSide:
    d = _deliverable(actor, deliverable_id)
    if client_visible and not _may_request(actor, d):
        raise Problem("policy.forbidden", "Those who send work to the client write to the client.")
    if not body.strip():
        raise invalid(("body", "required"))
    _add_comment(d, d.current_version, actor, body, client_visible)
    review = ClientReview.objects.filter(deliverable=d).exclude(status="withdrawn").order_by("-requested_at").first()
    if client_visible and review is not None:
        outbox.emit("delivery.client_answered", {
            "company_id": str(d.project.company_id), "review_id": str(review.id), "title": d.title,
        })  # fmt: skip
    return client_side(actor, d.id)


def _add_comment(d: Deliverable, number: int, actor: Actor, body: str, client_visible: bool) -> None:
    """The comment's text stays with the deliverable; the audit log records who wrote one, and for whom."""
    row = DeliverableComment(deliverable=d, number=number, author_id=actor.membership_id, body=body.strip()[:5000],
                             client_visible=client_visible)  # fmt: skip
    row.save(force_insert=True)
    audit.record("delivery.deliverable.commented", "deliverable", d.id,
                 {"comment": str(row.id), "version": number, "client_visible": client_visible},
                 actor_id=actor.identity_id)  # fmt: skip


# the client (SOD-8) ------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class ClientItem:
    id: uuid.UUID
    number: int
    title: str
    due_on: date | None
    status: str
    requested_at: datetime
    decided_at: datetime | None


@dataclass(frozen=True)
class ClientItemDetail:
    item: ClientItem
    project_name: str
    message: str
    requested_by_name: str
    decided_by_name: str
    link: str
    file_name: str
    file_type: str
    comments: list[CommentView]


def _of(company_id: uuid.UUID) -> QuerySet[ClientReview]:
    return ClientReview.objects.filter(deliverable__project__company_id=company_id).exclude(status="withdrawn")


def _item(r: ClientReview) -> ClientItem:
    return ClientItem(r.id, r.number, r.deliverable.title, r.due_on, r.status, r.requested_at, r.decided_at)


def for_client(company_id: uuid.UUID, *, waiting: bool) -> list[ClientItem]:
    rows = _of(company_id).select_related("deliverable")
    if waiting:
        return [_item(r) for r in rows.filter(status="open").order_by("due_on", "requested_at")[:200]]
    return [_item(r) for r in rows.exclude(status="open").order_by("-decided_at")[:50]]


def _client_review(company_id: uuid.UUID, review_id: uuid.UUID, *, lock: bool = False) -> ClientReview:
    rows = _of(company_id).select_related("deliverable__project")
    if lock:
        rows = rows.select_for_update(of=("self",))
    found = rows.filter(id=review_id).first()
    if found is None:
        raise Problem("not_found")
    return found


def client_detail(company_id: uuid.UUID, review_id: uuid.UUID) -> ClientItemDetail:
    r = _client_review(company_id, review_id)
    version = DeliverableVersion.objects.get(deliverable=r.deliverable, number=r.number)
    name, kind = files.described([version.file_id]).get(version.file_id, ("", "")) if version.file_id else ("", "")
    people = directory.members([r.requested_by_id, r.decided_by_id])
    asked = people.get(r.requested_by_id)
    decided = people.get(r.decided_by_id) if r.decided_by_id else None
    comments = DeliverableComment.objects.filter(deliverable=r.deliverable, client_visible=True).order_by("created_at")
    return ClientItemDetail(
        _item(r), r.deliverable.project.name, r.message,
        asked.name if asked is not None and asked.name != asked.email else "", decided.name if decided else "",
        version.link, name, kind, _comments(comments, staff_email=False),
    )  # fmt: skip


def client_file(actor: Actor, company_id: uuid.UUID, review_id: uuid.UUID) -> str:
    r = _client_review(company_id, review_id)
    file_id = DeliverableVersion.objects.values_list("file_id", flat=True).get(
        deliverable=r.deliverable, number=r.number
    )
    if file_id is None:
        raise Problem("not_found")
    return files.published_url(actor, file_id)


def client_comment(actor: Actor, company_id: uuid.UUID, review_id: uuid.UUID, body: str) -> ClientItemDetail:
    r = _client_review(company_id, review_id)
    if not body.strip():
        raise invalid(("comment", "required"))
    _add_comment(r.deliverable, r.number, actor, body, True)
    _tell("delivery.client_commented", r, actor)
    return client_detail(company_id, review_id)


def client_decide(
    actor: Actor, company_id: uuid.UUID, review_id: uuid.UUID, *, number: int, approve: bool, text: str
) -> ClientItemDetail:
    """N-4: the decision names the version the client looked at, and stays with it."""
    r = _client_review(company_id, review_id, lock=True)
    d = Deliverable.objects.select_for_update().get(id=r.deliverable_id)
    if r.status != "open":
        raise Problem("state.invalid_transition", "This was already decided.")
    if number != r.number or r.number != d.current_version:
        raise Problem("conflict.version_mismatch", extra={"current_version": r.number, "rule": "N-4"})
    if not approve and not text.strip():
        raise invalid(("comment", "required"))
    if text.strip():
        _add_comment(d, r.number, actor, text, True)
    r.status = "approved" if approve else "changes_requested"
    r.decided_by_id, r.decided_at = actor.membership_id, clock.now()
    r.save()
    if not approve:
        open_next_version(d)
    audit.record(f"delivery.client_review.{r.status}", "deliverable", d.id, {"version": r.number},
                 actor_id=actor.identity_id)  # fmt: skip
    _tell("delivery.client_decided", r, actor)
    return client_detail(company_id, review_id)


def _tell(event: str, r: ClientReview, actor: Actor) -> None:
    """The person who asked, and the one who made it."""
    outbox.emit(event, {
        "recipients": sorted({str(r.requested_by_id), str(r.deliverable.contributor_id)}), "status": r.status,
        "title": r.deliverable.title, "deliverable_id": str(r.deliverable_id),
    })  # fmt: skip


def any_client_approval() -> bool:
    """The onboarding activation checklist (workflow 2.5): a first deliverable approved by the client in the portal."""
    return ClientReview.objects.filter(status="approved").exists()
