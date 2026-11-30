from django.db import models

class Organization(models.Model):
    name = models.CharField(max_length=100)

class Membership(models.Model):
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT)
    name = models.CharField(max_length=100)
    role = models.CharField(max_length=20)   # owner | manager | member
    team = models.CharField(max_length=20)
    class Meta:
        constraints = [models.UniqueConstraint(fields=['organization', 'id'], name='membership_org_id_uniq')]

class Project(models.Model):
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT)
    name = models.CharField(max_length=100)
    class Meta:
        constraints = [models.UniqueConstraint(fields=['organization', 'id'], name='project_org_id_uniq')]

class Task(models.Model):
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT)
    # Single-column FK constraints are replaced by composite (organization_id, x_id) FKs in migration 0002.
    project = models.ForeignKey(Project, on_delete=models.DO_NOTHING, db_constraint=False)
    assignee = models.ForeignKey(Membership, on_delete=models.DO_NOTHING, db_constraint=False)
    title = models.CharField(max_length=200)
    class Meta:
        indexes = [models.Index(fields=['organization', '-id'], name='task_org_id_desc')]

class NaiveTask(models.Model):
    """Deliberately uses an ordinary single-column FK to demonstrate the cross-tenant reference risk."""
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT)
    project = models.ForeignKey(Project, on_delete=models.PROTECT)
    title = models.CharField(max_length=200)
