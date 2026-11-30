"""Authentication and session security, through the real allauth headless endpoints (SECURITY_TEST_PLAN ST-AUTHN)."""

import re
import time
from datetime import timedelta
from typing import Any

import pytest
from allauth.mfa.recovery_codes.internal.auth import RecoveryCodes
from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.core import mail
from django.core.cache import cache
from django.test import Client

from contexts.iam import session as ns_session
from contexts.iam.models import Identity, Membership
from contexts.iam.passwords import BreachedPasswordValidator
from kernel.tenancy import tenant_context
from northstar.settings import base
from tests.support import BREACHED_PASSWORD, PASSWORD, add_member, build_world, make_identity, sign_in, sign_in_as

pytestmark = pytest.mark.django_db
AUTH = "/_allauth/browser/v1"


def post(client: Client, path: str, body: dict[str, Any] | None = None) -> Any:
    return client.post(path, body or {}, content_type="application/json")


def login(client: Client, email: str, password: str = PASSWORD) -> Any:
    return post(client, f"{AUTH}/auth/login", {"email": email, "password": password})


def test_production_hashing_is_argon2id() -> None:
    from django.contrib.auth.hashers import Argon2PasswordHasher

    assert base.PASSWORD_HASHERS[0] == "django.contrib.auth.hashers.Argon2PasswordHasher"
    assert Argon2PasswordHasher().encode("x" * 12, "saltsaltsalt").startswith("argon2$argon2id$")


# ST-AUTHN-01 -------------------------------------------------------------------------------------------------------


def test_ST_AUTHN_01_failed_logins_are_rate_limited_in_valkey() -> None:
    identity = make_identity(mfa=False)
    client = Client()
    for _ in range(5):
        assert login(client, identity.email, "wrong-password-123").status_code == 400
    blocked = login(client, identity.email)  # even the correct password, until the window passes
    assert blocked.status_code == 400
    assert [e["code"] for e in blocked.json()["errors"]] == ["too_many_login_attempts"]
    keys = [k.decode() for k in cache._cache.get_client().scan_iter("*")]  # type: ignore[attr-defined]
    assert any("login_failed" in k or ":rl:" in k for k in keys), keys  # shared state, so every instance enforces it
    cache.clear()  # the window passing
    assert login(client, identity.email).status_code == 200


# ST-AUTHN-02 -------------------------------------------------------------------------------------------------------


def test_ST_AUTHN_02_mfa_required_for_privileged_roles_and_class_holders() -> None:
    world = build_world("A")
    without_mfa, _ = sign_in_as(world, "hr_manager", mfa=False)
    response = without_mfa.get("/api/v1/memberships")
    assert (response.status_code, response.json()["code"]) == (403, "auth.mfa_required")
    me = without_mfa.get("/api/v1/me")
    assert me.status_code == 200
    assert me.json()["mfa_required"] is True
    ordinary, _ = sign_in_as(world, "team_member", mfa=False)
    assert ordinary.get("/api/v1/me").json()["mfa_required"] is False
    assert ordinary.get("/api/v1/isolation/widgets").status_code == 200


def test_ST_AUTHN_02_login_requires_second_factor_and_recovery_codes_are_single_use() -> None:
    identity = make_identity(mfa=True)
    code = RecoveryCodes.activate(identity).get_unused_codes()[0]
    client = Client()
    first = login(client, identity.email)
    assert first.status_code == 401
    assert any(f["id"] == "mfa_authenticate" and f.get("is_pending") for f in first.json()["data"]["flows"])
    assert client.get("/api/v1/me").status_code == 401  # password alone is not a session
    assert post(client, f"{AUTH}/auth/2fa/authenticate", {"code": code}).status_code == 200
    assert client.get("/api/v1/me").status_code == 200
    client.delete(f"{AUTH}/auth/session")
    assert login(client, identity.email).status_code == 401
    reused = post(client, f"{AUTH}/auth/2fa/authenticate", {"code": code})
    assert reused.status_code == 400


# ST-AUTHN-03 -------------------------------------------------------------------------------------------------------


def _reset_key() -> str:
    match = re.search(r"/account/password/reset/(\S+)", str(mail.outbox[-1].body))
    assert match, mail.outbox[-1].body
    return match.group(1)


def test_ST_AUTHN_03_reset_request_does_not_reveal_accounts() -> None:
    identity = make_identity(mfa=False)
    known = post(Client(), f"{AUTH}/auth/password/request", {"email": identity.email})
    sent_for_known = len(mail.outbox)
    unknown = post(Client(), f"{AUTH}/auth/password/request", {"email": "nobody@example.test"})
    assert (known.status_code, known.json()) == (unknown.status_code, unknown.json())
    assert sent_for_known == 1
    assert len(mail.outbox) == 2  # the same work on both paths: exactly one email each


def test_ST_AUTHN_03_reset_key_is_single_use() -> None:
    identity = make_identity(mfa=False)
    post(Client(), f"{AUTH}/auth/password/request", {"email": identity.email})
    key = _reset_key()
    new_password = "Delta-blossom-2028!"
    used = post(Client(), f"{AUTH}/auth/password/reset", {"key": key, "password": new_password})
    assert used.status_code in (200, 401), used.content
    identity.refresh_from_db()
    assert identity.check_password(new_password)
    again = post(Client(), f"{AUTH}/auth/password/reset", {"key": key, "password": "Another-pass-2029!"})
    assert again.status_code == 400


