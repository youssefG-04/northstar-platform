"""Domain events that notify people (SOD-2 Owner alerts; file scan outcomes)."""

from contexts.iam.catalogue import ROLES
from kernel.events import Event, subscribe

from .services import notify

PRIVILEGED = (
    "iam.privileged_grant_requested",
    "iam.privileged_grant_applied",
    "iam.privileged_grant_confirmed",
    "iam.privileged_grant_rejected",
    "iam.privileged_role_revoked",
    "iam.ownership_transferred",
)


def _owners_alert(event: Event) -> None:
    """SOD-2: every privileged grant notifies all Owners (in-app and e-mail)."""
    params = {k: v for k, v in event.payload.items() if k != "notify_membership_ids"}
    role = ROLES.get(str(params.get("role", "")))
    if role:
        params |= {"role_name_en": role.name_en, "role_name_ar": role.name_ar}
    notify(
        event.payload.get("notify_membership_ids", []),
        event.type,
        params,
        event_id=event.id,
        link="/settings/members",
    )


for _event_type in PRIVILEGED:
    subscribe(_event_type)(_owners_alert)


@subscribe("files.file_scanned")
def file_problem(event: Event) -> None:
    """The uploader hears about files that did not pass; clean files need no message."""
    if event.payload.get("status") in ("quarantined", "rejected"):
        notify(
            [event.payload["uploaded_by"]],
            f"files.{event.payload['status']}",
            {"name": event.payload.get("name", ""), "reason": event.payload.get("reason", "")},
            event_id=event.id,
        )
