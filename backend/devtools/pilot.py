"""The pilot rehearsal's check of an imported organization (S1.13 part 5; MIGRATION_STRATEGY §7 step 5).

After a legacy import, one person of each role signs in for the first time as people will: "Forgot password",
a password of their own, the address confirmed from the e-mail, two-factor enrolment where the role needs it. They
then open what their pages read, through the API in-process. No legacy password exists to carry over (ADR-0051).

E-mail is kept in memory, and the breached-password check is answered here, offline: the rehearsal sets many
passwords at once and none of them should leave the Mac, not even as a hash prefix.
"""

import re
import secrets
import time
import uuid
from typing import Any
from urllib.parse import unquote

from allauth.mfa.totp.internal.auth import format_hotp_value, hotp_value
from django.conf import settings
from django.core import mail
from django.test import Client
from django.test.utils import override_settings

from contexts.iam.models import Membership, MembershipRole
from kernel.tenancy import tenant_context

AUTH = "/_allauth/browser/v1"
# What each person opens: every page reads some of these (PAGES), and the Owner reads all of them (OWNER_READS).
PAGES = {
    "me": "/api/v1/me",
    "home": "/api/v1/home",
    "notifications": "/api/v1/notifications?limit=20",
    "my tasks": "/api/v1/tasks?filter[mine]=true",
    "my week": "/api/v1/time/week",
    "leave balances": "/api/v1/leave/balances",
    "people": "/api/v1/people",
    "companies": "/api/v1/companies",
    "opportunities": "/api/v1/opportunities",
    "agreements": "/api/v1/agreements",
    "projects": "/api/v1/projects",
    "timesheets": "/api/v1/timesheets",
    "invoices": "/api/v1/invoices",
    "payments": "/api/v1/payments",
    "receivables": "/api/v1/receivables",
}
# "my week" is not here: several roles log no time of their own (USER_ROLES_AND_PERMISSIONS: "Time: own entry")
EVERYONE_READS = ("me", "home", "notifications", "leave balances")
# the Owner's lists, and what the import counted for each: a list is empty only if nothing of it was loaded
OWNER_READS = {
    "people": "profiles",
    "companies": "companies",
    "opportunities": "opportunities",
    "agreements": "agreements",
    "projects": "projects",
    "invoices": "invoices",
    "payments": "payments",
}


def offline_range(prefix: str) -> str:
    """The breached-password check's range, answered without the network: no password is known breached."""
    return ""


def _validators() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    validators: list[dict[str, Any]] = list(settings.AUTH_PASSWORD_VALIDATORS)  # type: ignore[arg-type]
    for v in validators:
        if v["NAME"].endswith("BreachedPasswordValidator"):
            v = {**v, "OPTIONS": {**v.get("OPTIONS", {}), "fetcher": "devtools.pilot.offline_range"}}
        out.append(v)
    return out


def people_by_role(organization_id: uuid.UUID) -> dict[str, Membership]:
    """One active member of each role (the first by e-mail), for the roles the organization has."""
    chosen: dict[str, Membership] = {}
    with tenant_context(organization_id):
        roles = MembershipRole.objects.select_related("membership__identity", "template").order_by(
            "template__key", "membership__identity__email"
        )
        for role in roles:
            if role.template.key not in chosen and role.membership.status == "active":
                chosen[role.template.key] = role.membership
    return chosen


def _count(body: Any) -> int | None:
    if isinstance(body, list):
        return len(body)
    if isinstance(body, dict):
        for key in ("items", "results", "data"):
            if isinstance(body.get(key), list):
                return len(body[key])
    return None


