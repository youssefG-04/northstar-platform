"""Sign the perf dataset's people in through the real API and save their sessions (S1.13 part 3).

The load tests reuse the sessions, so a run does not spend its first minutes signing in. A saved session that still
answers is kept; the others are signed in again, at most 29 a minute: allauth allows 30 sign-ins a minute from one
address, and every load test comes from one. Privileged people (TOTP) sign in with a code from the dataset's secret.

    python3 tools/perf/signin.py --base http://127.0.0.1:8013 --seed .local/perf-seed.json \
        --out .local/perf/sessions.json
"""

import argparse
import base64
import hashlib
import hmac
import http.cookiejar
import json
import struct
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

PACE = 60 / 29  # seconds between sign-ins


def totp(secret: str, at: float) -> str:
    key = base64.b32decode(secret)
    digest = hmac.new(key, struct.pack(">Q", int(at // 30)), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    return f"{(struct.unpack('>I', digest[offset : offset + 4])[0] & 0x7FFFFFFF) % 1_000_000:06d}"


def call(opener: Any, url: str, body: Any = None, headers: dict[str, str] | None = None) -> int:
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Content-Type": "application/json", **(headers or {})}
    request = urllib.request.Request(url, data=data, headers=headers)  # noqa: S310 (main() allows http(s) only)
    try:
        with opener.open(request) as response:
            return int(response.status)
    except urllib.error.HTTPError as error:
        return int(error.code)


def capabilities(base: str, session: dict[str, str]) -> list[str] | None:
    """The person's permissions, as the app's navigation reads them; None when the session has ended."""
    cookie = f"sessionid={session['sessionid']}; csrftoken={session['csrftoken']}"
    request = urllib.request.Request(f"{base}/api/v1/me", headers={"Cookie": cookie})  # noqa: S310 (as above)
    try:
        with urllib.request.urlopen(request) as response:  # noqa: S310 (as above)
            return sorted(json.load(response)["capabilities"])
    except urllib.error.HTTPError:
        return None


def sign_in(base: str, person: dict[str, Any], seed: dict[str, Any]) -> dict[str, str]:
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))

    def csrf() -> dict[str, str]:
        return {"X-CSRFToken": next((c.value or "" for c in jar if c.name == "csrftoken"), "")}

    call(opener, f"{base}/_allauth/browser/v1/auth/session")
    login = {"email": person["email"], "password": seed["password"]}
    status = call(opener, f"{base}/_allauth/browser/v1/auth/login", login, csrf())
    if person["totp"]:
        if status != 401:  # 401: a code is awaited
            raise SystemExit(f"{person['email']}: login answered {status}")
        status = call(opener, f"{base}/_allauth/browser/v1/auth/2fa/authenticate",
                      {"code": totp(seed["totp_secret"], time.time())}, csrf())  # fmt: skip
    if status != 200:
        raise SystemExit(f"{person['email']}: sign-in answered {status}")
    organization = person.get("organization", seed["organization"])  # Atlas, unless the person works elsewhere
    status = call(opener, f"{base}/api/v1/session/organization", {"organization_id": organization}, csrf())
    if status != 200:
        raise SystemExit(f"{person['email']}: choosing the organization answered {status}")
    cookies = {c.name: c.value or "" for c in jar}
    return {"sessionid": cookies["sessionid"], "csrftoken": cookies["csrftoken"]}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", required=True)
    parser.add_argument("--seed", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    if not args.base.startswith(("http://", "https://")):
        raise SystemExit("--base must be an http(s) address")
    seed = json.loads(Path(args.seed).read_text())
    out = Path(args.out)
    saved: dict[str, Any] = json.loads(out.read_text()) if out.exists() else {}
    if saved.get("organization") != seed["organization"]:
        saved = {}  # another dataset: its sessions are gone
    sessions: dict[str, dict[str, str]] = saved.get("sessions", {})
    signed = kept = 0
    last = 0.0
    may: dict[str, list[str]] = {}
    for person in seed["people"]:
        email = person["email"]
        if email in sessions and (found := capabilities(args.base, sessions[email])) is not None:
            may[email] = found
            kept += 1
            continue
        time.sleep(max(0.0, last + PACE - time.monotonic()))
        last = time.monotonic()
        sessions[email] = sign_in(args.base, person, seed)
        may[email] = capabilities(args.base, sessions[email]) or []
        signed += 1
        if signed % 10 == 0:
            print(f"signed in {signed}")
    out.parent.mkdir(parents=True, exist_ok=True)
    people = [{**p, **sessions[p["email"]], "may": may[p["email"]]} for p in seed["people"]]
    out.write_text(json.dumps({"organization": seed["organization"], "sessions": sessions, "people": people}))
    print(f"sessions: {kept} kept, {signed} signed in -> {out}")


if __name__ == "__main__":
    main()
