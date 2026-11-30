from django.db import models

from kernel import clock
from kernel.ids import uuid7


class Organization(models.Model):
    """The tenant root. Row-level security limits every role without BYPASSRLS to the current organization."""

    id = models.UUIDField(primary_key=True, default=uuid7, editable=False)
    name = models.CharField(max_length=200)
    created_at = models.DateTimeField(default=clock.now)

    def __str__(self) -> str:
        return self.name
