"""Game day on this Mac (RELIABILITY_AND_DR_PLAN §2 and §6; S1.13 part 4): `make game-day`.

Each local service the API depends on is stopped in turn while two of Atlas's people keep working against
`make perf-api`: a project manager reads their pages, adds a task and logs time; the Owner lists the exports and
downloads one (from file storage). What they see is recorded with the service down, and again once it is back.
PostgreSQL is not stopped: without it nothing works, by design.

Every service is started again before the next, and at the end whatever happens.
"""

import argparse
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

SERVICES = {
    "valkey": "the cache, the limits and the assistant's slots",
    "sqs": "the job queue",
    "s3": "file storage",
    "mailpit": "e-mail",
    "clamav": "malware scanning",
}
TIMEOUT = 30


def call(base: str, person: dict[str, Any], method: str, path: str, body: Any = None) -> tuple[int, float, Any]:
    headers = {"Cookie": f"sessionid={person['sessionid']}; csrftoken={person['csrftoken']}"}
    data = None
    if method != "GET":
        headers |= {"Content-Type": "application/json", "X-CSRFToken": person["csrftoken"]}
        headers["Idempotency-Key"] = uuid.uuid4().hex
        data = json.dumps(body or {}).encode()
    request = urllib.request.Request(base + path, data=data, headers=headers, method=method)  # noqa: S310  # local
    started = time.monotonic()
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:  # noqa: S310  # the local API
            status, payload = response.status, response.read()
    except urllib.error.HTTPError as error:
        status, payload = error.code, error.read()
    except (urllib.error.URLError, TimeoutError) as error:
        return 0, round((time.monotonic() - started) * 1000), str(error)
    try:
        parsed = json.loads(payload) if payload else None
    except ValueError:
        parsed = None
    return status, round((time.monotonic() - started) * 1000), parsed


def fetch(url: str) -> tuple[int, float]:
    started = time.monotonic()
    try:
        with urllib.request.urlopen(url, timeout=TIMEOUT) as response:  # noqa: S310  # a link the API signed
            response.read(1024)
            status = response.status
    except urllib.error.HTTPError as error:
        status = error.code
    except (urllib.error.URLError, TimeoutError, ConnectionError):
        status = 0
    return status, round((time.monotonic() - started) * 1000)


def probes(base: str, manager: dict[str, Any], owner: dict[str, Any], password: str) -> dict[str, tuple[int, float]]:
    seen: dict[str, tuple[int, float]] = {}

    def record(name: str, result: tuple[int, float, Any]) -> Any:
        seen[name] = (result[0], result[1])
        return result[2]

    for name, path in [
        ("me", "/api/v1/me"),
        ("home", "/api/v1/home"),
        ("my tasks", "/api/v1/tasks?filter[mine]=true"),
        ("my week", "/api/v1/time/week"),
        ("notifications", "/api/v1/notifications?limit=20"),
    ]:
        record(name, call(base, manager, "GET", path))
    project, task = manager["projects"][0], manager["tasks"][0]
    title = f"Game day {datetime.now(UTC):%H:%M:%S}"
    record("add a task", call(base, manager, "POST", "/api/v1/tasks", {"project_id": project, "title": title}))
    today = (datetime.now(UTC) + timedelta(hours=2)).date().isoformat()  # Cairo
    record("log time", call(base, manager, "PUT", "/api/v1/time/entries", {"task_id": task, "date": today, "minutes": 15}))
    listed = record("exports", call(base, owner, "GET", "/api/v1/organization/exports"))
    ready = [e for e in listed if e.get("status") == "ready"] if isinstance(listed, list) else []
    record("confirm password", call(base, owner, "POST", "/_allauth/browser/v1/auth/reauthenticate", {"password": password}))
    if ready:
        link = record("export link", call(base, owner, "POST", f"/api/v1/organization/exports/{ready[0]['id']}/download"))
        seen["export download"] = fetch(link["url"]) if isinstance(link, dict) and "url" in link else (0, 0)
    return seen


def docker(*args: str) -> str:
    return subprocess.run(["docker", *args], capture_output=True, text=True, check=False).stdout.strip()  # noqa: S603,S607


def wait_ready(container: str, limit: float = 120) -> float:
    started = time.monotonic()
    while time.monotonic() - started < limit:
        state = docker("inspect", "-f", "{{.State.Status}} {{if .State.Health}}{{.State.Health.Status}}{{end}}", container)
        if state.startswith("running") and "starting" not in state and "unhealthy" not in state:
            return round(time.monotonic() - started, 1)
        time.sleep(1)
    raise SystemExit(f"{container} did not come back within {limit} s")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="http://127.0.0.1:8013")
    parser.add_argument("--sessions", default=".local/perf/sessions.json")
    parser.add_argument("--seed", default=".local/perf-seed.json")
    parser.add_argument("--out", default=".local/drills")
    parser.add_argument("--only", nargs="*", default=list(SERVICES))
    options = parser.parse_args()
    people = json.loads(Path(options.sessions).read_text())["people"]
    owner = next(p for p in people if p["role"] == "owner")
    manager = next(p for p in people if p["role"] == "project_manager" and p["projects"] and p["tasks"])
    password = json.loads(Path(options.seed).read_text())["password"]

    results: dict[str, Any] = {"all up": probes(options.base, manager, owner, password)}
    failing = {k: v for k, v in results["all up"].items() if not 200 <= v[0] < 400}
    if failing:
        raise SystemExit(f"not every probe passes with everything up: {failing}")
    try:
        for service in options.only:
            container = f"northstar-local-{service}-1"
            print(f"stopping {service} ({SERVICES[service]})", flush=True)
            docker("stop", container)
            down = probes(options.base, manager, owner, password)
            docker("start", container)
            back_in = wait_ready(container)
            time.sleep(3)
            after = probes(options.base, manager, owner, password)
            results[service] = {"down": down, "back in seconds": back_in, "after": after}
            for name, (status, ms) in down.items():
                print(f"  {name:18} down {status:3} {ms:6.0f} ms   after {after[name][0]:3} {after[name][1]:6.0f} ms")
    finally:
        for service in SERVICES:
            docker("start", f"northstar-local-{service}-1")
    out = Path(options.out)
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"game-day-{datetime.now(UTC):%Y%m%d-%H%M%S}.json"
    path.write_text(json.dumps(results, indent=1))
    not_back = [f"{s}: {n}" for s, r in results.items() if s != "all up" for n, v in r["after"].items() if not 200 <= v[0] < 400]
    print(f"report in {path}")
    if not_back:
        print("NOT RECOVERED: " + ", ".join(not_back))
        sys.exit(1)


if __name__ == "__main__":
    main()