def test_ST_AUTHN_03_reset_key_expires(monkeypatch: pytest.MonkeyPatch, settings: Any) -> None:
    identity = make_identity(mfa=False)
    post(Client(), f"{AUTH}/auth/password/request", {"email": identity.email})
    key = _reset_key()
    later = PasswordResetTokenGenerator()._now() + timedelta(seconds=settings.PASSWORD_RESET_TIMEOUT + 60)
    monkeypatch.setattr(PasswordResetTokenGenerator, "_now", lambda self: later)
    expired = post(Client(), f"{AUTH}/auth/password/reset", {"key": key, "password": "Delta-blossom-2028!"})
    assert expired.status_code == 400


# ST-AUTHN-04 -------------------------------------------------------------------------------------------------------


def test_ST_AUTHN_04_breached_password_rejected_at_signup() -> None:
    response = post(Client(), f"{AUTH}/auth/signup", {"email": "new@example.test", "password": BREACHED_PASSWORD})
    assert response.status_code == 400
    assert "password" in {e.get("param") for e in response.json()["errors"]}
    assert not Identity.objects.filter(email="new@example.test").exists()
    ok = post(Client(), f"{AUTH}/auth/signup", {"email": "new@example.test", "password": PASSWORD})
    assert ok.status_code in (200, 401), ok.content  # 401: e-mail verification pending
    assert Identity.objects.filter(email="new@example.test").exists()


def test_ST_AUTHN_04_check_uses_k_anonymity_and_fails_open() -> None:
    prefixes: list[str] = []

    def fetcher(prefix: str) -> str:
        prefixes.append(prefix)
        raise OSError("network down")

    assert BreachedPasswordValidator(fetcher).times_breached("anything-at-all") is None  # fail open
    assert len(prefixes[0]) == 5  # only a 5-character hash prefix ever leaves the server


# ST-AUTHN-06 -------------------------------------------------------------------------------------------------------


def test_ST_AUTHN_06_session_rotates_on_login_and_on_binding() -> None:
    identity = make_identity(mfa=False)
    client = Client()
    client.get(f"{AUTH}/auth/session")
    before = client.cookies.get("sessionid")
    assert login(client, identity.email).status_code == 200
    after_login = client.cookies["sessionid"].value
    assert before is None or before.value != after_login
    created = post(client, "/api/v1/organizations", {"name": "Rotation agency"})
    assert created.status_code == 201
    assert client.cookies["sessionid"].value != after_login


def test_ST_AUTHN_06_role_change_ends_the_members_sessions() -> None:
    world = build_world("A")
    member = sign_in(Client(), world.member, world.member_membership_id, world.organization_id)
    assert member.get("/api/v1/me").status_code == 200
    owner, _ = sign_in_as(world, "owner")
    assert (
        post(owner, f"/api/v1/memberships/{world.member_membership_id}/roles", {"role": "sales_rep"}).status_code == 200
    )
    ended = member.get("/api/v1/me")
    assert (ended.status_code, ended.json()["code"]) == (401, "auth.session_expired")
    assert member.get("/api/v1/me").status_code == 401  # signed out, not just refused once


def test_ST_AUTHN_06_suspension_ends_sessions() -> None:
    world = build_world("A")
    member = sign_in(Client(), world.member, world.member_membership_id, world.organization_id)
    owner, _ = sign_in_as(world, "owner")
    assert post(owner, f"/api/v1/memberships/{world.member_membership_id}/suspend").status_code == 204
    assert member.get("/api/v1/me").json()["code"] == "auth.session_expired"


def _age_session(client: Client, *, idle: float = 0, since_login: float = 0) -> None:
    store = client.session
    now = time.time()
    store[ns_session.LAST_SEEN] = now - idle
    store[ns_session.STARTED] = now - since_login
    store.save()


@pytest.mark.parametrize(
    ("role", "idle_minutes", "expired"),
    [("owner", 31, True), ("owner", 29, False), ("team_member", 31, False), ("team_member", 8 * 60 + 1, True)],
)
def test_ST_AUTHN_06_idle_timeout_depends_on_privilege(role: str, idle_minutes: int, expired: bool) -> None:
    world = build_world("A")
    client, _ = sign_in_as(world, role)
    assert client.get("/api/v1/me").status_code == 200  # learns the membership's idle limit
    _age_session(client, idle=idle_minutes * 60, since_login=idle_minutes * 60)
    response = client.get("/api/v1/me")
    assert (response.status_code == 401) is expired, response.content


def test_ST_AUTHN_06_absolute_timeout_is_twelve_hours() -> None:
    world = build_world("A")
    client, _ = sign_in_as(world, "team_member")
    _age_session(client, idle=60, since_login=12 * 3600 + 60)
    response = client.get("/api/v1/me")
    assert (response.status_code, response.json()["code"]) == (401, "auth.session_expired")


def test_ST_AUTHN_06_csrf_enforced_on_unsafe_methods() -> None:
    world = build_world("A")
    _, membership_id = add_member(world.organization_id, "team_member", mfa=False)
    with tenant_context(world.organization_id):
        identity = Membership.objects.get(id=membership_id).identity
    client = sign_in(Client(enforce_csrf_checks=True), identity, membership_id, world.organization_id)
    response = client.post("/api/v1/isolation/widgets", {"name": "x"}, content_type="application/json")
    assert (response.status_code, response.json()["code"]) == (403, "auth.csrf_failed")
