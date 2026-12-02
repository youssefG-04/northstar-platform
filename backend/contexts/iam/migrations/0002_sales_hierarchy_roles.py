"""Sales hierarchy (ADR-0029): give existing organizations the Sales Director and Sales Team Leader templates and the
new grants of system templates (reassign, export, sales structure, targets, reports).

Add-only and narrow: new templates are created complete; existing system templates receive only grants of the new
capabilities, so a permission a tenant removed from a template is never put back, and nothing is deleted. Members
of changed templates get a new permission version, so cached permissions refresh at once.
"""

from typing import Any

from django.db import migrations
from django.db.models import F

NEW_CAPABILITIES = ("crm.reassign:", "crm.export:", "sales.structure:", "sales.targets:", "sales.reports:")


def sync(apps: Any, schema_editor: Any) -> None:
    from contexts.iam.catalogue import default_templates

    organization = apps.get_model("tenancy", "Organization")
    template_model = apps.get_model("iam", "RoleTemplate")
    grant_model = apps.get_model("iam", "RoleTemplateGrant")
    role_model = apps.get_model("iam", "MembershipRole")
    membership_model = apps.get_model("iam", "Membership")
    definitions = default_templates()
    db = schema_editor.connection.alias
    for org_id in organization.objects.using(db).values_list("id", flat=True):
        changed: set[Any] = set()
        for key, definition in definitions.items():
            template, created = template_model.objects.using(db).get_or_create(
                organization_id=org_id,
                key=key,
                defaults={
                    "name_en": definition.role.name_en,
                    "name_ar": definition.role.name_ar,
                    "member_type": definition.role.member_type,
                    "privileged": definition.role.privileged,
                    "classes": sorted(definition.classes),
                },
            )
            if not template.is_system:
                continue
            existing = set(
                grant_model.objects.using(db).filter(template_id=template.id).values_list("permission", "scope")
            )
            missing = [
                g
                for g in definition.grants
                if (g.permission, g.scope) not in existing and (created or g.permission.startswith(NEW_CAPABILITIES))
            ]
            grant_model.objects.using(db).bulk_create(
                [
                    grant_model(
                        organization_id=org_id,
                        template_id=template.id,
                        permission=g.permission,
                        scope=g.scope,
                        configurable=g.configurable,
                        note=g.note,
                    )
                    for g in missing
                ]
            )
            if missing and not created:
                changed.add(template.id)
        holders = role_model.objects.using(db).filter(template_id__in=changed).values_list("membership_id", flat=True)
        membership_model.objects.using(db).filter(id__in=holders).update(authz_version=F("authz_version") + 1)


class Migration(migrations.Migration):
    dependencies = [("iam", "0001_initial")]

    operations = [migrations.RunPython(sync, migrations.RunPython.noop)]
