from django.db import migrations

TENANT_TABLES = ['core_membership', 'core_project', 'core_task', 'core_naivetask']
POLICY = "organization_id = NULLIF(current_setting('app.org_id', true), '')::bigint"
sql = [
    "GRANT USAGE ON SCHEMA public TO app_user",
    "GRANT SELECT ON core_organization TO app_user",
    "GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO app_user",
    "ALTER TABLE core_task ADD CONSTRAINT task_project_same_org FOREIGN KEY (organization_id, project_id) REFERENCES core_project (organization_id, id)",
    "ALTER TABLE core_task ADD CONSTRAINT task_assignee_same_org FOREIGN KEY (organization_id, assignee_id) REFERENCES core_membership (organization_id, id)",
]
for t in TENANT_TABLES:
    sql += [f"GRANT SELECT, INSERT, UPDATE, DELETE ON {t} TO app_user",
            f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY",
            f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY",
            f"CREATE POLICY tenant_isolation ON {t} USING ({POLICY}) WITH CHECK ({POLICY})"]

class Migration(migrations.Migration):
    dependencies = [('core', '0001_initial')]
    operations = [migrations.RunSQL(s) for s in sql]
