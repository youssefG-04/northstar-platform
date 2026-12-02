"""Recreate the end-to-end database and seed it (TEST_STRATEGY §3: E2E creates its own prerequisites).

Refuses to run unless the configured database name ends in "_e2e", so it can never drop a real database.
Writes the seeded credentials (development-only, fixed) to --out for the Playwright suite.
"""

import json
import uuid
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

from contexts.crm.application import companies, contacts
from contexts.iam.models import Identity, Membership, MembershipRole, RoleTemplate
from contexts.iam.policy import load_actor
from contexts.iam.services import bootstrap_organization
from contexts.org.application import commands as org
from kernel.tenancy import tenant_context

PASSWORD = "Nile-sunrise-2027!"  # noqa: S105 - fixed development-only credential for the e2e database
TOTP_SECRET = "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP"  # noqa: S105 - development-only
ADMIN_TOTP_SECRET = "KRUGS4ZANFZSA5DIMUQGC3DNNFXGIZJA"  # noqa: S105  # gitleaks:allow - fixed e2e-only TOTP secret (Delta Studio admin)


def identity(email: str) -> Identity:
    person = Identity.objects.create_user(email, PASSWORD)
    EmailAddress.objects.create(user=person, email=email, verified=True, primary=True)
    return person


def member(organization_id: Any, person: Identity, role: str, status: str = "active") -> Membership:
    with tenant_context(organization_id):
        membership = Membership.objects.create(identity=person, status=status)
        MembershipRole.objects.create(membership=membership, template=RoleTemplate.objects.get(key=role))
    return membership


# Fictional clients of an Egyptian agency: English-only, Arabic-only and bilingual names; every lifecycle.
COMPANIES = [
    ("Nile Foods", "شركة النيل للأغذية", "client", "Food and beverage", "nilefoods.example", True),
    ("Cairo Digital Bank", "بنك القاهرة الرقمي", "client", "Banking", "cairodigital.example", True),
    ("Pyramid Telecom", "الهرم للاتصالات", "prospect", "Telecommunications", "pyramidtel.example", False),
    ("Alexandria Pharma", "الإسكندرية للأدوية", "client", "Pharmaceuticals", "alexpharma.example", False),
    ("Sinai Resorts", "منتجعات سيناء", "former", "Hospitality", "sinairesorts.example", False),
    ("Delta Motors", "دلتا موتورز", "prospect", "Automotive", "", False),
    ("Aswan Textiles", "", "prospect", "Textiles", "aswantextiles.example", False),
    ("", "واحة للتعليم", "client", "Education", "", False),
]
NILE_FOODS_CONTACTS = [
    {"name": "Salma Hassan", "job_title": "Marketing Director", "email": "salma@nilefoods.example",
     "phone": "+20 100 123 4567", "preferred_channel": "whatsapp"},
    {"name": "Omar Khaled", "job_title": "Brand Manager", "email": "omar@nilefoods.example",
     "preferred_channel": "email"},
    {"name": "منى عادل", "job_title": "مديرة التسويق الرقمي", "phone": "٠١٠٠ ٢٣٤ ٥٦٧٨", "preferred_channel": "phone"},
]  # fmt: skip


def seed_structure(actor: Any, reps: list[Membership]) -> dict[str, uuid.UUID]:
    """Sales department -> Enterprise sales (group) -> Enterprise team; SMB team directly under the department."""

    def unit(kind: str, en: str, ar: str, parent: uuid.UUID | None, function: str = "") -> uuid.UUID:
        return org.create_unit(actor, kind=kind, name_en=en, name_ar=ar, parent_id=parent, function=function).id

    units = {"sales": unit("department", "Sales", "المبيعات", None, "sales")}
    units["enterprise"] = unit("group", "Enterprise sales", "مبيعات الشركات", units["sales"])
    units["enterprise_team"] = unit("team", "Enterprise team", "فريق الشركات", units["enterprise"])
    units["smb"] = unit("team", "SMB team", "فريق الشركات الصغيرة", units["sales"])
    org.place_member(actor, units["enterprise_team"], reps[0].id, "follow")
    org.place_member(actor, units["smb"], reps[1].id, "follow")
    org.place_member(actor, units["smb"], reps[2].id, "follow")
    return units


def seed_crm(
    organization_id: Any, owner: Membership, account_manager: Membership, reps: list[Membership]
) -> dict[str, str]:
    ids: dict[str, str] = {}
    with tenant_context(organization_id):
        actor = load_actor(owner, mfa_enabled=True)
        seed_structure(actor, reps)
        owners = {"Nile Foods": reps[0].id, "Cairo Digital Bank": reps[1].id}
        for name_en, name_ar, lifecycle, industry, website, managed in COMPANIES:
            company = companies.create_company(
                actor,
                {"name_en": name_en, "name_ar": name_ar, "lifecycle": lifecycle, "industry": industry,
                 "website": website},
                account_manager_id=account_manager.id if managed else None,
                owner_id=owners.get(name_en),
            )  # fmt: skip
            ids[name_en or name_ar] = str(company.id)
        for fields in NILE_FOODS_CONTACTS:
            contacts.create_contact(actor, uuid.UUID(ids["Nile Foods"]), fields)
    return ids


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
        nile, nile_owner = bootstrap_organization("Nile Creative", owner_identity)
        delta, _ = bootstrap_organization("Delta Studio", owner_identity)
        member(nile.id, identity("member@e2e.test"), "team_member")
        # Changes made by end-to-end tests happen here, as a sales rep of another organization, so the seeded data
        # behind the visual baselines (Nile Creative) never changes.
        member(delta.id, identity("sales@e2e.test"), "sales_rep")
        delta_admin = identity("admin@e2e.test")
        TOTP.activate(delta_admin, ADMIN_TOTP_SECRET)
        member(delta.id, delta_admin, "agency_admin")  # changes the Delta sales structure in tests
        roles = ["sales_rep", "project_manager", "account_manager", "team_member", "finance_staff", "team_lead"]
        colleagues = []
        for i in range(14):
            colleague = member(
                nile.id,
                identity(f"colleague{i + 1:02d}@e2e.test"),
                roles[i % len(roles)],
                "suspended" if i == 3 else "active",
            )
            colleagues.append(colleague)
        reps = [colleagues[0], colleagues[6], colleagues[12]]  # colleague01, 07 and 13 are sales reps
        crm = seed_crm(nile.id, nile_owner, colleagues[2], reps)  # colleague03 is an account manager

        seed = {
            "password": PASSWORD,
            "owner": {"email": "owner@e2e.test", "totp_secret": TOTP_SECRET, "recovery_codes": recovery},
            "member": {"email": "member@e2e.test"},
            "sales": {"email": "sales@e2e.test"},
            "admin": {"email": "admin@e2e.test", "totp_secret": ADMIN_TOTP_SECRET},
            "organizations": {"nile": str(nile.id), "delta": str(delta.id)},
            "companies": {"nile_foods": crm["Nile Foods"]},
        }
        out = Path(options["out"])
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(seed, indent=2))
        self.stdout.write(f"e2e database {name} ready; seed written to {out}")
