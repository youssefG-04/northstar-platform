"""Client decisions through a single-use link (proposals, change orders) until the client portal exists (S1.4
decision). The token carries the organization id (so the public endpoint can set the tenant context before any
query) and 256 random bits; only its SHA-256 is stored. A token works once and expires with the document."""

import base64
import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Literal

from django.conf import settings

from kernel import clock
from kernel.emails import send_templated
from kernel.problems import Problem
from kernel.tenancy import tenant_context

from ..infrastructure.models import AcceptanceToken


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def issue(*, target_type: str, target_id: uuid.UUID, email: str, until: date) -> str:
    """A new link for the target (earlier unused links for it stop working). Call inside the tenant context."""
    from kernel.tenancy import require_organization_id

    organization_id = require_organization_id()
    AcceptanceToken.objects.filter(target_type=target_type, target_id=target_id, used_at__isnull=True).update(
        expires_at=clock.now()
    )
    raw = organization_id.bytes + secrets.token_bytes(32)
    token = base64.urlsafe_b64encode(raw).rstrip(b"=").decode()
    AcceptanceToken(
        target_type=target_type, target_id=target_id, token_hash=_hash(token), email=email.strip().lower()[:254],
        expires_at=datetime.combine(until + timedelta(days=1), time.min, tzinfo=UTC),
    ).save(force_insert=True)  # fmt: skip
    return token


def organization_of(token: str) -> uuid.UUID:
    """The organization a token belongs to; malformed tokens are 'not found' (no oracle)."""
    try:
        raw = base64.urlsafe_b64decode(token + "=" * (-len(token) % 4))
        if len(raw) != 48:
            raise ValueError
        return uuid.UUID(bytes=raw[:16])
    except (ValueError, TypeError):
        raise Problem("not_found") from None


@dataclass(frozen=True)
class Opened:
    token: AcceptanceToken


def open_token(token: str) -> AcceptanceToken:
    """Inside the token's tenant context: the token, if valid and unused."""
    row = AcceptanceToken.objects.select_for_update().filter(token_hash=_hash(token)).first()
    if row is None or row.used_at is not None or row.expires_at <= clock.now():
        raise Problem("not_found")
    return row


def link(token: str) -> str:
    return f"{settings.NS_FRONTEND_URL.rstrip('/')}/decide/{token}"


def email_link(*, email: str, token: str, kind: str, number: str, title: str, language: str) -> None:
    lang: Literal["en", "ar", "both"] = "ar" if language == "ar" else "en" if language == "en" else "both"
    send_templated(
        [email], f"commercial_{kind}_decision", {"link": link(token), "number": number, "title": title}, lang
    )


def in_tenant(token: str):  # type: ignore[no-untyped-def]
    """Context manager: the tenant transaction of the token's organization."""
    return tenant_context(organization_of(token))
