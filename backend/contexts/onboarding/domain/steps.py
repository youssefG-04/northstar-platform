"""The onboarding wizard's steps (S-02; journey J1). Each can be done or skipped, in any order, and resumed later;
some are found done from the organization's own records."""

from collections.abc import Mapping

STEPS = ("entity", "pack", "import", "invites", "integrations")
MARKS = ("done", "skipped")
# The activation checklist (workflow 2.5 step 6; J1 step 3): what shows that the organization is running.
ACTIVATION = ("approved_week", "agreement_invoice", "client_approval")


def complete(found: Mapping[str, str | None]) -> bool:
    """Every step done or skipped."""
    return all(found.get(step) in MARKS for step in STEPS)
