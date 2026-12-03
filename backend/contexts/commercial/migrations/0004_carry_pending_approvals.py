"""S1.2: proposals, agreements and change orders waiting for approval move onto the approvals engine. Each gets a
pending request with one permission step, as the new default chains define, so nothing in flight is lost."""

from typing import Any

from django.db import migrations

STEPS = {
    "proposal_discount": "permission:commercial.proposals:approve_discount",
    "agreement": "permission:commercial.contracts:approve",
    "change_order": "permission:commercial.contracts:approve",
}


def carry(apps: Any, schema_editor: Any) -> None:
    db = schema_editor.connection.alias
    request_model = apps.get_model("approvals", "ApprovalRequest")
    step_model = apps.get_model("approvals", "ApprovalStep")
    proposal = apps.get_model("commercial", "Proposal")
    agreement = apps.get_model("commercial", "Agreement")
    version = apps.get_model("commercial", "AgreementVersion")
    change_order = apps.get_model("commercial", "ChangeOrder")

    def open_request(request_type: str, row: Any, requester: Any, excluded: list[Any], summary: str) -> None:
        if request_model.objects.using(db).filter(request_type=request_type, subject_id=row.id,
                                                  status="pending").exists():  # fmt: skip
            return
        request = request_model.objects.using(db).create(
            organization_id=row.organization_id, request_type=request_type, subject_id=row.id,
            subject_version=row.version_lock, summary=summary[:300], attributes={}, requester_id=requester,
            excluded=[str(x) for x in excluded if x and x != requester], status="pending", current_step=0,
        )  # fmt: skip
        step_model.objects.using(db).create(
            organization_id=row.organization_id, request=request, position=0, rule=STEPS[request_type],
            approvers=[], requester_id=requester, status="pending",
        )  # fmt: skip

    for p in proposal.objects.using(db).filter(status="submitted"):
        open_request("proposal_discount", p, p.submitted_by_id or p.author_id, [p.author_id],
                     f"{p.number} v{p.version}: {p.title}")  # fmt: skip
    for a in agreement.objects.using(db).all():
        current = version.objects.using(db).filter(agreement_id=a.id, number=a.current_version).first()
        if current is not None and current.status == "submitted":
            open_request("agreement", a, current.submitted_by_id or a.created_by_id, [a.created_by_id],
                         f"{a.number}: {a.name} (version {current.number})")  # fmt: skip
    for co in change_order.objects.using(db).filter(status="submitted"):
        open_request("change_order", co, co.author_id, [co.author_id], f"{co.number}: {co.title}")


class Migration(migrations.Migration):
    dependencies = [("commercial", "0003_agreement_lock"), ("approvals", "0001_initial")]

    operations = [migrations.RunPython(carry, migrations.RunPython.noop)]
