"""ST-AUD-01, the audit coverage test (DoD-7, SC-10): every API command that changes data writes an audit event.

While the suite runs, every successful POST, PUT, PATCH or DELETE under /api/ is watched: which tables it wrote, and
whether one of the rows was an audit event. At the end, a route that wrote data in the suite but never once wrote an
audit event fails the run, unless it is listed below with the reason it is not audited. Per route, not per request:
a check before an import writes inside a savepoint that is rolled back, and discarding a timer only removes it.

Under xdist each worker writes what it saw to a shared folder and the controller decides, so the verdict covers the
whole suite. It is enforced when NS_AUDIT_COVERAGE=1 (`make backend-test`), because a run of a few files sees only
some of the requests that audit a route.
"""

import json
import os
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

AUDIT_TABLE = "kernel_auditevent"
NOT_DATA = {"django_session"}  # signing in and step-up touch the session, which is not a record

# route -> why its writes are not audited
NOT_AUDITED = {
    "api/v1/me/locale": "a person's own language and theme preference, not a business record",
    "api/v1/notifications/read": "marks one's own notifications read",
    "api/v1/time/timer": "a running timer is transient; the time it adds is audited when it stops",
    "api/v1/ai/conversations": "questions to the assistant are private to the person (ADR-0045); the assistant keeps "
    "its own tool-call log and usage, and its proposals and settings are audited",
    "api/v1/ai/conversations/<conversation_id>/messages": "as api/v1/ai/conversations",
    "api/v1/ai/conversations/<conversation_id>": "forgetting one's own private conversation",
    "api/v1/isolation/gadgets": "the isolation suite's test-only app",
    "api/v1/isolation/widgets": "the isolation suite's test-only app",
    "api/v1/isolation/widgets/<widget_id>": "the isolation suite's test-only app",
}

_seen: dict[str, dict[str, Any]] = {}  # "METHOD route" -> {"audited": bool, "tables": [...]}


def _tables(sql: str) -> str | None:
    words = sql.split()
    if len(words) < 3:
        return None
    verb = words[0].upper()
    if verb in ("INSERT", "DELETE"):
        return words[2].strip('"')
    if verb == "UPDATE":
        return words[1].strip('"')
    return None


def _watch() -> None:
    from django.core.handlers import base
    from django.db import connections

    real = base.BaseHandler.get_response

    def get_response(self: Any, request: Any) -> Any:
        if request.method not in ("POST", "PUT", "PATCH", "DELETE") or not request.path.startswith("/api/"):
            return real(self, request)
        written: set[str] = set()

        def wrapper(execute: Callable[..., Any], sql: str, params: Any, many: bool, context: Any) -> Any:
            table = _tables(sql)
            if table:
                written.add(table)
            return execute(sql, params, many, context)

        with connections["default"].execute_wrapper(wrapper):
            response = real(self, request)
        data = written - NOT_DATA - {AUDIT_TABLE}
        match = getattr(request, "resolver_match", None)
        if 200 <= response.status_code < 300 and data and match is not None:
            entry = _seen.setdefault(f"{request.method} {match.route}", {"audited": False, "tables": set()})
            entry["audited"] = entry["audited"] or AUDIT_TABLE in written
            entry["tables"] |= data
        return response

    base.BaseHandler.get_response = get_response  # type: ignore[method-assign]


def _enforced() -> bool:
    return os.environ.get("NS_AUDIT_COVERAGE") == "1"


def pytest_configure(config: pytest.Config) -> None:
    if not _enforced():
        return
    if not hasattr(config, "workerinput"):  # the controller, or a run without xdist
        config.stash[_FOLDER] = Path(tempfile.mkdtemp(prefix="ns-audit-coverage-"))
    _watch()


_FOLDER = pytest.StashKey[Path]()


@pytest.hookimpl(optionalhook=True)
def pytest_configure_node(node: Any) -> None:  # xdist: tell each worker where to write
    if not _enforced():  # e.g. `make quick`: a few files in parallel, without the audit check
        return
    node.workerinput["ns_audit_folder"] = str(node.config.stash[_FOLDER])


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    if not _enforced():
        return
    config = session.config
    if hasattr(config, "workerinput"):
        folder = Path(config.workerinput["ns_audit_folder"])
        name = f"{config.workerinput['workerid']}.json"
        (folder / name).write_text(json.dumps({k: {**v, "tables": sorted(v["tables"])} for k, v in _seen.items()}))
        return
    folder = config.stash[_FOLDER]
    seen: dict[str, dict[str, Any]] = {k: {**v, "tables": sorted(v["tables"])} for k, v in _seen.items()}
    for part in folder.glob("*.json"):
        for key, entry in json.loads(part.read_text()).items():
            merged = seen.setdefault(key, {"audited": False, "tables": []})
            merged["audited"] = merged["audited"] or entry["audited"]
            merged["tables"] = sorted(set(merged["tables"]) | set(entry["tables"]))
        part.unlink()
    folder.rmdir()
    missing = {k: v["tables"] for k, v in seen.items() if not v["audited"] and k.split(" ", 1)[1] not in NOT_AUDITED}
    stale = set(NOT_AUDITED) - {k.split(" ", 1)[1] for k in seen}
    reporter = config.pluginmanager.get_plugin("terminalreporter")
    if reporter is None:
        return
    reporter.ensure_newline()
    if stale:  # a few files of the suite may not reach them: a reminder, never a failure
        reporter.write_line(
            f"ST-AUD-01: not reached in this run, though listed as not audited: {', '.join(sorted(stale))}"
        )
    if missing:
        reporter.write_line("ST-AUD-01: API commands that change data without an audit event:", red=True)
        for key, tables in sorted(missing.items()):
            reporter.write_line(f"  {key}: wrote {', '.join(tables)}")
        session.exitstatus = pytest.ExitCode.TESTS_FAILED
    else:
        audited = sum(1 for v in seen.values() if v["audited"])
        reporter.write_line(f"ST-AUD-01: {audited} API commands audited, {len(seen) - audited} listed as not audited")
