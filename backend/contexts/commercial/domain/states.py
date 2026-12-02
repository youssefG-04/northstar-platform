"""Proposal, agreement and change-order states (L-6, L-7, L-8, L-10, SOD-1, SOD-5)."""

PROPOSAL_STATUSES = (
    "draft", "submitted", "returned", "approved", "sent", "accepted", "declined", "superseded",
)  # fmt: skip
PROPOSAL_EDITABLE = ("draft", "returned")  # L-6
PROPOSAL_NEW_VERSION_FROM = ("submitted", "approved", "sent", "declined", "returned")
AGREEMENT_TYPES = ("fixed", "tm", "retainer")
AGREEMENT_STATUSES = ("draft", "submitted", "approved", "active", "ended", "terminated")
VERSION_STATUSES = ("draft", "submitted", "approved", "superseded")
CHANGE_ORDER_STATUSES = ("draft", "submitted", "approved", "sent", "client_approved", "applied", "declined", "rejected")
ROLLOVER_RULES = ("none", "full", "cap")
UNITS = ("hour", "day", "deliverable", "month", "item")


class StateError(ValueError):
    """The change is not allowed in the current state; the message is the error code."""


def check_editable(status: str) -> None:
    if status not in PROPOSAL_EDITABLE:
        raise StateError("not_editable")


def needs_discount_approval(effective_discount_bp: int, threshold_bp: int) -> bool:
    """L-7: above the organization's threshold, someone other than the author must approve."""
    return effective_discount_bp > threshold_bp
