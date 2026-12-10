"""Notification delivery: in-app rows plus e-mail in each recipient's language (BACKEND_ARCHITECTURE §9).
Idempotent per (recipient, event, kind), so a redelivered event never notifies twice."""

import uuid
from collections.abc import Iterable, Mapping
from typing import Any

from django.conf import settings

from contexts.iam.models import Membership
from kernel.emails import send_templated

from .models import Notification


def notify(
    recipients: Iterable[uuid.UUID | str],
    kind: str,
    params: Mapping[str, Any],
    *,
    event_id: uuid.UUID,
    link: str = "",
    email: bool = True,
) -> int:
    ids = list(dict.fromkeys(str(r) for r in recipients))
    members = list(Membership.objects.select_related("identity").filter(id__in=ids, status=Membership.Status.ACTIVE))
    told = set(
        Notification.objects.filter(event_id=event_id, kind=kind, recipient_id__in=[m.id for m in members])
        .values_list("recipient_id", flat=True)
    )  # fmt: skip
    members = [m for m in members if m.id not in told]  # heard already: no second row, no second e-mail
    created = Notification.objects.bulk_create(
        [Notification(recipient=m, kind=kind, params=dict(params), link=link, event_id=event_id) for m in members],
        ignore_conflicts=True,
    )
    if email:
        for member in members:
            language = member.identity.locale if member.identity.locale in ("en", "ar") else "en"
            app = settings.NS_PORTAL_URL if member.type == Membership.Type.CLIENT else settings.NS_FRONTEND_URL
            context = {**params, "link": f"{app}{link}"}
            send_templated([member.identity.email], kind.replace(".", "_"), context, language)  # type: ignore[arg-type]
    return len(created)
