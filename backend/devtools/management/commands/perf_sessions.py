"""Open sessions for the PT-3 and PT-4 staff of the performance dataset (S1.13 parts 3b and 3c; development only).

PT-3 needs thousands of people signed in, and allauth lets one address sign in 30 times a minute: through the API that
would take hours. Here each person is signed in within the process, through the same session and organization code
the API runs (Django's test client: the session is created as a sign-in creates it, then the organization is chosen
with the real endpoint), without the password check. Only staff without two-factor are signed in this way; people who
need a TOTP code sign in through the API (tools/perf/signin.py). Refuses to run unless the database ends in "_perf".
"""

import json
from pathlib import Path
from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.test import Client

from contexts.iam.models import Identity


class Command(BaseCommand):
    help = "Open sessions for the PT-3 and PT-4 staff of the perf dataset and save them (development only)."

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument("--seed", required=True, help="the perf dataset's description (perf_seed --out)")
        parser.add_argument("--out", required=True, help="where to write the sessions (JSON)")

    def handle(self, *args: Any, **options: Any) -> None:
        name = str(settings.DATABASES["default"]["NAME"])
        if not name.endswith("_perf"):
            raise CommandError(f"refusing to run on {name!r}: set NS_DB_NAME to a database ending in _perf")
        settings.ALLOWED_HOSTS = [*settings.ALLOWED_HOSTS, "testserver"]
        seed = json.loads(Path(options["seed"]).read_text())
        wanted = [*seed["team"], *seed["quiet"]]
        identities = {i.email: i for i in Identity.objects.filter(email__in=[p["email"] for p in wanted])}
        out = []
        for n, person in enumerate(wanted, 1):
            client = Client()
            client.force_login(identities[person["email"]])
            client.get("/_allauth/browser/v1/auth/session")  # sets the CSRF cookie, as the apps' first call does
            chosen = client.post(
                "/api/v1/session/organization",
                {"organization_id": person["organization"]},
                content_type="application/json",
            )
            if chosen.status_code != 200:
                raise CommandError(f"{person['email']}: choosing the organization answered {chosen.status_code}")
            out.append({
                **person,
                "sessionid": client.cookies["sessionid"].value,
                "csrftoken": client.cookies["csrftoken"].value,
            })  # fmt: skip
            if n % 1000 == 0:
                self.stdout.write(f"sessions: {n}")
        Path(options["out"]).parent.mkdir(parents=True, exist_ok=True)
        team = len(seed["team"])  # PT-3's people, then one person of every small organization (PT-4)
        Path(options["out"]).write_text(json.dumps({"people": out[:team], "quiet": out[team:]}))
        self.stdout.write(f"sessions: {len(out)} -> {options['out']}")
