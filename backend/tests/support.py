"""Shared test helpers: two-tenant worlds (TEST_STRATEGY §3) and raw role connections for committed-data tests."""

import copy
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Literal

import psycopg
from django.conf import settings
from django.db import connections
from psycopg import sql

from contexts.tenancy.services import create_organization
from kernel.tenancy import tenant_context
from tests.isolation_app.models import Gadget, Widget

# Children first, so composite and organization foreign keys never block cleanup.
TENANT_TABLES_DELETE_ORDER = (
    "isolation_app_gadget",
    "isolation_app_widget",
    "kernel_outboxevent",
    "kernel_idempotencykey",
    "kernel_auditevent",
)


@dataclass
class World:
    """One tenant's mirrored data set."""

    organization_id: uuid.UUID
    widget_id: uuid.UUID
    gadget_id: uuid.UUID
    spare_widget_id: uuid.UUID  # unreferenced, so it can be deleted


def build_world(name: str) -> World:
    organization = create_organization(name)
    with tenant_context(organization.id):
        widget = Widget.objects.create(name=f"{name} widget")
        gadget = Gadget.objects.create(widget=widget, label=f"{name} gadget")
        spare = Widget.objects.create(name=f"{name} spare widget")
    return World(organization.id, widget.id, gadget.id, spare.id)


def raw_connect(role: Literal["app", "owner"]) -> psycopg.Connection[tuple[object, ...]]:
    """A connection outside Django's test transaction, to the test database, as the given role."""
    test_db = connections["default"].settings_dict
    creds = connections["default"].settings_dict if role == "app" else settings.DATABASES["owner"]
    return psycopg.connect(
        host=test_db["HOST"],
        port=test_db["PORT"],
        dbname=test_db["NAME"],
        user=str(creds["USER"]),
        password=str(creds["PASSWORD"]),
    )


def insert_committed_org(cursor: psycopg.Cursor[tuple[object, ...]], name: str) -> uuid.UUID:
    org = uuid.uuid4()
    cursor.execute("INSERT INTO tenancy_organization (id, name, created_at) VALUES (%s, %s, now())", (org, name))
    return org


@contextmanager
def committed_orgs() -> Iterator[list[uuid.UUID]]:
    """Collects organization ids created with committed data; purges them (as owner) afterwards."""
    created: list[uuid.UUID] = []
    try:
        yield created
    finally:
        if created:
            with raw_connect("owner") as conn, conn.cursor() as cur:
                for table in TENANT_TABLES_DELETE_ORDER:
                    statement = sql.SQL("DELETE FROM {} WHERE organization_id = ANY(%s)").format(sql.Identifier(table))
                    cur.execute(statement, (created,))
                cur.execute("DELETE FROM tenancy_organization WHERE id = ANY(%s)", (created,))


@contextmanager
def autocommit_owner_alias(alias: str = "owner_autocommit") -> Iterator[str]:
    """A Django alias for the owner role that is NOT wrapped in the test transaction (Django's TestCase also wraps
    mirror aliases), for code under test that must commit, e.g. the outbox relay. Pair with committed_orgs()."""
    from django.db.backends.postgresql.base import DatabaseWrapper

    settings_dict = copy.deepcopy(connections["owner"].settings_dict)
    settings_dict["TEST"] = {**settings_dict["TEST"], "MIRROR": None}
    connections[alias] = DatabaseWrapper(settings_dict, alias)
    try:
        yield alias
    finally:
        connections[alias].close()
        del connections[alias]
