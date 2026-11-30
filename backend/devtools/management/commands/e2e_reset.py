"""Recreate the end-to-end database and seed it (TEST_STRATEGY §3: E2E creates its own prerequisites).

Refuses to run unless the configured database name ends in "_e2e", so it can never drop a real database.
Writes the seeded credentials (development-only, fixed) to --out for the Playwright suite.
"""

import json
from pathlib import Path
from typing import Any

import psycopg
from allauth.account.models import EmailAddress
from allauth.mfa.recovery_codes.internal.auth import RecoveryCodes
from allauth.mfa.totp.internal.auth import TOTP
from django.conf import settings
from django.core.cache import cache
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import connections
from psycopg import sql

from contexts.iam.models import Identity, Membership, MembershipRole, RoleTemplate
from contexts.iam.services import bootstrap_organization
from kernel.tenancy import tenant_context

PASSWORD = "Nile-sunrise-2027!"  # noqa: S105 - fixed development-only credential for the e2e database
TOTP_SECRET = "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP"  # noqa: S105 - development-only


def identity(email: str) -> Identity:
    person = Identity.objects.create_user(email, PASSWORD)
    EmailAddress.objects.create(user=person, email=email, verified=True, primary=True)
    return person


def member(organization_id: Any, person: Identity, role: str, status: str = "active") -> None:
    with tenant_context(organization_id):
        membership = Membership.objects.create(identity=person, status=status)
        MembershipRole.objects.create(membership=membership, template=RoleTemplate.objects.get(key=role))


class Command(BaseCommand):
    help = "Drop, recreate, migrate and seed the e2e database (development only)."

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument("--out", required=True, help="where to write the seed description (JSON)")

    def handle(self, *args: Any, **options: Any) -> None:
        name = str(settings.DATABASES["default"]["NAME"])
        if not name.endswith("_e2e"):
            raise CommandError(f"refusing to reset {name!r}: set NS_DB_NAME to a database ending in _e2e")
        if str(settings.CACHES["default"]["LOCATION"]).rstrip("/").endswith("/0"):
            raise CommandError("refusing to clear the development cache (db 0): set NS_CACHE_URL to the e2e Valkey db")
        owner = settings.DATABASES["owner"]
        connections.close_all()
        with psycopg.connect(
            host=str(owner["HOST"]),
            port=str(owner["PORT"]),
            dbname="postgres",
            user=str(owner["USER"]),
            password=str(owner["PASSWORD"]),
            autocommit=True,
        ) as conn:
            conn.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name)))
            conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        call_command("migrate", database="owner", verbosity=0)
        cache.clear()  # rate-limit counters and cached permissions from earlier runs (e2e uses its own Valkey db)

        owner_identity = identity("owner@e2e.test")
        TOTP.activate(owner_identity, TOTP_SECRET)
        recovery = RecoveryCodes.activate(owner_identity).get_unused_codes()
        nile, _ = bootstrap_organization("Nile Creative", owner_identity)
        delta, _ = bootstrap_organization("Delta Studio", owner_identity)
        member(nile.id, identity("member@e2e.test"), "team_member")
        roles = ["sales_rep", "project_manager", "account_manager", "team_member", "finance_staff", "team_lead"]
        for i in range(14):
            member(
                nile.id,
                identity(f"colleague{i + 1:02d}@e2e.test"),
                roles[i % len(roles)],
                "suspended" if i == 3 else "active",
            )

        seed = {
            "password": PASSWORD,
            "owner": {"email": "owner@e2e.test", "totp_secret": TOTP_SECRET, "recovery_codes": recovery},
            "member": {"email": "member@e2e.test"},
            "organizations": {"nile": str(nile.id), "delta": str(delta.id)},
        }
        out = Path(options["out"])
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(seed, indent=2))
        self.stdout.write(f"e2e database {name} ready; seed written to {out}")
