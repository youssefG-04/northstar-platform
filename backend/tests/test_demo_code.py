"""`make demo-code` prints the code an authenticator app would show (RFC 6238), so demo sign-in needs no phone."""

from allauth.mfa.totp.internal import auth

from devtools.management.commands.demo_code import totp

RFC_SECRET = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"  # the public RFC 6238 test key  # gitleaks:allow


def test_matches_the_rfc_6238_test_vectors() -> None:
    assert totp(RFC_SECRET, at=59, digits=8) == "94287082"
    assert totp(RFC_SECRET, at=1111111109, digits=8) == "07081804"


def test_matches_what_sign_in_accepts() -> None:
    for at in (0, 59, 1_800_000_000, 1_765_000_000):
        assert totp(RFC_SECRET, at=at) == auth.format_hotp_value(auth.hotp_value(RFC_SECRET, int(at // 30)))
