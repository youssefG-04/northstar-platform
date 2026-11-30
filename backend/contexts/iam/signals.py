"""On sign-in: start the session clock and, when the identity has exactly one active membership, bind to it."""

from typing import Any

from django.contrib.auth.signals import user_logged_in
from django.dispatch import receiver
from django.http import HttpRequest

from . import session


@receiver(user_logged_in)
def on_signed_in(sender: Any, request: HttpRequest | None, user: Any, **kwargs: Any) -> None:
    if request is None or not hasattr(request, "session"):
        return
    from .services import identity_memberships

    session.mark_signed_in(request)
    active = [m for m in identity_memberships(user.pk) if m.status == "active"]
    if len(active) == 1:
        session.bind(request, active[0].membership_id, active[0].organization_id, active[0].authz_version)