def first_sign_in(membership: Membership, organization_id: uuid.UUID) -> dict[str, Any]:
    """One person's first sign-in and their pages. Returns what happened at each step, without personal details."""
    email, chosen = membership.identity.email, f"Pilot-{secrets.token_urlsafe(12)}-2027!"
    steps: dict[str, Any] = {}
    client = Client()

    def post(path: str, body: dict[str, Any]) -> Any:
        return client.post(f"{AUTH}{path}", body, content_type="application/json")

    def key(page: str) -> str:
        found = re.search(rf"/account/{page}/(\S+)", str(mail.outbox[-1].body)) if mail.outbox else None
        if not found:
            raise AssertionError(f"no {page} e-mail")
        return unquote(found.group(1))

    started = time.monotonic()
    # allauth answers a reset or a confirmation with 401 when it succeeded and the person is still to sign in
    steps["forgot password"] = post("/auth/password/request", {"email": email}).status_code
    steps["new password"] = post("/auth/password/reset", {"key": key("password/reset"), "password": chosen}).status_code
    client = Client()
    first = post("/auth/login", {"email": email, "password": chosen})
    pending = [f["id"] for f in first.json().get("data", {}).get("flows", []) if f.get("is_pending")]
    steps["first sign-in asks to confirm the address"] = "verify_email" in pending
    if "verify_email" in pending:
        steps["address confirmed"] = post("/auth/email/verify", {"key": key("verify-email")}).status_code
    client = Client()
    signed_in = post("/auth/login", {"email": email, "password": chosen})
    steps["signed in"] = signed_in.status_code
    steps["organization"] = client.post(
        "/api/v1/session/organization", {"organization_id": str(organization_id)}, content_type="application/json"
    ).status_code
    me = client.get("/api/v1/me").json()
    steps["two-factor required"] = bool(me.get("mfa_required"))
    if steps["two-factor required"]:
        steps["password confirmed"] = post("/auth/reauthenticate", {"password": chosen}).status_code  # as the app asks
        secret = client.get(f"{AUTH}/account/authenticators/totp").json().get("meta", {}).get("secret", "")
        code = format_hotp_value(hotp_value(secret, int(time.time()) // 30))
        steps["two-factor enrolled"] = post("/account/authenticators/totp", {"code": code}).status_code
        steps["two-factor still required"] = bool(client.get("/api/v1/me").json().get("mfa_required"))
    steps["seconds"] = round(time.monotonic() - started, 2)
    pages = {}
    for name, path in PAGES.items():
        response = client.get(path)
        ok = response.status_code == 200
        pages[name] = {"status": response.status_code, "count": _count(response.json()) if ok else None}
    return {"steps": steps, "pages": pages}


def check(organization_id: uuid.UUID, loaded: dict[str, int]) -> tuple[dict[str, Any], list[str]]:
    """Every role's first sign-in; returns the results by role and the problems found. `loaded` is what the import
    counted, by kind."""
    results: dict[str, Any] = {}
    problems: list[str] = []
    people = people_by_role(organization_id)
    with override_settings(
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
        AUTH_PASSWORD_VALIDATORS=_validators(),
        ALLOWED_HOSTS=[*settings.ALLOWED_HOSTS, "testserver"],
    ):
        for role, membership in people.items():
            mail.outbox = []
            try:
                results[role] = first_sign_in(membership, organization_id)
            except (AssertionError, ValueError) as error:  # an e-mail or an answer that was not there
                problems.append(f"{role}: {error}")
                continue
            steps, pages = results[role]["steps"], results[role]["pages"]
            if steps["signed in"] != 200 or steps["organization"] != 200:
                problems.append(f"{role}: could not sign in ({steps['signed in']}, {steps['organization']})")
            if steps.get("two-factor still required"):
                problems.append(f"{role}: two-factor enrolment did not complete")
            problems += [
                f"{role}: {p} answered {pages[p]['status']}" for p in EVERYONE_READS if pages[p]["status"] != 200
            ]
    if "owner" not in results:
        problems.append("no Owner signed in")
    else:
        pages = results["owner"]["pages"]
        problems += [f"owner: {p} answered {pages[p]['status']}" for p in OWNER_READS if pages[p]["status"] != 200]
        empty = [p for p, kind in OWNER_READS.items() if loaded.get(kind) and pages[p]["status"] == 200]
        problems += [f"owner: {p} is empty, {loaded[OWNER_READS[p]]} loaded" for p in empty if not pages[p]["count"]]
    return results, problems
